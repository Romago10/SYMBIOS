"""LIVE-01 regression suite; all Ollama HTTP exchanges are mocked."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from praxis import selector_benchmark as bench
from praxis.metrics import build_report
from praxis.selector_cases import CASES
from symbios.policy import AdapterRequest, FakeModel, PolicyError
from symbios.store import EventStore

MODEL = "synthetic-test:1"
DIGEST = "ab" * 32


class Response(io.BytesIO):
    status = 200

    def __init__(self, value):
        super().__init__(json.dumps(value).encode())

    def getheader(self, name, default=None):
        return "application/json" if name == "Content-Type" else default


class SelectorBenchmarkTests(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(target, side_effect=AssertionError("real network forbidden"))
            guard.start()
            self.addCleanup(guard.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def rows(self, name="demo"):
        return [json.loads(line) for line in (self.root/name/"trials.jsonl").read_text().splitlines()]

    def fake(self, name="demo", **options):
        return bench.run_benchmark(self.root/name, **options)

    def test_frozen_catalog_digest_and_balanced_order(self):
        plan = bench.make_plan(42, 2)
        self.assertEqual(plan, bench.make_plan(42, 2))
        self.assertEqual(len(plan["cases"]), 12)
        self.assertEqual(len(plan["schedule"]), 48)
        self.assertEqual(plan["catalog_sha256"], hashlib.sha256(bench._json({
            "cases": plan["cases"], "vocabulary": plan["vocabulary"]}).encode()).hexdigest())
        self.assertEqual(plan["catalog_sha256"], bench.make_plan(43)["catalog_sha256"])
        for case in CASES:
            orders = [[i["arm"] for i in plan["schedule"] if i["case_id"] == case.id
                       and i["repetition"] == rep] for rep in (1, 2)]
            self.assertEqual(orders[0], orders[1][::-1])
            self.assertNotEqual(case.task("training").task_id, case.task("probe").task_id)
        for rep in (1, 2):
            firsts = [i["arm"] for n, i in enumerate(plan["schedule"]) if n % 2 == 0
                      and i["repetition"] == rep]
            self.assertEqual(firsts.count("fixed"), 6)
        for seed, reps in ((True, 1), (-1, 1), (1, True), (1, 0), (1, 11)):
            with self.assertRaises(ValueError):
                bench.make_plan(seed, reps)

    def test_fake_bundle_counts_and_actual_weak_competing_selector(self):
        summary = self.fake()
        rows = self.rows()
        self.assertEqual(summary["mode"], "fake")
        self.assertEqual((summary["row_count"], summary["failed_rows"]), (24, 0))
        self.assertEqual(len(rows), 24)
        self.assertEqual(len({r["session_id"] for r in rows}), 24)
        self.assertEqual(sum(r["selector_calls"] for r in rows), 22)
        self.assertEqual(sum(r["chat_exchange_attempts"] for r in rows), 0)
        self.assertEqual(summary["arms"]["fixed"]["preferred_availability"]["numerator"], 7)
        self.assertEqual(summary["arms"]["adaptive"]["preferred_availability"]["numerator"], 11)
        self.assertEqual(summary["arms"]["fixed"]["preferred_selection"]["numerator"], 5)
        self.assertEqual(summary["arms"]["adaptive"]["preferred_selection"]["numerator"], 6)
        self.assertEqual(summary["arms"]["adaptive"]["competing_rule_preferred_selection"]["denominator"], 4)
        self.assertEqual(summary["arms"]["adaptive"]["competing_rule_preferred_selection"]["numerator"], 0)
        self.assertEqual(summary["paired_preferred_difference"]["eligible_observed_pairs"], 7)
        self.assertEqual(summary["paired_preferred_difference"]["preferred_not_available_in_both"], 4)
        self.assertEqual(summary["paired_preferred_difference"]["value"], 0)
        manifest = json.loads((self.root/"demo"/"manifest.json").read_text())
        self.assertEqual(manifest["status"], "completed")
        for name, meta in manifest["artifacts"].items():
            raw = (self.root/"demo"/name).read_bytes()
            self.assertEqual(meta["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(meta["bytes"], len(raw))
        self.assertIn("not human learning", summary["interpretation"])

    def test_policy_requests_only_allowlisted_and_match_each_arm_except_context(self):
        self.fake()
        rows = self.rows()
        for case in CASES:
            pair = {r["arm"]: r for r in rows if r["case_id"] == case.id}
            f, a = pair["fixed"], pair["adaptive"]
            if not case.requested:
                for row in pair.values():
                    self.assertEqual(row["status"], "policy_gate")
                    self.assertEqual(row["selection_code"], "wait")
                    self.assertEqual(row["selector_calls"], 0)
                    self.assertIsNone(row["request"])
                    self.assertIsNone(row["observed_model_id"])
                    self.assertFalse(row["observed_model_backed"])
                continue
            self.assertEqual(set(a["request"]), {"prompt", "schema", "columns", "ordered", "concept",
                                                  "attempts", "confirmed_rules", "requested"})
            self.assertEqual(f["request"]["confirmed_rules"], [])
            self.assertEqual([r["id"] for r in a["request"]["confirmed_rules"]], list(case.adaptive_rules))
            self.assertEqual({k: v for k, v in f["request"].items() if k != "confirmed_rules"},
                             {k: v for k, v in a["request"].items() if k != "confirmed_rules"})
            self.assertNotIn("preferred_codes", a["request"])
            self.assertNotIn("rationale", a["request"])
            self.assertNotIn("candidate", a["request"])
            self.assertNotIn("outcome", a["request"])
            self.assertEqual(a["request"]["attempts"], [{"attempt_index": i, "empty_submission": e}
                                 for i, e in enumerate(case.attempts, 1)])
        self.assertEqual({r["case_id"] for r in rows if r["preferred_available"] is False},
                         {"null-relevant", "order-competing", "count-competing", "join-competing"})

    def test_committed_ai_only_evidence_training_before_heldout_and_no_scores(self):
        self.fake()
        with EventStore(self.root/"demo"/"events.sqlite") as store:
            all_events = store.replay()
            for row in self.rows():
                events = store.replay(row["session_id"])
                self.assertTrue(all(e["condition"] == "ai_only" for e in events))
                self.assertFalse(any(e["event_type"] == "outcome" for e in events))
                event = next(e for e in events if e["event_id"] == row["assistance_event_id"])
                self.assertEqual(event["payload"]["selection_code"], row["selection_code"])
                self.assertEqual(event["model_id"], row["observed_model_id"])
                self.assertEqual(event["payload"]["model_backed"], row["observed_model_backed"])
                self.assertEqual(events[-1]["payload"]["status"], "completed")
                by_id = {e["event_id"]: e for e in events}
                for ref in event["payload"]["context_confirmation_ids"]:
                    confirmation = by_id[ref]
                    self.assertEqual(confirmation["event_type"], "context_confirmed")
                    self.assertLess(confirmation["seq"], event["seq"])
                    self.assertTrue(confirmation["task_id"].endswith("-training"))
                probe = next((e for e in events if e["event_type"] == "task_presented"
                              and e["payload"]["split"] == "probe"), None)
                if probe:
                    self.assertTrue(all(e["seq"] < probe["seq"] for e in events
                                        if e["event_type"] == "context_confirmed"
                                        and e["task_id"].endswith("-training")))
        self.assertTrue(all(s["status"] == "unreportable" for s in build_report(all_events)["sessions"]))

    def test_projection_guard_blocks_changed_input_before_selector(self):
        expected = AdapterRequest("synthetic", ("x",), ("x",), False, "filtering", (), (), True)
        adapter = Mock(model_id="fake", model_backed=False)
        guard = bench._ProjectionGuard(adapter, expected)
        with self.assertRaises(PolicyError):
            guard.select(replace(expected, prompt="unexpected"))
        self.assertTrue(guard.projection_mismatch)
        self.assertEqual(guard.calls, 0)
        adapter.select.assert_not_called()

    def test_failure_preserves_missingness_and_no_fallback_or_raw_response(self):
        with patch.object(FakeModel, "select", side_effect=RuntimeError("PRIVATE_ERROR_SENTINEL")):
            summary = self.fake()
        self.assertEqual(summary["failed_rows"], 22)
        self.assertEqual(summary["arms"]["adaptive"]["preferred_selection"]["missing"], 11)
        self.assertIsNone(summary["arms"]["adaptive"]["preferred_selection"]["value"])
        self.assertEqual(summary["arms"]["adaptive"]["policy_gates"], 1)
        self.assertEqual(summary["arms"]["adaptive"]["failure_rate"]["numerator"], 11)
        failed = [r for r in self.rows() if r["status"] == "failed"]
        self.assertTrue(all(r["selection_code"] is None and r["failure_reason"] == "adapter_failure"
                            and r["appropriate"] is None and r["selector_calls"] == 1 for r in failed))
        self.assertNotIn("PRIVATE_ERROR_SENTINEL", (self.root/"demo"/"trials.jsonl").read_text())
        with EventStore(self.root/"demo"/"events.sqlite") as store:
            for r in failed:
                events = store.replay(r["session_id"])
                self.assertFalse(any(e["event_type"] == "assistance" for e in events))
                self.assertEqual(events[-1]["payload"]["status"], "incomplete")
        self.assertIsNone(summary["paired_preferred_difference"]["value"])

    def test_unavailable_or_malformed_choice_is_not_observed(self):
        with patch.object(FakeModel, "select", return_value={"type": "direct", "code": "generic-hint"}):
            summary = self.fake()
        self.assertEqual(summary["failed_rows"], 22)
        self.assertTrue(all(r["failure_reason"] == "policy_rejected" for r in self.rows()
                            if r["requested"]))

    def test_output_collision_and_model_optin_before_creation(self):
        self.fake()
        manifest = (self.root/"demo"/"manifest.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.fake()
        self.assertEqual((self.root/"demo"/"manifest.json").read_bytes(), manifest)
        for params in ({"mode": "ollama", "model_id": MODEL},
                       {"mode": "ollama", "model_id": MODEL, "license_confirmed": True},
                       {"mode": "ollama", "model_id": MODEL, "license_confirmed": True,
                        "cloud_disabled_confirmed": True, "host": "example.com"},
                       {"mode": "ollama", "model_id": "example:cloud", "license_confirmed": True,
                        "cloud_disabled_confirmed": True}, {"model_id": MODEL}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.fake("invalid", **params)
            self.assertFalse((self.root/"invalid").exists())

    def mock_transport(self, *, mismatch=False, changed_digest=False):
        requests = []
        def factory(host, port, timeout):
            self.assertEqual((host, port), ("127.0.0.1", 11434))
            self.assertGreater(timeout, 0)
            conn = Mock()
            def request(method, path, body=None, headers=None):
                sent = json.loads(body) if body else None
                requests.append((method, path, sent))
                if path == "/api/version":
                    value = {"version": "0.12.0"}
                elif path == "/api/tags":
                    digest = ("cd"*32 if changed_digest and
                              sum(p == "/api/tags" for _, p, _ in requests) > 1 else DIGEST)
                    value = {"models": [{"name": MODEL, "model": MODEL, "size": 123,
                                        "digest": digest, "details": {"format": "gguf"}}]}
                elif path == "/api/chat":
                    self.assertEqual(sent["model"], MODEL)
                    self.assertEqual(sent["options"], {"temperature": 0, "num_predict": 128, "num_ctx": 8192})
                    self.assertFalse(sent["stream"])
                    self.assertFalse(sent["think"])
                    self.assertNotIn("tools", sent)
                    data = json.loads(sent["messages"][1]["content"])
                    self.assertNotIn("preferred_codes", data)
                    self.assertNotIn("rationale", data)
                    value = {"model": "wrong:1" if mismatch else MODEL, "done": True,
                             "done_reason": "stop", "message": {"role": "assistant",
                             "content": '{"type":"conceptual_hint","code":"generic-hint"}'}}
                else:
                    self.fail("unexpected endpoint")
                conn.getresponse.return_value = Response(value)
            conn.request.side_effect = request
            return conn
        return requests, factory

    def test_mocked_ollama_path_exact_digest_and_no_hidden_labels(self):
        requests, factory = self.mock_transport()
        with patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
            summary = bench.run_benchmark(self.root/"demo", mode="ollama", model_id=MODEL,
                                          cloud_disabled_confirmed=True, license_confirmed=True)
        self.assertEqual(summary["failed_rows"], 0)
        self.assertEqual(summary["model_provenance"]["observed_digests"], [DIGEST])
        self.assertEqual(summary["model_provenance"]["server_version_before"], "0.12.0")
        self.assertTrue(summary["model_provenance"]["paired_comparison_permitted"])
        self.assertEqual(sum(path == "/api/chat" for _, path, _ in requests), 22)
        self.assertEqual(sum(path == "/api/tags" for _, path, _ in requests), 22)
        self.assertEqual(sum(path == "/api/version" for _, path, _ in requests), 2)
        for row in self.rows():
            if row["requested"]:
                self.assertEqual(row["matching_response_model"], MODEL)
                self.assertEqual(row["observed_model_id"], MODEL)
                self.assertTrue(row["observed_model_backed"])
                self.assertEqual(row["chat_exchange_attempts"], 1)
            else:
                self.assertEqual(row["chat_exchange_attempts"], 0)
                self.assertIsNone(row["observed_model_id"])

    def test_mocked_model_mismatch_and_digest_drift_suppress_comparison(self):
        for name, mismatch, drift in (("mismatch", True, False), ("drift", False, True)):
            requests, factory = self.mock_transport(mismatch=mismatch, changed_digest=drift)
            with self.subTest(name=name), patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
                summary = bench.run_benchmark(self.root/name, mode="ollama", model_id=MODEL,
                                              cloud_disabled_confirmed=True, license_confirmed=True)
                self.assertFalse(summary["model_provenance"]["paired_comparison_permitted"])
                self.assertIsNone(summary["paired_preferred_difference"]["value"])
                self.assertEqual(summary["failed_rows"], 22 if mismatch else 0)
                if drift:
                    self.assertEqual(summary["model_provenance"]["inventory_digest_status"], "changed")

    def test_mocked_unreachable_preflight_is_not_a_chat_attempt(self):
        def factory(*args, **kwargs):
            conn = Mock()
            conn.request.side_effect = ConnectionRefusedError("not running")
            return conn
        with patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
            summary = bench.run_benchmark(self.root/"demo", mode="ollama", model_id=MODEL,
                                          cloud_disabled_confirmed=True, license_confirmed=True)
        self.assertEqual(summary["failed_rows"], 22)
        self.assertEqual(summary["model_provenance"]["inventory_digest_status"], "unverified")
        self.assertEqual(sum(r["chat_exchange_attempts"] for r in self.rows()), 0)
        self.assertEqual(sum(r["selector_calls"] for r in self.rows()), 22)
        self.assertIsNone(summary["paired_preferred_difference"]["value"])

    def test_interruption_preserves_partial_plan_and_manifest(self):
        original = bench._trial
        calls = 0
        def interrupt(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise KeyboardInterrupt
            return original(*args, **kwargs)
        with patch.object(bench, "_trial", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            self.fake()
        p = self.root/"demo"
        manifest = json.loads((p/"manifest.json").read_text())
        self.assertEqual(manifest["status"], "incomplete")
        self.assertEqual(manifest["planned_rows"], 24)
        self.assertEqual(manifest["recorded_rows"], 1)
        self.assertEqual(len(self.rows()), 1)
        self.assertFalse((p/"summary.json").exists())


if __name__ == "__main__":
    unittest.main()
