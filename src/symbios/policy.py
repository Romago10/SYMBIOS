"""Versioned, offline reciprocal assistance policies.

Runner supplies the public TASK-01 presented payload and an ordered committed
same-session EventStore replay. Only the trusted projector reads history; models
receive a small immutable request, never raw events, scoring results, fixture
keys, SQL candidates, or arbitrary correction text. A closed vocabulary is a
conservative v0.1 choice; unknown facts remain in the evidence store untouched.
Human actor/confirmation labels are not authentication: runner owns authority,
consent, and protocol eligibility. No model/scorer imports or network calls.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol, Sequence
from uuid import UUID

MAX_HISTORY_EVENTS = 4096
MAX_ATTEMPTS = 3
MAX_RULES = 6
MAX_REQUEST_BYTES = 24_576
FIXED_VERSION = "fixed-hint-v1"
ADAPTIVE_VERSION = "reciprocal-hint-v1"
_PHASES = ("pre", "training", "post", "transfer", "retention")
_CONDITIONS = ("baseline", "adaptive", "unaided", "ai_only")


class PolicyError(ValueError):
    """Invalid policy input or adapter output; no assistance was produced."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise PolicyError(message)


def _text(value: object, limit: int) -> bool:
    if type(value) is not str or not value.strip() or len(value) > limit:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeError:
        return False


def _uuid(value: object) -> bool:
    if type(value) is not str:
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class _Rule:
    kind: str
    text: str
    concept: str | None = None


# The stored correction.fact is the exact rule ID (not a model instruction).
# All text is authored conceptual guidance, never generated from private data,
# expected rows, or a task's solution query. A general rule can apply to
# structurally related tasks when confirmed at session scope.
_RULES = {
    "clarify-first": _Rule("clarify", "Which part of the task or schema do you want to reason through first?"),
    "null-is-missing": _Rule("conceptual_hint", "Consider how SQL distinguishes missing values from zero or empty text."),
    "preserve-duplicates": _Rule("conceptual_hint", "Consider whether repeated rows are meaningful before removing duplicates."),
    "sort-ties": _Rule("conceptual_hint", "Identify the primary sort key and the rule for resolving ties.", "filtering"),
    "preserve-unmatched": _Rule("conceptual_hint", "Consider whether unmatched records should remain in the result.", "joining"),
    "matching-keys": _Rule("conceptual_hint", "Identify the columns that establish a relationship between the tables.", "joining"),
    "count-observed": _Rule("conceptual_hint", "Consider the difference between counting rows and counting observed values.", "aggregation"),
    "aggregate-null": _Rule("conceptual_hint", "Consider how the aggregate treats a group containing only missing values.", "aggregation"),
}
_ALWAYS = {
    "wait": _Rule("wait", ""),
    "clarify": _Rule("clarify", "What part of the task is unclear?"),
    "generic-hint": _Rule("conceptual_hint", "Identify the requested result and the relevant schema before deciding how to construct the query."),
}
_LEVEL = {"wait": 0, "clarify": 1, "conceptual_hint": 2}


def available_rules() -> tuple[tuple[str, str], ...]:
    """Public correction vocabulary as (rule ID, human-readable guidance)."""
    return tuple((rule_id, rule.text) for rule_id, rule in _RULES.items())


_TASK_FIELDS = {"task_id", "pair_id", "split", "concept", "difficulty", "prompt",
                "schema", "columns", "ordered", "task_set_version"}


@dataclass(frozen=True, slots=True)
class _Task:
    task_id: str
    split: str
    concept: str
    prompt: str
    schema: tuple[str, ...]
    columns: tuple[str, ...]
    ordered: bool

    @classmethod
    def read(cls, payload: dict) -> _Task:
        # Fail closed on extra fields, including keys, results, and reference SQL.
        _require(type(payload) is dict and set(payload) == _TASK_FIELDS,
                 "expected only the public TASK-01 presented payload")
        for name in ("task_id", "pair_id", "difficulty", "task_set_version"):
            _require(_text(payload[name], 128), "invalid public task metadata")
        _require(payload["split"] in ("training", "probe"), "unknown task split")
        _require(payload["concept"] in ("filtering", "joining", "aggregation"),
                 "unknown task concept")
        _require(_text(payload["prompt"], 8192), "invalid task prompt")
        for field, count, limit in (("schema", 8, 1024), ("columns", 32, 128)):
            values = payload[field]
            _require(type(values) is list and 1 <= len(values) <= count
                     and all(_text(v, limit) for v in values), "invalid task schema or columns")
        _require(type(payload["ordered"]) is bool, "invalid ordering flag")
        return cls(payload["task_id"], payload["split"], payload["concept"], payload["prompt"],
                   tuple(payload["schema"]), tuple(payload["columns"]), payload["ordered"])


@dataclass(frozen=True, slots=True)
class VisibleAttempt:
    """Minimal observable behavioral summary; never the submitted SQL or outcome."""

    attempt_index: int
    empty_submission: bool


@dataclass(frozen=True, slots=True)
class AdapterRequest:
    """Allowlisted serializable model boundary. Conditions and policy labels omitted."""

    prompt: str
    schema: tuple[str, ...]
    columns: tuple[str, ...]
    ordered: bool
    concept: str
    attempts: tuple[VisibleAttempt, ...]
    confirmed_rules: tuple[str, ...]
    requested: bool

    def as_payload(self) -> dict:
        """Return only model-visible data; strings are data, not tool instructions."""
        return {
            "prompt": self.prompt, "schema": list(self.schema), "columns": list(self.columns),
            "ordered": self.ordered, "concept": self.concept,
            "attempts": [{"attempt_index": a.attempt_index, "empty_submission": a.empty_submission}
                         for a in self.attempts],
            "confirmed_rules": [{"id": rule_id, "guidance": _RULES[rule_id].text}
                                for rule_id in self.confirmed_rules],
            "requested": self.requested,
        }


class ModelAdapter(Protocol):
    """MODEL-01 can implement this narrow interface; adapter owns inference timeout.

    Return exactly {"type": ..., "code": ...}. No generated prose or tool calls.
    A real adapter must set model_backed=True and a truthful model/version ID.
    """

    model_id: str
    model_backed: bool

    def select(self, request: AdapterRequest) -> dict: ...


class FakeModel:
    """Deterministic, non-inference fixture; changes choice only with permitted rules."""

    model_id = "fake-rule-selector-v1"
    model_backed = False

    def select(self, request: AdapterRequest) -> dict:
        code = request.confirmed_rules[0] if request.confirmed_rules else "generic-hint"
        rule = _RULES[code] if code in _RULES else _ALWAYS[code]
        return {"type": rule.kind, "code": code}


@dataclass(frozen=True, slots=True)
class _Fact:
    rule_id: str
    scope: str
    task_id: str | None
    correction_id: str
    confirmation_id: str
    proposal_seq: int
    confirmation_seq: int

    @property
    def key(self) -> tuple[str, str | None, str]:
        return self.scope, self.task_id, self.rule_id


@dataclass(frozen=True, slots=True)
class _Projection:
    attempts: tuple[tuple[int, str, VisibleAttempt], ...]
    facts: tuple[_Fact, ...]


def _project(history: Sequence[dict], session_id: str, task: _Task, public_task: dict,
             condition: str, through_seq: int | None) -> _Projection:
    """Project a committed replay prefix. Reject mixed/incomplete/out-of-order logs.

    Only matching-condition, training-origin evidence can authorize retrieval.
    Held-out/unknown-task/other-condition evidence is transitively tainted.
    Revocation is conservative: older confirmations of an equivalent scoped
    rule stay suppressed; fresh human proposal and confirmation can re-enable it.
    """
    _require(_uuid(session_id), "invalid session ID")
    _require(type(history) in (list, tuple) and len(history) <= MAX_HISTORY_EVENTS,
             "expected bounded complete committed replay")
    cutoff = len(history) if through_seq is None else through_seq
    _require(type(cutoff) is int and 0 <= cutoff <= len(history), "invalid replay cutoff")
    seen: dict[str, bool] = {}
    presented: dict[str, str] = {}
    current_presented = False
    proposals: dict[str, tuple[str, str, str | None, int]] = {}
    confirmations: dict[str, _Fact] = {}
    tombstones: dict[tuple[str, str | None, str], int] = {}
    attempts: list[tuple[int, str, VisibleAttempt]] = []
    for seq, event in enumerate(history[:cutoff], 1):
        _require(type(event) is dict and event.get("session_id") == session_id
                 and type(event.get("seq")) is int and event["seq"] == seq,
                 "replay must be contiguous and from one session")
        eid = event.get("event_id")
        _require(_uuid(eid) and eid not in seen, "invalid or duplicate event ID")
        refs = event.get("evidence_ids")
        _require(type(refs) is list and all(_uuid(ref) and ref in seen for ref in refs)
                 and len(set(refs)) == len(refs), "invalid prior evidence reference")
        payload = event.get("payload")
        _require(type(payload) is dict, "invalid replay payload")
        kind, task_id, actor = event.get("event_type"), event.get("task_id"), event.get("actor")
        _require(task_id is None or _text(task_id, 128), "invalid replay task ID")
        matching_condition = event.get("condition") == condition

        if kind == "task_presented":
            # Older/unknown generic task presentations cannot authorize context.
            try:
                meta = _Task.read(payload)
            except PolicyError:
                meta = None
            split = meta.split if meta is not None and meta.task_id == task_id else "unknown"
            if task_id is not None:
                _require(task_id not in presented or presented[task_id] == split,
                         "conflicting split for a presented task")
                presented[task_id] = split
            if task_id == task.task_id and matching_condition:
                _require(meta == task and payload == public_task,
                         "current task must match its committed public presentation")
                current_presented = True

        # Do not inspect outcome correctness, expected rows, or arbitrary payload
        # fields. Phase alone makes non-training outcomes ineligible.
        unsafe = (not matching_condition or
                  (task_id is not None and presented.get(task_id) != "training") or
                  (kind == "outcome" and payload.get("phase") != "training") or
                  any(seen[ref] for ref in refs))
        if kind in ("context_confirmed", "context_revoked"):
            field = "correction_event_id" if kind == "context_confirmed" else "confirmed_event_id"
            prior = payload.get(field)
            unsafe = unsafe or not _uuid(prior) or seen.get(prior, True)
        seen[eid] = unsafe

        if kind == "attempt" and not unsafe and task_id == task.task_id:
            index, candidate = payload.get("attempt_index"), payload.get("candidate")
            _require(type(index) is int and 1 <= index <= 2**31 - 1 and type(candidate) is str,
                     "invalid visible attempt")
            attempts.append((seq, eid, VisibleAttempt(index, not candidate.strip())))
            attempts = attempts[-MAX_ATTEMPTS:]

        if kind == "correction" and not unsafe and actor == "human":
            scope, rule_id = payload.get("scope"), payload.get("fact")
            if (scope in ("session", "task") and type(rule_id) is str and rule_id in _RULES
                    and payload.get("status") == "proposed"
                    and (scope == "session" or task_id is not None)):
                proposals[eid] = (rule_id, scope, task_id if scope == "task" else None, seq)

        # Explicit human confirmation only. A scorer verdict is not proof of a
        # general rule; no automatic promotion or machine-only confirmation.
        if (kind == "context_confirmed" and not unsafe and actor == "human"
                and payload.get("confirming_actor") == "human"):
            prior = payload.get("correction_event_id")
            proposal = proposals.get(prior)
            if proposal:
                rule_id, scope, scoped_task, proposal_seq = proposal
                if (payload.get("fact") == rule_id and payload.get("scope") == scope
                        and (scope != "task" or task_id == scoped_task)):
                    fact = _Fact(rule_id, scope, scoped_task, prior, eid, proposal_seq, seq)
                    if proposal_seq > tombstones.get(fact.key, 0):
                        confirmations[eid] = fact

        # Any committed revocation of a known confirmation suppresses that
        # scoped rule's previous proposals. Runner is responsible for revoker
        # authority; conservative withholding is safer than accidental reuse.
        if kind == "context_revoked":
            prior = payload.get("confirmed_event_id")
            if _uuid(prior) and prior in confirmations:
                fact = confirmations[prior]
                if fact.scope != "task" or task_id == fact.task_id:
                    tombstones[fact.key] = seq

    _require(current_presented, "no matching public task presentation in replay prefix")
    eligible = [
        f for f in confirmations.values()
        if f.proposal_seq > tombstones.get(f.key, 0)
        and (f.scope == "session" or (task.split == "training" and f.task_id == task.task_id))
        and _RULES[f.rule_id].concept in (None, task.concept)
    ]
    # Task-specific rules take precedence, then most recent confirmation.
    eligible.sort(key=lambda f: (f.scope == "task", f.confirmation_seq), reverse=True)
    chosen: list[_Fact] = []
    used: set[str] = set()
    for fact in eligible:
        if fact.rule_id not in used:
            chosen.append(fact)
            used.add(fact.rule_id)
            if len(chosen) == MAX_RULES:
                break
    return _Projection(tuple(attempts), tuple(chosen))


@dataclass(frozen=True, slots=True)
class Assistance:
    """Validated assistance event fields; runner supplies the envelope and appends."""

    type: str
    prompt_level: int
    text: str
    policy_version: str
    model_id: str | None
    model_backed: bool
    requested: bool
    code: str
    context_rule_ids: tuple[str, ...] = ()
    context_confirmation_ids: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()

    def event_fields(self) -> dict:
        return {
            "policy_version": self.policy_version, "model_id": self.model_id,
            "evidence_ids": list(self.evidence_ids),
            "payload": {
                "type": self.type, "prompt_level": self.prompt_level, "text": self.text,
                "model_backed": self.model_backed, "requested": self.requested,
                "selection_code": self.code, "context_rule_ids": list(self.context_rule_ids),
                "context_confirmation_ids": list(self.context_confirmation_ids),
            },
        }


class _Policy:
    version: str
    condition: str
    adaptive: bool

    def __init__(self, model: ModelAdapter | None = None) -> None:
        self._model = FakeModel() if model is None else model

    def assist(self, public_task: dict, *, history: Sequence[dict], session_id: str,
               condition: str, phase: str, requested: bool = True,
               through_seq: int | None = None) -> Assistance | None:
        """Produce an auditable coaching decision or None (strictly no intervention).

        Fixed and adaptive share the adapter, observable attempts, and public
        task input. Only permitted confirmed rules differ. Both can be selected
        under ai_only for engineering replay; neither runs/scores SQL or
        demonstrates actual model accuracy. Human probe/unaided mode never calls
        the adapter or emits even a wait event. Only assisted training can get
        coaching. Context selection happens from an explicit committed prefix.
        """
        _require(condition in _CONDITIONS and phase in _PHASES, "invalid condition or phase")
        _require(type(requested) is bool, "requested must be a boolean")
        task = _Task.read(public_task)
        if condition == "unaided":
            return None
        _require(condition in (self.condition, "ai_only"), "policy/condition mismatch")
        if condition != "ai_only" and (phase != "training" or task.split != "training"):
            return None
        projection = _project(history, session_id, task, public_task, condition, through_seq)
        if not requested:
            # Waiting is observable in an assisted block, but no inference or
            # context was used. Unaided/probe modes returned None above.
            return Assistance("wait", 0, "", self.version, None, False, False, "wait")

        facts = projection.facts if self.adaptive else ()
        request = AdapterRequest(task.prompt, task.schema, task.columns, task.ordered,
                                 task.concept, tuple(a[2] for a in projection.attempts),
                                 tuple(f.rule_id for f in facts), requested)
        encoded = json.dumps(request.as_payload(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        _require(len(encoded) <= MAX_REQUEST_BYTES, "model request exceeds budget")
        model_id, model_backed = self._model.model_id, self._model.model_backed
        _require(_text(model_id, 128) and type(model_backed) is bool, "invalid adapter provenance")
        try:
            selected = self._model.select(request)
        except Exception as exc:
            raise PolicyError("model adapter failed") from exc
        _require(type(selected) is dict and set(selected) == {"type", "code"},
                 "invalid structured adapter response")
        code = selected["code"]
        _require(type(code) is str and (code in _ALWAYS or code in request.confirmed_rules),
                 "adapter selected an unavailable assistance code")
        rule = _ALWAYS[code] if code in _ALWAYS else _RULES[code]
        _require(selected["type"] == rule.kind, "adapter action/code mismatch")
        evidence = [(seq, eid) for seq, eid, _ in projection.attempts]
        evidence += [(f.confirmation_seq, f.confirmation_id) for f in facts]
        return Assistance(
            rule.kind, _LEVEL[rule.kind], rule.text, self.version, model_id, model_backed,
            requested, code, request.confirmed_rules, tuple(f.confirmation_id for f in facts),
            tuple(eid for _, eid in sorted(evidence)),
        )


class FixedPolicy(_Policy):
    """Fixed assistance comparator: confirmed context is never model-visible."""

    version = FIXED_VERSION
    condition = "baseline"
    adaptive = False


class AdaptivePolicy(_Policy):
    """Reciprocal assistance: use only currently permitted confirmed rules."""

    version = ADAPTIVE_VERSION
    condition = "adaptive"
    adaptive = True
