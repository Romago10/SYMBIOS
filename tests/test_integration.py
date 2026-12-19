"""REV-01 cross-module synthetic verification (no inference or human records).

The expected-failure tests expose known provenance and byte-integrity gaps;
promote them to normal passing regressions when the owning issues are fixed.
"""
import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from praxis.metrics import build_report
from praxis.runner import run_matched
from praxis.tasks import get_task, score
from symbios.cli import create_demo
from symbios.policy import FakeModel
from symbios.store import EventStore


def phase(session, name):
    return next(group for group in session["groups"] if group["phase"] == name)


def clone_into_store(events):
    """Reappend synthetic fixtures through the real envelope validator."""
    with EventStore(":memory:") as store:
        for event in events:
            store.append(event)
        return store.replay()


class IntegrationReviewTests(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(target, side_effect=AssertionError("offline review: no network"))
            guard.start()
            self.addCleanup(guard.stop)

    def test_actual_policy_requests_match_audited_context_and_public_task(self):
        with EventStore(":memory:") as store, patch.object(
            FakeModel, "select", autospec=True, side_effect=FakeModel.select
        ) as selector:
            run = run_matched(store, seed=42)
            requests = [call.args[1] for call in selector.call_args_list]
            cursor = 0
            for sid in run.session_ids:
                events = store.replay(sid)
                condition = events[0]["payload"]["configuration"]["condition_assignment"]
                for e in events:
                    if e["event_type"] != "assistance":
                        continue
                    request = requests[cursor]
                    cursor += 1
                    task = get_task(e["task_id"])
                    prefix = events[:e["seq"] - 1]
                    presentation = next(x for x in prefix if x["event_type"] ==
                                        "task_presented" and x["task_id"] == e["task_id"])
                    payload = request.as_payload()
                    self.assertEqual(task.presented_payload(), presentation["payload"])
                    self.assertEqual(set(payload), {"prompt", "schema", "columns", "ordered",
                        "concept", "attempts", "confirmed_rules", "requested"})
                    for key in ("prompt", "schema", "columns", "ordered", "concept"):
                        self.assertEqual(payload[key], presentation["payload"][key])
                    self.assertEqual(payload["attempts"], [
                        {"attempt_index": 1, "empty_submission": False}])
                    self.assertEqual(task.split, "training")
                    self.assertEqual(e["condition"], condition)
                    self.assertEqual(request.confirmed_rules,
                                     tuple(e["payload"]["context_rule_ids"]))
                    self.assertTrue(all(ref in {x["event_id"] for x in prefix}
                                        for ref in e["evidence_ids"]))
                    if condition == "baseline":
                        self.assertEqual(request.confirmed_rules, ())
                        self.assertEqual(e["payload"]["context_confirmation_ids"], [])
                    else:
                        self.assertEqual(len(request.confirmed_rules), 1)
                        refs = e["payload"]["context_confirmation_ids"]
                        confirmation = next(x for x in prefix if x["event_id"] == refs[0])
                        self.assertEqual(confirmation["event_type"], "context_confirmed")
                        self.assertEqual(confirmation["actor"], "human")
                        self.assertEqual(confirmation["payload"]["scope"], "task")
                        self.assertEqual(confirmation["payload"]["fact"], request.confirmed_rules[0])
                        self.assertEqual(confirmation["task_id"], e["task_id"])
                    self.assertEqual(e["model_id"], FakeModel.model_id)
                    self.assertFalse(e["payload"]["model_backed"])
            self.assertEqual(cursor, len(requests))
            self.assertEqual(cursor, 8)

    def test_four_seeds_twice_reproduce_semantics_not_runtime_metadata(self):
        for seed in (0, 1, 42, 43):
            signatures = []
            for _ in range(2):
                with EventStore(":memory:") as store:
                    run = run_matched(store, seed=seed)
                    events = store.replay()
                    self.assertEqual(len(events), 148)
                    report = build_report(events)
                    arms = {s["configuration"]["condition_assignment"]: s for s in report["sessions"]}
                    first = store.replay(run.session_ids[0])[0]["payload"]["configuration"]
                    self.assertEqual(first["condition_assignment"], "adaptive" if seed % 2 else "baseline")
                    self.assertEqual(len(arms), 2)
                    self.assertTrue(all(s["status"] == "completed" for s in arms.values()))
                    for name, session in arms.items():
                        self.assertEqual(phase(session, "training")["accuracy"]["numerator"],
                                         4 if name == "baseline" else 6)
                        self.assertEqual(phase(session, "training")["accuracy"]["denominator"], 12)
                        transfer = phase(session, "transfer")
                        self.assertEqual((transfer["accuracy"]["numerator"], transfer["accuracy"]["denominator"],
                                          transfer["accuracy"]["missing"]), (4, 5, 1))
                        self.assertIsNone(session["acquisition"]["value"])
                        self.assertFalse(session["retention_collected"])
                    self.assertEqual(phase(arms["baseline"], "transfer")["accuracy"],
                                     phase(arms["adaptive"], "transfer")["accuracy"])
                    signatures.append({name: (s["task_plan"], [
                        (g["phase"], g["accuracy"], g["tasks"]) for g in s["groups"]
                    ]) for name, s in arms.items()})
            self.assertEqual(signatures[0], signatures[1], f"seed {seed}")

    def test_scorer_cannot_attach_or_read_existing_event_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.sqlite"
            with EventStore(path) as store:
                run_matched(store, seed=42)
                original = store.replay()
                quoted = str(path).replace("'", "''")
                candidates = (f"ATTACH DATABASE '{quoted}' AS own_events",
                              "SELECT envelope AS region FROM events",
                              "SELECT name AS region FROM sqlite_master",
                              "INSERT INTO tickets(region) VALUES ('test')")
                for candidate in candidates:
                    with self.subTest(candidate=candidate):
                        result = score("filter-null-training", candidate)
                        self.assertIs(result.correct, False)
                self.assertEqual(store.replay(), original)

    def test_non_synthetic_mode_rejected_and_exports_remain_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)/"demo"
            manifest = create_demo(directory, seed=43)
            raw = [json.loads(line) for line in (directory/"events.jsonl").read_text().splitlines()]
            # A read-only SQLite URI preserves the original artifact bytes.
            with closing(sqlite3.connect((directory/"events.sqlite").as_uri() + "?mode=ro",
                                         uri=True)) as db:
                replay = [json.loads(row[0]) for row in db.execute(
                    "SELECT envelope FROM events ORDER BY session_id, seq")]
                self.assertEqual(replay, raw)
            for filename, metadata in manifest["artifacts"].items():
                self.assertEqual(hashlib.sha256((directory/filename).read_bytes()).hexdigest(),
                                 metadata["sha256"])
            for e in raw:
                if e["event_type"] == "session_started":
                    cfg = e["payload"]["configuration"]
                    self.assertEqual(cfg["participant_id"], "synthetic-scripted-role")
                    self.assertEqual(cfg["data_mode"], "synthetic")
                    self.assertEqual(cfg["consent_status"], "not_applicable_synthetic")
                    # This changes only the label of synthetic fixture data.
                    cfg["data_mode"] = "human"
            changed = build_report(clone_into_store(raw))
            self.assertTrue(all(s["status"] == "unreportable" and
                                s["reason"] == "non_synthetic_mode_not_supported"
                                for s in changed["sessions"]))
            self.assertEqual(changed["matched_comparisons"], [])

    def test_policy_failure_does_not_emit_assistance_or_completed_bundle(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                FakeModel, "select", side_effect=RuntimeError("synthetic adapter failure")
        ) as selector:
            directory = Path(tmp)/"demo"
            from symbios.policy import PolicyError
            with self.assertRaises(PolicyError):
                create_demo(directory, seed=42)
            self.assertEqual(selector.call_count, 1)
            manifest = json.loads((directory/"manifest.json").read_text())
            self.assertEqual(manifest["status"], "incomplete")
            self.assertEqual(manifest["error_type"], "PolicyError")
            self.assertFalse((directory/"report.html").exists())
            with EventStore(directory/"events.sqlite") as store:
                rows = store.replay()
                self.assertEqual(len({e["session_id"] for e in rows}), 1)
                self.assertEqual(rows[-1]["event_type"], "session_ended")
                self.assertEqual(rows[-1]["payload"]["status"], "incomplete")
                self.assertFalse(any(e["event_type"] == "assistance" for e in rows))
                report = build_report(rows)
                self.assertEqual(report["sessions"][0]["status"], "incomplete")

    @unittest.expectedFailure
    def test_reopen_current_schema_should_preserve_database_artifact_bytes(self):
        # Known integrity/usability defect: EventStore currently writes
        # PRAGMA user_version on every open, even when no migration is needed.
        # An ordinary read-only SQLite URI already preserves the digest.
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)/"demo"
            manifest = create_demo(directory)
            path = directory/"events.sqlite"
            digest = manifest["artifacts"]["events.sqlite"]["sha256"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            with EventStore(path) as store:
                self.assertEqual(len(store.replay()), manifest["event_count"])
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

    @unittest.expectedFailure
    def test_report_must_exclude_conflicting_model_backed_provenance(self):
        # Known defect on merged main: _review checks model_id/policy_version
        # but not the assistance model_backed flag against the session config.
        # Store accepts this syntactically valid event; metrics must not
        # silently attribute it to a non-model-backed condition.
        with EventStore(":memory:") as store:
            run_matched(store, seed=42)
            events = copy.deepcopy(store.replay())
        assistance = next(e for e in events if e["event_type"] == "assistance")
        affected = assistance["session_id"]
        assistance["payload"]["model_backed"] = True
        report = build_report(clone_into_store(events))
        session = next(s for s in report["sessions"] if s["session_id"] == affected)
        self.assertNotEqual(session["status"], "completed")
        self.assertGreater(phase(session, "training")["accuracy"]["excluded"], 0)


if __name__ == "__main__":
    unittest.main()
