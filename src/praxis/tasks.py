"""PRAXIS synthetic SQL task catalog and isolated deterministic scorer.

No model, network, external datasets, or event DB access. Only public TaskSpec
metadata belongs in prompts; keep fixtures and keys in the scorer. Python
module privacy is a convention, not a sandbox for arbitrary Python code.
Candidate SQL is untrusted, not Python, and runs against a freshly built
synthetic read-only database containing only the current task's tables.
"""
from __future__ import annotations

import math
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Literal

TASK_SET_VERSION = "synthetic-sql-v1"
SCORER_VERSION = "sqlite-exact-v1"
MAX_QUERY_BYTES = 16_384
MAX_ROWS = 128
MAX_TIMEOUT_S = 0.5
MAX_VM_STEPS = 100_000
Split = Literal["training", "probe"]
Value = int | float | str | bytes | None
Rows = tuple[tuple[Value, ...], ...]


@dataclass(frozen=True, slots=True)
class TaskSpec:
    """Public task metadata, deliberately containing neither keys nor fixture data."""

    task_id: str
    pair_id: str
    split: Split
    concept: str
    difficulty: str
    prompt: str
    schema: tuple[str, ...]
    columns: tuple[str, ...]
    ordered: bool
    task_set_version: str = TASK_SET_VERSION

    def presented_payload(self) -> dict:
        """Fresh JSON-compatible metadata for task_presented; safe to pass as prompt."""
        return {
            "task_id": self.task_id, "pair_id": self.pair_id, "split": self.split,
            "concept": self.concept, "difficulty": self.difficulty,
            "prompt": self.prompt, "schema": list(self.schema),
            "columns": list(self.columns), "ordered": self.ordered,
            "task_set_version": self.task_set_version,
        }


@dataclass(frozen=True, slots=True)
class ScoreResult:
    """Machine-observed result; no result rows, answer key, or raw SQLite errors."""

    correct: bool | None
    error_class: str | None
    elapsed_ms: float
    scorer_version: str = SCORER_VERSION

    def outcome_payload(self, phase: str) -> dict:
        """Envelope payload; runner supplies task ID and scored attempt evidence ID."""
        if phase not in ("pre", "training", "post", "transfer", "retention"):
            raise ValueError("invalid phase")
        evidence = {"source": "machine-verified"}
        if self.correct is None:
            evidence["missing_reason"] = self.error_class
        return {
            "correct": self.correct, "error_class": self.error_class,
            "scorer_version": self.scorer_version, "elapsed_ms": self.elapsed_ms,
            "phase": phase, "evidence": evidence,
        }


@dataclass(frozen=True, slots=True)
class _Table:
    name: str
    columns: tuple[str, ...]
    ddl: str
    rows: Rows


@dataclass(frozen=True, slots=True)
class _Fixture:
    public: TaskSpec
    tables: tuple[_Table, ...]
    key: Rows


def _table(name: str, definition: str, columns: tuple[str, ...], rows: Rows) -> _Table:
    # Internal frozen literals only. Never call with user/model-provided names/DDL.
    return _Table(name, columns, f"CREATE TABLE {name} ({definition})", rows)


def _fixture(pair: str, split: Split, concept: str, prompt: str,
             tables: tuple[_Table, ...], columns: tuple[str, ...], key: Rows,
             *, ordered: bool = False, difficulty: str = "introductory") -> _Fixture:
    spec = TaskSpec(
        f"{pair}-{split}", pair, split, concept, difficulty,
        prompt + " Return exactly these column names in this order: " + ", ".join(columns)
        + ". " + ("Row order matters." if ordered else "Row order does not matter.")
        + " Preserve duplicate rows and SQL NULL values.",
        tuple(t.ddl.removeprefix("CREATE TABLE ") for t in tables), columns, ordered,
    )
    return _Fixture(spec, tables, key)


# Frozen, hand-checked synthetic fixtures and literal keys. Training and probe
# members of a pair share a concept/shape but use different scenarios and data.
# A changed fixture, prompt, or key requires a new task-set version.
_FIXTURES = (
    _fixture("filter-order", "training", "filtering",
             "List order IDs and quantities of at least 10; sort by quantity descending, then order_id ascending.",
             (_table("orders", "order_id INTEGER PRIMARY KEY, quantity INTEGER", ("order_id","quantity"),
                     ((1,8),(2,14),(3,10),(4,None),(5,14))),),
             ("order_id","quantity"), ((2,14),(5,14),(3,10)), ordered=True),
    _fixture("filter-order", "probe", "filtering",
             "List shipment IDs and weights of at least 12; sort by weight descending, then shipment_id ascending.",
             (_table("shipments", "shipment_id INTEGER PRIMARY KEY, weight INTEGER", ("shipment_id","weight"),
                     ((11,20),(12,5),(13,20),(14,12),(15,None))),),
             ("shipment_id","weight"), ((11,20),(13,20),(14,12)), ordered=True),
    _fixture("filter-null", "training", "filtering",
             "Return the region of every ticket whose resolved_at is NULL. Keep repeated regions.",
             (_table("tickets", "ticket_id INTEGER PRIMARY KEY, region TEXT, resolved_at TEXT",
                     ("ticket_id","region","resolved_at"),
                     ((1,"north",None),(2,"north",None),(3,"south","2026-01-01"),(4,None,None),(5,"west",""))),),
             ("region",), (("north",),("north",),(None,))),
    _fixture("filter-null", "probe", "filtering",
             "Return the category of every package whose delivered_at is NULL. Keep repeated categories.",
             (_table("packages", "package_id INTEGER PRIMARY KEY, category TEXT, delivered_at TEXT",
                     ("package_id","category","delivered_at"),
                     ((10,"box",None),(11,"tube",None),(12,"box",None),(13,"bag","2026-02-01"),(14,"tube",""))),),
             ("category",), (("box",),("tube",),("box",))),
    _fixture("join-inner", "training", "joining",
             "Return customer name and order_id for every order having a matching customer.",
             (_table("customers", "customer_id INTEGER PRIMARY KEY, name TEXT", ("customer_id","name"),
                     ((1,"Aster"),(2,"Birch"),(3,"Cedar"))),
              _table("orders", "order_id INTEGER PRIMARY KEY, customer_id INTEGER", ("order_id","customer_id"),
                     ((10,1),(11,1),(12,2),(13,99),(14,None)))),
             ("name","order_id"), (("Aster",10),("Aster",11),("Birch",12))),
    _fixture("join-inner", "probe", "joining",
             "Return artist name and track_id for every track having a matching artist.",
             (_table("artists", "artist_id INTEGER PRIMARY KEY, name TEXT", ("artist_id","name"),
                     ((4,"Lumen"),(5,"Nova"),(6,"Orbit"))),
              _table("tracks", "track_id INTEGER PRIMARY KEY, artist_id INTEGER", ("track_id","artist_id"),
                     ((21,5),(22,4),(23,5),(24,88),(25,None)))),
             ("name","track_id"), (("Nova",21),("Lumen",22),("Nova",23))),
    _fixture("join-left", "training", "joining",
             "Return every department name and its employee names as employee_name; include NULL employee_name when none match.",
             (_table("departments", "department_id INTEGER PRIMARY KEY, name TEXT", ("department_id","name"),
                     ((1,"Lab"),(2,"Studio"),(3,"Field"))),
              _table("employees", "employee_id INTEGER PRIMARY KEY, department_id INTEGER, name TEXT",
                     ("employee_id","department_id","name"),
                     ((7,1,"Ira"),(8,1,"Ira"),(9,2,"Mira"),(10,99,"Sol")))),
             ("name","employee_name"), (("Lab","Ira"),("Lab","Ira"),("Studio","Mira"),("Field",None))),
    _fixture("join-left", "probe", "joining",
             "Return every team name and its member names as member_name; include NULL member_name when none match.",
             (_table("teams", "team_id INTEGER PRIMARY KEY, name TEXT", ("team_id","name"),
                     ((4,"Blue"),(5,"Gold"),(6,"Green"))),
              _table("members", "member_id INTEGER PRIMARY KEY, team_id INTEGER, name TEXT",
                     ("member_id","team_id","name"),
                     ((11,4,"Tess"),(12,4,"Tess"),(13,6,"Vera"),(14,88,"Zed")))),
             ("name","member_name"), (("Blue","Tess"),("Blue","Tess"),("Gold",None),("Green","Vera"))),
    _fixture("group-sum", "training", "aggregation",
             "Return each product and the SUM of units as total_units; include products with only NULL units.",
             (_table("sales", "sale_id INTEGER PRIMARY KEY, product TEXT, units INTEGER", ("sale_id","product","units"),
                     ((1,"pen",3),(2,"pen",2),(3,"pen",None),(4,"pad",0),(5,"clip",None))),),
             ("product","total_units"), (("pen",5),("pad",0),("clip",None))),
    _fixture("group-sum", "probe", "aggregation",
             "Return each station and the SUM of visits as total_visits; include stations with only NULL visits.",
             (_table("traffic", "reading_id INTEGER PRIMARY KEY, station TEXT, visits INTEGER",
                     ("reading_id","station","visits"),
                     ((10,"east",7),(11,"east",4),(12,"east",None),(13,"west",None),(14,"central",0))),),
             ("station","total_visits"), (("east",11),("west",None),("central",0))),
    _fixture("group-count", "training", "aggregation",
             "For each class, count only non-NULL grade values as graded_count; include classes with zero grades.",
             (_table("grades", "record_id INTEGER PRIMARY KEY, class TEXT, grade INTEGER", ("record_id","class","grade"),
                     ((1,"math",90),(2,"math",90),(3,"math",None),(4,"art",None),(5,"music",0))),),
             ("class","graded_count"), (("math",2),("art",0),("music",1))),
    _fixture("group-count", "probe", "aggregation",
             "For each zone, count only non-NULL temperature values as reading_count; include zones with zero readings.",
             (_table("readings", "record_id INTEGER PRIMARY KEY, zone TEXT, temperature INTEGER",
                     ("record_id","zone","temperature"),
                     ((10,"north",12),(11,"north",12),(12,"north",None),(13,"east",None),(14,"west",0))),),
             ("zone","reading_count"), (("north",2),("east",0),("west",1))),
)
_BY_ID = {f.public.task_id: f for f in _FIXTURES}


def list_tasks(split: Split | None = None) -> tuple[TaskSpec, ...]:
    """Stable catalog order; callers select only a task prompt, never the private key."""
    if split not in (None, "training", "probe"):
        raise ValueError("unknown split")
    return tuple(f.public for f in _FIXTURES if split is None or f.public.split == split)


def get_task(task_id: str) -> TaskSpec:
    """Resolve a public task by its versioned catalog ID; unknown IDs raise KeyError."""
    return _BY_ID[task_id].public


# Explicitly allowed deterministic built-ins. Unknown/extension functions fail
# closed, including readfile, writefile, load_extension and randomblob.
_FUNCTIONS = frozenset({
    "abs", "avg", "coalesce", "count", "glob", "ifnull", "instr", "length",
    "like", "lower", "ltrim", "max", "min", "nullif", "replace", "round",
    "rtrim", "substr", "substring", "sum", "total", "trim", "typeof", "upper",
})


def _typed_rows(rows: Rows | list[tuple]) -> list[tuple]:
    # Python treats 1 == 1.0; SQL task contract requires exact typed values.
    return [tuple((type(value), value) for value in row) for row in rows]


def _matches(rows: list[tuple], key: Rows, ordered: bool) -> bool:
    actual, expected = _typed_rows(rows), _typed_rows(key)
    return actual == expected if ordered else Counter(actual) == Counter(expected)


def _build(path: Path, fixture: _Fixture) -> None:
    # Write only our trusted literal data in a fresh private temporary directory.
    with closing(sqlite3.connect(path)) as db, db:
        for table in fixture.tables:
            db.execute(table.ddl)
            db.executemany(
                f"INSERT INTO {table.name} VALUES ({','.join('?' for _ in table.columns)})",
                table.rows,
            )


def score(task_id: str, candidate: str, *, timeout_s: float = MAX_TIMEOUT_S,
          row_cap: int = MAX_ROWS, max_steps: int = MAX_VM_STEPS) -> ScoreResult:
    """Score one candidate SQL statement on a disposable, read-only task DB.

    Callers can tighten, not relax, resource limits. Incorrect/invalid/denied SQL
    is an observed attempt (False); timeout, resource exhaustion or infrastructure
    failure is unobserved correctness (None). Elapsed time is scorer latency, not
    human response time. Unknown task IDs and invalid API arguments fail explicitly.
    """
    fixture = _BY_ID[task_id]
    if not isinstance(candidate, str):
        raise TypeError("candidate must be text")
    if (type(timeout_s) not in (int, float) or not math.isfinite(timeout_s)
            or not 0 < timeout_s <= MAX_TIMEOUT_S):
        raise ValueError("timeout_s must be positive and no greater than MAX_TIMEOUT_S")
    if type(row_cap) is not int or not 1 <= row_cap <= MAX_ROWS:
        raise ValueError("row_cap outside allowed bounds")
    if type(max_steps) is not int or not 1 <= max_steps <= MAX_VM_STEPS:
        raise ValueError("max_steps outside allowed bounds")

    started = monotonic()
    def result(correct: bool | None, error: str | None = None) -> ScoreResult:
        return ScoreResult(correct, error, (monotonic() - started) * 1000)

    if not candidate.strip():
        return result(False, "empty_submission")
    if len(candidate) > MAX_QUERY_BYTES:
        return result(None, "query_limit")
    try:
        size = len(candidate.encode("utf-8"))
    except UnicodeError:
        return result(False, "invalid_sql")
    if size > MAX_QUERY_BYTES:
        return result(None, "query_limit")
    if "\x00" in candidate:
        return result(False, "invalid_sql")

    # No DB path/connection can be supplied by the caller; event data is never
    # attached or copied. Context-managed temp files are removed after closing.
    try:
        with tempfile.TemporaryDirectory(prefix="praxis-task-") as directory:
            path = Path(directory) / "task.sqlite"
            _build(path, fixture)
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=timeout_s)
            try:
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, MAX_QUERY_BYTES)
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65_536)
                db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 64)
                db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
                db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 64)
                db.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 32)
                db.setlimit(sqlite3.SQLITE_LIMIT_VDBE_OP, 50_000)
                allowed = {table.name: frozenset(table.columns) for table in fixture.tables}
                denied = False
                def authorize(action, arg1, arg2, database, origin):
                    nonlocal denied
                    permit = action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE)
                    if action == sqlite3.SQLITE_READ:
                        permit = (database == "main" and arg1 in allowed
                                  and (arg2 == "" or arg2 in allowed[arg1]))
                    elif action == sqlite3.SQLITE_FUNCTION:
                        permit = arg2 is not None and arg2.lower() in _FUNCTIONS
                    if not permit:
                        denied = True
                    return sqlite3.SQLITE_OK if permit else sqlite3.SQLITE_DENY

                interval = min(100, max_steps)
                work = 0
                interrupted: str | None = None
                deadline = monotonic() + timeout_s
                def progress() -> int:
                    nonlocal work, interrupted
                    work += interval
                    if monotonic() >= deadline:
                        interrupted = "timeout"
                    elif work >= max_steps:
                        interrupted = "work_limit"
                    return int(interrupted is not None)

                db.set_authorizer(authorize)
                db.set_progress_handler(progress, interval)
                try:
                    cursor = db.execute(candidate)
                    if cursor.description is None:
                        return result(False, "invalid_sql")
                    columns = tuple(col[0] for col in cursor.description)
                    rows = cursor.fetchmany(row_cap + 1)
                    if monotonic() >= deadline:
                        return result(None, "timeout")
                    if len(rows) > row_cap:
                        return result(None, "row_limit")
                    if columns != fixture.public.columns:
                        return result(False, "column_mismatch")
                    return (result(True) if _matches(rows, fixture.key, fixture.public.ordered)
                            else result(False, "result_mismatch"))
                except MemoryError:
                    return result(None, "resource_limit")
                except sqlite3.Error as exc:
                    code = getattr(exc, "sqlite_errorcode", None)
                    if interrupted:
                        return result(None, interrupted)
                    if denied or code == sqlite3.SQLITE_AUTH:
                        return result(False, "unauthorized_sql")
                    if code in (sqlite3.SQLITE_TOOBIG, sqlite3.SQLITE_NOMEM, sqlite3.SQLITE_INTERRUPT):
                        return result(None, "resource_limit")
                    if code in (sqlite3.SQLITE_ERROR, sqlite3.SQLITE_MISUSE, sqlite3.SQLITE_RANGE) or isinstance(exc, sqlite3.ProgrammingError):
                        return result(False, "invalid_sql")
                    # Database/OS failures are not evidence of learner error.
                    return result(None, "scorer_error")
            finally:
                db.close()
    except (OSError, sqlite3.Error, MemoryError):
        return result(None, "scorer_error")
