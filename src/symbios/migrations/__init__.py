"""SQLite schema history (independent of envelope schema_version, still 1).

0 -> 1 creates the original table and UPDATE/DELETE guards in an empty DB.
1 -> 2 adds an INSERT guard: SQLite REPLACE deletes conflicting rows without
firing DELETE triggers when recursive_triggers is off. Protect both unique keys
and the implicit rowid, even on connections not opened by EventStore.
Migrations are transactional and never rewrite envelopes. Existing v1 records
remain replayable/exportable, including records accepted by older validation.
New appends use current validation. Unknown/modified schemas fail closed rather
than silently repairing protections. Future migrations require compatibility tests.
SQL is internal, never supplied by an event or a model.
"""

import sqlite3

VERSION = 2

STATEMENTS = (
    """CREATE TABLE events (
        event_id TEXT PRIMARY KEY NOT NULL,
        session_id TEXT NOT NULL,
        seq INTEGER NOT NULL CHECK (seq >= 1),
        envelope TEXT NOT NULL,
        UNIQUE (session_id, seq)
    )""",
    """CREATE TRIGGER events_no_update BEFORE UPDATE ON events
        BEGIN SELECT RAISE(ABORT, 'events are append-only'); END""",
    """CREATE TRIGGER events_no_delete BEFORE DELETE ON events
        BEGIN SELECT RAISE(ABORT, 'events are append-only'); END""",
)

V2_STATEMENTS = (
    """CREATE TRIGGER events_no_replace BEFORE INSERT ON events
        WHEN EXISTS (SELECT 1 FROM events WHERE event_id = NEW.event_id
            OR (session_id = NEW.session_id AND seq = NEW.seq)
            OR rowid = NEW.rowid)
        BEGIN SELECT RAISE(ABORT, 'events are append-only'); END""",
)


def schema_matches(db: sqlite3.Connection, version: int) -> bool:
    """Check known DDL, including guards and unique constraints, before use."""
    definitions = dict(zip(
        ("events", "events_no_update", "events_no_delete"), STATEMENTS,
    ))
    if version == 2:
        definitions["events_no_replace"] = V2_STATEMENTS[0]
    # This database is dedicated to event storage. Check the complete
    # user-defined schema, not just expected objects: an extra trigger can
    # change append behavior even when every required definition is intact.
    actual = dict(db.execute(
        "SELECT name, sql FROM sqlite_master WHERE substr(name, 1, 7) != 'sqlite_'"
    ))
    if actual.keys() != definitions.keys():
        return False
    for name, expected in definitions.items():
        sql = actual[name]
        if sql is None or " ".join(sql.split()) != " ".join(expected.split()):
            return False
    return True
