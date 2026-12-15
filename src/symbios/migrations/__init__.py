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
    for name, expected in definitions.items():
        row = db.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()
        if row is None or row[0] is None or " ".join(row[0].split()) != " ".join(expected.split()):
            return False
    return True
