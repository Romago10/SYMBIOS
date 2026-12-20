"""REL-01: offline diagnostic tests; sockets forbidden, HTTP mocked."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from praxis import relevance_benchmark as rel
from symbios.model import ModelAdapterError
from symbios.store import EventStore

MODEL = "test-local:1"
DIGEST = "ab" * 32


class Response(io.BytesIO):
    status = 200

    def __init__(self, value):
        super().__init__(json.dumps(value).encode())

    def getheader(self, name, default=None):
        return "application/json" if name == "Content-Type" else default


class RelevanceTests(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            mock = patch(target, side_effect=AssertionError("network forbidden"))
            mock.start()
            self.addCleanup(mock.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def rows(self, name):
        return [json.loads(s) for s in (self.root/name/"trials.jsonl").read_text().splitlines()]

    def test_frozen_balanced_schedule(self):
        plan = rel.make_plan(42, 2)
        self.assertEqual(plan, rel.make_plan(42, 2))
        self.assertEqual(plan["definition_sha256"], rel.make_plan(43)["definition_sha256"])
        self.assertEqual(len(plan["schedule"]), 64)
        for rep in (1, 2):
            for stratum in (rel.COMPETING_IDS, rel.CONTROL_IDS):
                blocks = [[i["variant"] for i in plan["schedule"] if i["case_id"] == case
                           and i["repetition"] == rep] for case in stratum]
                for position in range(4):
                    self.assertEqual({block[position] for block in blocks}, set(rel.VARIANTS))
        for seed, repetitions in ((-1, 1), (True, 1), (42, 0), (42, 11)):
            with self.assertRaises(ValueError):
                rel.make_plan(seed, repetitions)

    def test_fake_bundle_labels_gates_and_provenance(self):
        summary = rel.run_diagnostic(self.root/"fake")
        rows = self.rows("fake")
        self.assertEqual((summary["row_count"], summary["failed_rows"]), (32, 0))
        self.assertEqual(len({r["session_id"] for r in rows}), 32)
        self.assertEqual(sum(r["selector_calls"] for r in rows), 28)
        self.assertEqual(sum(r["chat_exchange_attempts"] for r in rows), 0)
        for variant, expected in (("original", 0), ("reversed", 4),
                                  ("priority", 0), ("priority-reversed", 4)):
            variant_rows = [r for r in rows if r["variant"] == variant]
            self.assertEqual(summary["variants"][variant]["competing_preferred"]["numerator"], expected)
            self.assertEqual(summary["variants"][variant]["policy_gates"], 1)
            for row in variant_rows:
                self.assertIsNone(row["wire_request_sha256"])
                if row["requested"]:
                    want = copy.deepcopy(row["request"])
                    if "reversed" in variant:
                        want["confirmed_rules"].reverse()
                    self.assertEqual(row["presented_request"], want)
                else:
                    self.assertIsNone(row["presented_request"])
        self.assertEqual(summary["paired_competing_contrasts"]["order_at_original_prompt"]["difference"], 1)
        self.assertEqual(summary["paired_competing_contrasts"]["priority_at_original_order"]["difference"], 0)
        manifest = json.loads((self.root/"fake"/"manifest.json").read_text())
        self.assertEqual(manifest["status"], "completed")
        for name, meta in manifest["artifacts"].items():
            self.assertEqual(hashlib.sha256((self.root/"fake"/name).read_bytes()).hexdigest(), meta["sha256"])
        with EventStore(self.root/"fake"/"events.sqlite") as store:
            for row in rows:
                events = store.replay(row["session_id"])
                self.assertTrue(all(e["condition"] == "ai_only" for e in events))
                self.assertFalse(any(e["event_type"] == "outcome" for e in events))
                self.assertEqual(events[0]["payload"]["configuration"]["run_id"], row["variant_run_id"])
                # Reordering display does not change the chronology of confirmations.
                confirmed = [e["payload"]["fact"] for e in events if e["event_type"] == "context_confirmed"]
                if row["case_id"] in rel.COMPETING_IDS:
                    self.assertEqual(confirmed[::-1], [r["id"] for r in row["request"]["confirmed_rules"]])

    def mock_factory(self, *, malformed=False, drift=False):
        sent = []
        tags = []
        def factory(host, port, timeout):
            self.assertEqual((host, port), ("127.0.0.1", 11434))
            self.assertGreater(timeout, 0)
            conn = Mock()
            def request(method, path, body=None, headers=None):
                if path == "/api/version":
                    value = {"version": "1.2.3"}
                elif path == "/api/tags":
                    tags.append(path)
                    value = {"models": [{"name": MODEL, "model": MODEL, "size": 123,
                                         "digest": "cd"*32 if drift and len(tags) > 1 else DIGEST,
                                         "details": {"format": "gguf"}}]}
                elif path == "/api/chat":
                    sent.append(body)
                    value = {"model": MODEL, "done": True, "done_reason": "stop",
                             "message": {"role": "assistant", "content": "bad" if malformed else
                             '{"type":"conceptual_hint","code":"generic-hint"}'}}
                else:
                    self.fail("unexpected endpoint")
                conn.getresponse.return_value = Response(value)
            conn.request.side_effect = request
            return conn
        return sent, factory

    def run_mocked(self, name, **kwargs):
        sent, factory = self.mock_factory(**kwargs)
        with patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
            summary = rel.run_diagnostic(self.root/name, mode="ollama", model_id=MODEL,
                                         cloud_disabled_confirmed=True, license_confirmed=True)
        return summary, sent

    def test_real_adapter_wire_factor_isolation(self):
        summary, sent = self.run_mocked("mock")
        self.assertEqual(summary["failed_rows"], 0)
        self.assertTrue(summary["model_provenance"]["paired_comparison_permitted"])
        self.assertEqual(len(sent), 28)
        rows = [r for r in self.rows("mock") if r["requested"]]
        by_case = {}
        for row, body in zip(rows, sent):
            self.assertEqual(hashlib.sha256(body).hexdigest(), row["wire_request_sha256"])
            obj = json.loads(body)
            self.assertEqual(obj["model"], MODEL)
            self.assertEqual(obj["options"], {"temperature": 0, "num_predict": 128, "num_ctx": 8192})
            self.assertFalse(obj["think"])
            self.assertFalse(obj["stream"])
            self.assertNotIn("tools", obj)
            self.assertEqual(json.loads(obj["messages"][1]["content"]), row["presented_request"])
            self.assertNotIn("preferred_codes", body.decode())
            self.assertNotIn("rationale", body.decode())
            self.assertEqual(row["matching_response_model"], MODEL)
            by_case.setdefault(row["case_id"], {})[row["variant"]] = obj
        for variants in by_case.values():
            original = variants["original"]
            for variant, obj in variants.items():
                expected = copy.deepcopy(original)
                reverse, priority = rel._variant(variant)
                if reverse:
                    data = json.loads(expected["messages"][1]["content"])
                    data["confirmed_rules"].reverse()
                    expected["messages"][1]["content"] = json.dumps(data, ensure_ascii=False,
                                                                    separators=(",", ":"))
                if priority:
                    expected["messages"][0]["content"] += rel.PRIORITY
                self.assertEqual(obj, expected)
                self.assertEqual(obj["format"], original["format"])

    def test_reject_projection_mismatch_and_invalid_variant(self):
        with self.assertRaises(ModelAdapterError):
            rel.transform(b'{"messages":[]}', {}, "original")
        with self.assertRaises(ValueError):
            rel.transform(b'{}', {}, "unknown")

    def test_missing_model_decisions_never_become_wrong_or_correct(self):
        summary, sent = self.run_mocked("bad", malformed=True)
        self.assertEqual(len(sent), 28)
        self.assertEqual(summary["failed_rows"], 28)
        for variant in rel.VARIANTS:
            metric = summary["variants"][variant]["competing_preferred"]
            self.assertEqual(metric["missing"], 4)
            self.assertIsNone(metric["value"])
        for contrast in summary["paired_competing_contrasts"].values():
            self.assertEqual(contrast["missing"], 4)
            self.assertIsNone(contrast["difference"])

    def test_digest_drift_withholds_pair_comparison(self):
        summary, _ = self.run_mocked("drift", drift=True)
        self.assertEqual(summary["failed_rows"], 0)
        self.assertFalse(summary["model_provenance"]["paired_comparison_permitted"])
        self.assertTrue(all(c["difference"] is None and c["improved"] is None
                            for c in summary["paired_competing_contrasts"].values()))

    def test_model_opt_in_and_no_overwrite(self):
        for params in ({"mode": "ollama", "model_id": MODEL},
                       {"mode": "ollama", "model_id": MODEL, "license_confirmed": True},
                       {"mode": "ollama", "model_id": "foo:cloud", "license_confirmed": True,
                        "cloud_disabled_confirmed": True}, {"model_id": MODEL}):
            with self.assertRaises(ValueError):
                rel.run_diagnostic(self.root/"bad", **params)
            self.assertFalse((self.root/"bad").exists())
        rel.run_diagnostic(self.root/"fake")
        original = (self.root/"fake"/"manifest.json").read_bytes()
        with self.assertRaises(FileExistsError):
            rel.run_diagnostic(self.root/"fake")
        self.assertEqual((self.root/"fake"/"manifest.json").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
