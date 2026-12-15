"""Initial schema. Version 0 (empty DB) -> 1; existing v1 data is untouched.

Future migrations must preserve event envelopes and add compatibility tests.
SQL is internal, never supplied by an event or a model.
"""

VERSION = 1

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
