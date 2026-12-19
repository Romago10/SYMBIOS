"""Actual paired synthetic sessions; no human records or network."""
import json
import unittest
from io import StringIO
from unittest.mock import patch
from uuid import UUID

from praxis.metrics import build_report
from praxis.runner import run_matched
from praxis.tasks import ScoreResult
from symbios.store import EventStore


class RunnerTests(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            p = patch(target, side_effect=AssertionError("network forbidden"))
            p.start()
            self.addCleanup(p.stop)

    def test_actual_paired_sessions_and_plan(self):
        with EventStore(":memory:") as store:
            run = run_matched(store, seed=42, run_id=str(UUID(int=55)))
            sessions = [store.replay(sid) for sid in run.session_ids]
            self.assertEqual(len(sessions), 2)
            configs = [s[0]["payload"]["configuration"] for s in sessions]
            self.assertEqual([c["condition_assignment"] for c in configs], ["baseline", "adaptive"])
            self.assertEqual([c["execution_order"] for c in configs], [1,2])
            self.assertTrue(all(c["data_mode"] == "synthetic" for c in configs))
            self.assertTrue(all(c["consent_status"] == "not_applicable_synthetic" for c in configs))
            plans = [[{k: v for k, v in i.items() if k!="condition"} for i in c["task_plan"]]
                     for c in configs]
            self.assertEqual(plans[0], plans[1])
            self.assertEqual(len(plans[0]), 12)
            training = {i["task_id"] for i in plans[0] if i["phase"]=="training"}
            probes = {i["task_id"] for i in plans[0] if i["phase"]=="transfer"}
            self.assertEqual((len(training),len(probes)),(6,6))
            self.assertFalse(training & probes)
            for events in sessions:
                self.assertEqual(events[-1]["payload"]["status"], "completed")
                self.assertEqual([e["seq"] for e in events], list(range(1,len(events)+1)))
                seen = {}
                for event in events:
                    self.assertTrue(all(ref in seen for ref in event["evidence_ids"]))
                    if event["event_type"]=="outcome":
                        self.assertEqual(len([ref for ref in event["evidence_ids"]
                                             if seen[ref]["event_type"]=="attempt"]), 1)
                        self.assertEqual(event["payload"]["evidence"]["source"],"machine-verified")
                    if event["task_id"] in probes:
                        self.assertEqual(event["condition"],"unaided")
                        self.assertNotEqual(event["event_type"],"assistance")
                    if event["event_type"]=="attempt":
                        self.assertIsNone(event["payload"]["elapsed_ms"])
                    seen[event["event_id"]] = event
            arms = {s["configuration"]["condition_assignment"]: s for s in build_report(store.replay())["sessions"]}
            self.assertEqual(arms["baseline"]["status"],"completed")
            self.assertEqual(arms["adaptive"]["status"],"completed")

    def test_scripted_policy_difference_not_probe_carryover(self):
        with EventStore(":memory:") as store:
            run_matched(store,seed=42)
            report = build_report(store.replay())
            cohorts = {s["configuration"]["condition_assignment"]:s for s in report["sessions"]}
            baseline = cohorts["baseline"]
            adaptive = cohorts["adaptive"]
            def group(s, phase): return next(g for g in s["groups"] if g["phase"]==phase)
            x,y = group(baseline,"training"),group(adaptive,"training")
            self.assertEqual((x["accuracy"]["numerator"],x["accuracy"]["denominator"]),(4,12))
            self.assertEqual((y["accuracy"]["numerator"],y["accuracy"]["denominator"]),(6,12))
            self.assertEqual(x["prompt_use"]["numerator"],4)
            self.assertEqual(y["prompt_use"]["numerator"],4)
            self.assertEqual(group(adaptive,"transfer")["accuracy"],group(baseline,"transfer")["accuracy"])
            paired = report["matched_comparisons"][0]["phases"]
            self.assertAlmostEqual(paired["training"]["value"],2/6)
            self.assertEqual(paired["transfer"]["value"],0)
            self.assertEqual(paired["transfer"]["missing"],1)
            self.assertIn("not evidence of human learning",report["interpretation"])

    def test_seed_reproducibility_and_reverse_execution_order(self):
        signatures = []
        for _ in range(2):
            with EventStore(":memory:") as store:
                run=run_matched(store,seed=7)
                self.assertEqual(store.replay(run.session_ids[0])[0]["payload"]["configuration"]["condition_assignment"],"adaptive")
                report=build_report(store.replay())
                signatures.append({s["configuration"]["condition_assignment"]: (
                    s["task_plan"], [(g["phase"],g["accuracy"],g["tasks"]) for g in s["groups"]])
                    for s in report["sessions"]})
        self.assertEqual(signatures[0],signatures[1])

    def test_duplicate_run_rejected_before_writing(self):
        with EventStore(":memory:") as store:
            rid = str(UUID(int=9))
            run_matched(store,seed=1,run_id=rid)
            before = store.replay()
            with self.assertRaises(ValueError):
                run_matched(store,seed=1,run_id=rid)
            self.assertEqual(store.replay(),before)

    def test_bad_seed_or_run_id_rejected_without_events(self):
        with EventStore(":memory:") as store:
            for seed in (-1,True,2**32,1.0):
                with self.subTest(seed=seed),self.assertRaises(ValueError):
                    run_matched(store,seed=seed)
            with self.assertRaises(ValueError):
                run_matched(store,run_id="not-a-uuid")
            self.assertEqual(store.replay(),[])

    def test_failure_records_incomplete_session_and_missing_opportunity(self):
        with EventStore(":memory:") as store:
            with patch("praxis.runner.score",side_effect=RuntimeError("synthetic injected failure")):
                with self.assertRaises(RuntimeError):
                    run_matched(store,seed=0)
            events=store.replay()
            self.assertEqual(events[-1]["payload"]["status"],"incomplete")
            report=build_report(events)
            self.assertEqual(report["sessions"][0]["status"],"incomplete")
            training=next(g for g in report["sessions"][0]["groups"] if g["phase"]=="training")
            self.assertEqual(training["accuracy"]["missing"],1)
            self.assertEqual(training["accuracy"]["value"],None)
            transfer=next(g for g in report["sessions"][0]["groups"] if g["phase"]=="transfer")
            self.assertEqual(transfer["accuracy"]["missing"],6)
            self.assertEqual(report["matched_comparisons"][0]["status"],"unavailable")

    def test_missing_first_error_stops_before_correction(self):
        with EventStore(":memory:") as store:
            with patch("praxis.runner.score",return_value=ScoreResult(None,"timeout",1.0)):
                with self.assertRaisesRegex(RuntimeError,"observed error"):
                    run_matched(store,seed=0)
            records=store.replay()
            self.assertEqual(records[-1]["payload"]["status"],"incomplete")
            self.assertNotIn("correction",{e["event_type"] for e in records})
            outcome=next(e for e in records if e["event_type"]=="outcome")
            self.assertIsNone(outcome["payload"]["correct"])

    def test_jsonl_and_report_serialize_and_report_does_not_modify_history(self):
        with EventStore(":memory:") as store:
            run_matched(store,seed=42)
            before=store.replay()
            raw=StringIO()
            count=store.export_jsonl(raw)
            records=[json.loads(line) for line in raw.getvalue().splitlines()]
            self.assertEqual(len(records),count)
            self.assertEqual(records,before)
            json.dumps(build_report(records),allow_nan=False)
            self.assertEqual(store.replay(),before)


if __name__ == "__main__":
    unittest.main()
