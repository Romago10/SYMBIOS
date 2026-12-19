"""STORE-02 checksum and transactional migration checks (stdlib, offline)."""
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from symbios import store as module
from symbios.store import EventStore, ValidationError


def uid(number):
    return str(UUID(int=number))


def event(number):
    return {
        "event_id": uid(number), "session_id": uid(1000),
        "timestamp_utc": "2026-12-19T00:00:00Z", "schema_version": 1,
        "actor": "system", "event_type": "attempt", "task_id": "synthetic-task",
        "condition": "baseline", "policy_version": None, "model_id": None,
        "payload": {"candidate": "SELECT NULL", "attempt_index": number, "elapsed_ms": None},
        "evidence_ids": [],
    }


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def original_v1(path):
    """Frozen original DDL/record, independent of the production migration."""
    legacy = {**event(1), "seq": 1, "event_type": "outcome",
              "payload": {"correct": None, "error_class": None,
                          "elapsed_ms": 0, "phase": "training",
                          "scorer_version": "legacy-v1", "evidence": {}}}
    # Older validators accepted unclassified evidence. Migration must not
    # rewrite the stored serialized bytes or fabricate a classification.
    serialized = json.dumps(legacy, indent=2)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE events (
            event_id TEXT PRIMARY KEY NOT NULL,
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL CHECK (seq >= 1),
            envelope TEXT NOT NULL,
            UNIQUE (session_id, seq)
        )""")
        db.execute("""CREATE TRIGGER events_no_update BEFORE UPDATE ON events
            BEGIN SELECT RAISE(ABORT, 'events are append-only'); END""")
        db.execute("""CREATE TRIGGER events_no_delete BEFORE DELETE ON events
            BEGIN SELECT RAISE(ABORT, 'events are append-only'); END""")
        db.execute("PRAGMA user_version=1")
        db.execute("INSERT INTO events VALUES (?,?,?,?)",
                   (legacy["event_id"], legacy["session_id"], 1, serialized))
    return legacy, serialized


class StoreReopenTests(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(target, side_effect=AssertionError("offline test: no network"))
            guard.start()
            self.addCleanup(guard.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "events.sqlite"

    def inspect(self, path=None):
        path = self.path if path is None else path
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return (db.execute("PRAGMA user_version").fetchone()[0],
                    db.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall(),
                    db.execute("SELECT envelope FROM events ORDER BY session_id, seq").fetchall())

    def test_new_empty_database_initializes_once_then_reopens_byte_identically(self):
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [])
        version, schema, rows = self.inspect()
        self.assertEqual(version, 2)
        self.assertIn("events_no_replace", {name for name, _ in schema})
        self.assertEqual(rows, [])
        initial = digest(self.path)
        for _ in range(3):
            with EventStore(self.path) as db:
                self.assertEqual(db.replay(), [])
            self.assertEqual(digest(self.path), initial)

    def test_current_database_replay_export_and_append_digests(self):
        with EventStore(self.path) as db:
            db.append(event(1))
        initial = digest(self.path)
        for _ in range(3):
            with EventStore(self.path) as db:
                self.assertEqual(db.replay(), [{**event(1), "seq": 1}])
                export = io.StringIO()
                self.assertEqual(db.export_jsonl(export), 1)
                self.assertEqual(json.loads(export.getvalue()), {**event(1), "seq": 1})
            self.assertEqual(digest(self.path), initial)
        with EventStore(self.path) as db:
            db.append(event(2))
        after = digest(self.path)
        self.assertNotEqual(after, initial)
        with EventStore(self.path) as db:
            self.assertEqual([row["seq"] for row in db.replay()], [1, 2])
        self.assertEqual(digest(self.path), after)

    def test_migration_changes_digest_once_preserving_legacy_record_bytes(self):
        legacy, serialized = original_v1(self.path)
        original_digest = digest(self.path)
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [legacy])
            stream = io.StringIO()
            self.assertEqual(db.export_jsonl(stream), 1)
            self.assertEqual(json.loads(stream.getvalue()), legacy)
        version, schema, rows = self.inspect()
        self.assertEqual(version, 2)
        self.assertIn("events_no_replace", {name for name, _ in schema})
        self.assertEqual(rows, [(serialized,)])
        migrated_digest = digest(self.path)
        self.assertNotEqual(migrated_digest, original_digest)
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [legacy])
        self.assertEqual(digest(self.path), migrated_digest)
        with EventStore(self.path) as db:
            db.append(event(2))
            self.assertEqual(db.replay(), [legacy, {**event(2), "seq": 2}])
        self.assertEqual(self.inspect()[2][0], (serialized,))

    def test_failed_v1_migration_rolls_back_version_schema_and_record(self):
        legacy, serialized = original_v1(self.path)
        before = self.inspect()
        original_digest = digest(self.path)
        with patch.object(module, "V2_STATEMENTS", (*module.V2_STATEMENTS, "INVALID SQL")):
            with self.assertRaises(sqlite3.OperationalError):
                EventStore(self.path)
        self.assertEqual(self.inspect(), before)
        self.assertEqual(self.inspect()[0], 1)
        self.assertEqual(self.inspect()[2], [(serialized,)])
        self.assertEqual(digest(self.path), original_digest)
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [legacy])
        self.assertEqual(self.inspect()[0], 2)

    def test_new_database_failed_migration_does_not_adopt_partial_schema(self):
        with patch.object(module, "V2_STATEMENTS", (*module.V2_STATEMENTS, "INVALID SQL")):
            with self.assertRaises(sqlite3.OperationalError):
                EventStore(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [])
        self.assertEqual(self.inspect()[0], 2)

    def test_reopening_modified_or_unknown_schema_fails_without_mutation(self):
        modified_path = self.path
        unknown_path = self.path.with_name("unknown.sqlite")
        for path, sql in ((modified_path, "DROP TRIGGER events_no_delete"),
                          (unknown_path, "PRAGMA user_version=99")):
            with self.subTest(sql=sql):
                with EventStore(path) as db:
                    db.append(event(1))
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute(sql)
                before = self.inspect(path)
                initial = digest(path)
                with self.assertRaises(ValidationError):
                    EventStore(path)
                self.assertEqual(digest(path), initial)
                self.assertEqual(self.inspect(path), before)

    def test_append_only_triggers_remain_effective_on_reopened_store(self):
        with EventStore(self.path) as db:
            db.append(event(1))
        initial = digest(self.path)
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [{**event(1), "seq": 1}])
        self.assertEqual(digest(self.path), initial)
        with closing(sqlite3.connect(self.path)) as db:
            statements = (
                ("UPDATE events SET envelope='{}'", ()),
                ("DELETE FROM events", ()),
                ("INSERT OR REPLACE INTO events VALUES(?,?,?,?)", (uid(1), uid(1000), 1, "{}")),
                ("INSERT OR REPLACE INTO events(rowid,event_id,session_id,seq,envelope) VALUES(1,?,?,?,?)",
                 (uid(2), uid(2000), 1, "{}")),
            )
            for sql, params in statements:
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql, params)
                db.rollback()
        self.assertEqual(digest(self.path), initial)
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [{**event(1), "seq": 1}])

    def test_reopen_still_serializes_with_concurrent_writer_lock(self):
        with EventStore(self.path) as db:
            db.append(event(1))
        initial = digest(self.path)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as locked:
            locked.execute("BEGIN IMMEDIATE")
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    EventStore(self.path, timeout=0.01)
            finally:
                locked.rollback()
        self.assertEqual(digest(self.path), initial)
        with EventStore(self.path) as db:
            self.assertEqual(db.replay(), [{**event(1), "seq": 1}])
        self.assertEqual(digest(self.path), initial)


if __name__ == "__main__":
    unittest.main()
