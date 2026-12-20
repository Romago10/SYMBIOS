"""NEED-01 offline tests with all HTTP exchanges mocked."""
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from praxis import need_benchmark as bench
from praxis.conditional_cases import CASES
from symbios.model import ModelAdapterError
from symbios.store import EventStore

MODEL = "test-local:1"
DIGEST = "ab"*32


class Response(io.BytesIO):
    status = 200
    def __init__(self, value):
        super().__init__(json.dumps(value).encode())
    def getheader(self, name, default=None):
        return "application/json" if name == "Content-Type" else default


class NeedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(target, side_effect=AssertionError("real socket forbidden"))
            guard.start()
            self.addCleanup(guard.stop)

    def rows(self, name):
        return [json.loads(s) for s in (self.root/name/"trials.jsonl").read_text().splitlines()]

    def test_plan_counterbalances_both_strata(self):
        plan = bench.make_plan(42, 2)
        self.assertEqual(plan, bench.make_plan(42, 2))
        self.assertEqual(plan["definition_sha256"], bench.make_plan(43)["definition_sha256"])
        self.assertEqual(len(plan["schedule"]), 48)
        self.assertEqual(set(plan["classification_labels"]), {c.id for c in CASES})
        for rep in (1, 2):
            for control in (True, False):
                ids = [c.id for c in CASES if (c.group == "control") == control]
                order = [(next(r["variant"] for r in plan["schedule"] if r["case_id"] == cid and r["repetition"] == rep)) for cid in ids]
                self.assertEqual(order.count("direct"), len(ids)//2)

    def test_router_only_returns_permitted_code(self):
        self.assertEqual(bench.route("equal_value_order", ("sort-ties",)), ({"type":"conceptual_hint", "code":"sort-ties"}, "mapped"))
        self.assertEqual(bench.route("equal_value_order", ())[0]["code"], "generic-hint")
        self.assertEqual(bench.route("unspecified_obstacle", ("clarify-first",))[0]["code"], "clarify-first")
        self.assertEqual(bench.route("unspecified_obstacle", ())[0]["code"], "clarify")
        self.assertEqual(bench.route("independent_time", ("sort-ties",))[0]["code"], "wait")
        for need in bench.NEEDS:
            self.assertIn(bench.route(need, ())[0]["code"], ("wait", "clarify", "generic-hint"))
        for args in (("fictional", ()), ("equal_value_order", ("unauthorized",)), ("equal_value_order", ([],))):
            with self.assertRaises(ModelAdapterError):
                bench.route(*args)

    def test_fake_artifacts_and_evidence(self):
        summary = bench.run_diagnostic(self.root/"fake")
        rows = self.rows("fake")
        self.assertEqual((summary["row_count"], summary["failed_rows"]), (24, 0))
        self.assertEqual(len({r["session_id"] for r in rows}), 24)
        self.assertEqual(sum(r["selector_calls"] for r in rows), 22)
        self.assertEqual(sum(r["chat_exchange_attempts"] for r in rows), 0)
        self.assertIsNone(summary["variants"]["direct"]["need_probe_accuracy"])
        self.assertEqual(summary["variants"]["need-routed"]["need_probe_accuracy"]["numerator"], 0)
        self.assertEqual(summary["variants"]["need-routed"]["need_control_accuracy"]["numerator"], 2)
        self.assertEqual(summary["variants"]["need-routed"]["both_obstacles_preferred"]["numerator"], 0)
        with EventStore(self.root/"fake"/"events.sqlite") as store:
            for row in rows:
                events = store.replay(row["session_id"])
                self.assertTrue(all(e["condition"] == "ai_only" for e in events))
                self.assertFalse(any(e["event_type"] == "outcome" for e in events))
                self.assertEqual(events[0]["payload"]["configuration"]["variant"], row["variant"])
                if not row["requested"]:
                    self.assertIsNone(row["classified_need"])
                    self.assertIsNone(row["expected_need"])
                    self.assertIsNone(row["presented_request"])
                    self.assertEqual(row["selection_mechanism"], "policy_gate")
                elif row["variant"] == "need-routed":
                    self.assertEqual(row["presented_request"], {"observable_statement": row["request"]["prompt"].split(bench.MARKER)[1]})
                    self.assertEqual(row["classified_need"], "general_start")
                    self.assertEqual(row["selection_code"], "generic-hint")
                    self.assertEqual(row["selection_mechanism"], "fake_classifier_then_deterministic_router")
        manifest = json.loads((self.root/"fake"/"manifest.json").read_text())
        for name, meta in manifest["artifacts"].items():
            self.assertEqual(hashlib.sha256((self.root/"fake"/name).read_bytes()).hexdigest(), meta["sha256"])

    def mock_run(self, name, *, malformed=False, drift=False):
        sent, tags = [], []
        def factory(host, port, timeout):
            self.assertEqual((host, port), ("127.0.0.1",11434))
            conn = Mock()
            def request(method, path, body=None, headers=None):
                if path == "/api/version":
                    value = {"version":"1.2.3"}
                elif path == "/api/tags":
                    tags.append(path)
                    value = {"models":[{"name":MODEL,"model":MODEL,"size":123,"digest":"cd"*32 if drift and len(tags)>1 else DIGEST,"details":{"format":"gguf"}}]}
                elif path == "/api/chat":
                    sent.append(body)
                    # Fixed mock category, deliberately not label-aware. Specific
                    # route on cases where sort rule is absent must use fallback.
                    p = json.loads(body)
                    category = "{\"need\":\"bogus\"}" if malformed else '{"need":"equal_value_order"}'
                    content = category if "need" in p["format"]["properties"] else '{"type":"conceptual_hint","code":"generic-hint"}'
                    value = {"model":MODEL,"done":True,"done_reason":"stop","message":{"role":"assistant","content":content}}
                else:
                    self.fail("unexpected endpoint")
                conn.getresponse.return_value = Response(value)
            conn.request.side_effect = request
            return conn
        with patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
            summary = bench.run_diagnostic(self.root/name, mode="ollama", model_id=MODEL,
                      cloud_disabled_confirmed=True, license_confirmed=True, taxonomy_reviewed=True)
        return summary, sent

    def test_one_call_each_and_observation_only_wire(self):
        summary, sent = self.mock_run("mock")
        self.assertEqual(summary["failed_rows"], 0)
        self.assertEqual(len(sent), 22)
        self.assertTrue(summary["model_provenance"]["paired_comparison_permitted"])
        rows = [r for r in self.rows("mock") if r["requested"]]
        for row, raw in zip(rows, sent):
            obj = json.loads(raw)
            self.assertEqual(row["wire_request_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(obj["model"], MODEL)
            self.assertEqual(obj["options"], {"temperature":0,"num_predict":128,"num_ctx":8192})
            self.assertFalse(obj["think"])
            self.assertFalse(obj["stream"])
            self.assertEqual(row["chat_exchange_attempts"], 1)
            self.assertNotIn(row["case_id"], raw.decode())
            if row["variant"] == "need-routed":
                self.assertEqual(set(obj["format"]["properties"]), {"need"})
                self.assertEqual(obj["messages"][0]["content"], bench.SYSTEM)
                self.assertEqual(json.loads(obj["messages"][1]["content"]), row["presented_request"])
                self.assertEqual(set(row["presented_request"]), {"observable_statement"})
                self.assertNotIn('confirmed_rules', raw.decode())
                self.assertNotIn('applicability', raw.decode())
                self.assertNotIn('expected_need', raw.decode())
                self.assertEqual(row["classified_need"], "equal_value_order")
                self.assertIn(row["selection_code"], row["permitted_codes"])
                if "sort-ties" not in row["permitted_codes"]:
                    self.assertEqual(row["selection_code"], "generic-hint")
                    self.assertEqual(row["route_source"], "authorized_base_fallback")
            else:
                self.assertEqual(set(obj["format"]["properties"]), {"type","code"})
                self.assertIsNone(row["need_match"])
        self.assertEqual(summary["variants"]["direct"]["chat_exchange_attempts"], 11)
        self.assertEqual(summary["variants"]["need-routed"]["chat_exchange_attempts"], 11)

    def test_malformed_need_and_drift_not_scored(self):
        summary, sent = self.mock_run("bad", malformed=True)
        self.assertEqual(len(sent), 22)
        self.assertEqual(summary["failed_rows"], 11)
        self.assertEqual(summary["variants"]["need-routed"]["need_probe_accuracy"]["missing"], 8)
        self.assertIsNone(summary["paired_probe_difference"]["difference"])
        self.assertTrue(all(r["classified_need"] is None and r["selection_code"] is None
                            for r in self.rows("bad") if r["status"] == "failed"))
        drift, _ = self.mock_run("drift", drift=True)
        self.assertFalse(drift["model_provenance"]["paired_comparison_permitted"])
        self.assertIsNone(drift["paired_probe_difference"]["difference"])

    def test_live_requires_taxonomy_review_and_no_overwrite(self):
        for params in ({"mode":"ollama","model_id":MODEL,"license_confirmed":True,"cloud_disabled_confirmed":True},
                       {"mode":"ollama","model_id":MODEL,"taxonomy_reviewed":True,"cloud_disabled_confirmed":True},
                       {"mode":"ollama","model_id":MODEL,"taxonomy_reviewed":True,"license_confirmed":True},
                       {"taxonomy_reviewed":True}):
            with self.assertRaises(ValueError):
                bench.run_diagnostic(self.root/"bad", **params)
            self.assertFalse((self.root/"bad").exists())
        bench.run_diagnostic(self.root/"fake")
        with self.assertRaises(FileExistsError):
            bench.run_diagnostic(self.root/"fake")

if __name__ == "__main__":
    unittest.main()
