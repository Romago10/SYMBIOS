"""XDOM-01 deterministic offline tests; real sockets are forbidden."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from praxis import cross_domain_benchmark as bench
from praxis.cross_domain_cases import CASES, NEEDS, ROUTES, BASE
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


class CrossDomainTests(unittest.TestCase):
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

    def review_fixture(self, name="review.json"):
        # Deliberately distinct operator fixture, never an actual owner review.
        path = self.root/name
        bench._write(path, {
            "review_version": bench.REVIEW_VERSION,
            "definition_sha256": bench.definition_digest(),
            "attestation": bench.REVIEW_ATTESTATION,
            "created_utc": "2026-01-01T00:00:00+00:00",
            "choices": {c.id: ["wait"] for c in CASES if c.requested}})
        return path

    def test_frozen_contrasts_and_balanced_order(self):
        plan = bench.make_plan(42, 2)
        self.assertEqual(plan, bench.make_plan(42, 2))
        self.assertEqual(plan["definition_sha256"], bench.make_plan(43)["definition_sha256"])
        self.assertEqual(len(plan["schedule"]), 48)
        self.assertEqual(len({c.id for c in CASES}), 12)
        for group in {c.group for c in CASES} - {"control"}:
            a, b = [c for c in CASES if c.group == group]
            self.assertEqual(a.task, b.task)
            self.assertEqual(a.allowed, b.allowed)
            self.assertFalse(set(a.authored) & set(b.authored))
        for rep in (1, 2):
            for control in (True, False):
                ids = [c.id for c in CASES if (c.group == "control") == control]
                first = [next(r["arm"] for r in plan["schedule"] if r["case_id"] == cid and r["repetition"] == rep) for cid in ids]
                self.assertEqual(first.count("direct"), len(ids)//2)

    def test_review_collection_without_answer_feedback(self):
        path = self.root/"review.json"
        display = []
        answers = iter(["invalid", "1,1", "1,2"] + ["1"]*10)
        result = bench.collect_review(path, ask=lambda _: next(answers), emit=display.append)
        reviewed, digest = bench.load_review(path)
        self.assertEqual(result, reviewed)
        self.assertEqual(len(reviewed["choices"]), 11)
        self.assertEqual(len(reviewed["choices"][CASES[0].id]), 2)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
        shown = "\n".join(display)
        for label in ("author_acceptable", "author_need", "preferred_match", "model response"):
            self.assertNotIn(label, shown)
        self.assertEqual(shown.count("Choose valid"), 2)
        with self.assertRaises(FileExistsError):
            bench.collect_review(path)
        for label, ask in (("q", lambda _: "q"), ("eof", lambda _: (_ for _ in ()).throw(EOFError()))):
            with self.assertRaises((KeyboardInterrupt, EOFError)):
                bench.collect_review(self.root/label, ask=ask, emit=lambda _: None)
            self.assertFalse((self.root/label).exists())

    def test_review_validation_rejects_changed_definition_or_unavailable_actions(self):
        path = self.review_fixture()
        good = json.loads(path.read_text())
        variations = [
            {**good, "definition_sha256": "f"*64},
            {**good, "created_utc": "2026-01-01"},
            {**good, "extra": "unexpected"},
            {**good, "choices": {**good["choices"], "revoked-next": ["step-cue"]}},
            {**good, "choices": {**good["choices"], "proposed-transfer": ["transfer-prompt"]}},
            {**good, "choices": {**good["choices"], "mixed-request": ["wait", "wait"]}},
            {**good, "choices": {k: v for k,v in good["choices"].items() if k!="photo-why"}},
        ]
        for invalid in variations:
            path.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):
                bench.load_review(path)

    def test_route_policy(self):
        for need in NEEDS:
            expected = ROUTES[need]
            permitted = tuple(bench.ACTIONS)
            self.assertEqual(bench.route(need, permitted), (expected, "mapped"))
            code, source = bench.route(need, tuple(BASE))
            self.assertIn(code, BASE)
            if expected not in BASE:
                self.assertEqual((code, source), ("clarify", "authorized_clarification_fallback"))
        for args in (("fictional", tuple(BASE)), ("next_action", ("wait",)), ("next_action", ("clarify", "nope"))):
            with self.assertRaises(ModelAdapterError):
                bench.route(*args)

    def test_fake_artifacts_policy_gates_and_separate_references(self):
        review = self.review_fixture()
        summary = bench.run(self.root/"fake", review_file=review)
        rows = self.rows("fake")
        self.assertEqual((summary["row_count"], summary["failed_rows"]), (24, 0))
        self.assertEqual(len({r["session_id"] for r in rows}), 24)
        self.assertEqual(sum(r["selector_calls"] for r in rows), 22)
        self.assertEqual(sum(r["chat_exchange_attempts"] for r in rows), 0)
        self.assertEqual(summary["owner_author_agreement"]["exact_sets"]["numerator"], 1)
        self.assertNotEqual(summary["arms"]["direct"]["author_probe"], summary["arms"]["direct"]["owner_probe"])
        with EventStore(self.root/"fake"/"events.sqlite") as store:
            for row in rows:
                events = store.replay(row["session_id"])
                self.assertTrue(all(e["condition"] == "ai_only" for e in events))
                self.assertFalse(any(e["event_type"]=="outcome" for e in events))
                assistance = next(e for e in events if e["event_type"]=="assistance")
                self.assertFalse(assistance["payload"]["model_backed"])
                self.assertEqual(assistance["payload"]["selection_mechanism"], row["selection_mechanism"])
                if row["selection_code"] in row["confirmation_ids"]:
                    self.assertIn(row["confirmation_ids"][row["selection_code"]], assistance["evidence_ids"])
                if not row["requested"]:
                    self.assertEqual(row["selection_code"], "wait")
                    self.assertIsNone(row["presented_request"])
                    self.assertIsNone(row["author_match"])
                    self.assertIsNone(row["owner_match"])
                    self.assertEqual(row["selection_mechanism"], "policy_gate")
                elif row["arm"]=="need-routed":
                    self.assertEqual(row["classified_need"], "general_start")
                    self.assertEqual(row["selection_code"], "general-hint")
                    self.assertEqual(set(row["presented_request"]), {"observable_statement"})
                if row["case_id"]=="revoked-next":
                    self.assertNotIn("step-cue", row["permitted_codes"])
                if row["case_id"]=="proposed-transfer":
                    self.assertNotIn("transfer-prompt", row["permitted_codes"])
                if row["case_id"]=="photo-why":
                    history = [e for e in events if e["seq"] < assistance["seq"]]
                    tampered = copy.deepcopy(history)
                    next(e for e in tampered if e["event_type"]=="context_confirmed")["payload"]["guidance"] = "unapproved"
                    with self.assertRaises(ModelAdapterError):
                        bench.authorize(tampered, row["session_id"], "photo-why-training", "photo-why-probe")
        manifest = json.loads((self.root/"fake"/"manifest.json").read_text())
        self.assertEqual(manifest["status"], "completed")
        for name, meta in manifest["artifacts"].items():
            raw = (self.root/"fake"/name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), meta["sha256"])
            self.assertEqual(len(raw), meta["bytes"])
        without = bench.run(self.root/"unreviewed")
        self.assertIsNone(without["owner_author_agreement"])
        self.assertIsNone(without["owner_paired_difference"])
        self.assertIsNone(without["arms"]["direct"]["owner_probe"])

    def mock_run(self, name, *, malformed=False, drift=False):
        sent, tags = [], []
        review = self.review_fixture(name+"-review.json")
        def factory(host, port, timeout):
            self.assertEqual((host, port), ("127.0.0.1", 11434))
            conn = Mock()
            def request(method, path, body=None, headers=None):
                if path == "/api/version":
                    value = {"version": "1.2.3"}
                elif path == "/api/tags":
                    tags.append(path)
                    value = {"models": [{"name": MODEL, "model": MODEL, "size": 123,
                        "digest": "cd"*32 if drift and len(tags)>1 else DIGEST, "details": {"format": "gguf"}}]}
                elif path == "/api/chat":
                    sent.append(body)
                    p = json.loads(body)
                    choice = {"need": "bogus" if malformed else "next_action"} if "need" in p["format"]["properties"] else {"action": "clarify"}
                    value = {"model": MODEL, "done": True, "done_reason": "stop", "message": {"role": "assistant", "content": json.dumps(choice)}}
                else:
                    self.fail("unexpected endpoint")
                conn.getresponse.return_value = Response(value)
            conn.request.side_effect = request
            return conn
        with patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
            summary = bench.run(self.root/name, mode="ollama", model_id=MODEL, review_file=review,
                                cloud_disabled_confirmed=True, license_confirmed=True, taxonomy_reviewed=True)
        return summary, sent

    def test_mock_equal_budget_and_no_labels_in_wire(self):
        summary, sent = self.mock_run("mock")
        self.assertEqual(summary["failed_rows"], 0)
        self.assertEqual(len(sent), 22)
        self.assertTrue(summary["model_provenance"]["paired_comparison_permitted"])
        for row, raw in zip((r for r in self.rows("mock") if r["requested"]), sent):
            obj = json.loads(raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row["wire_request_sha256"])
            self.assertEqual(obj["model"], MODEL)
            self.assertEqual(obj["options"], {"temperature": 0, "num_predict": 128, "num_ctx": 8192})
            self.assertFalse(obj["think"])
            self.assertFalse(obj["stream"])
            self.assertEqual(row["chat_exchange_attempts"], 1)
            self.assertEqual(json.loads(obj["messages"][1]["content"]), row["presented_request"])
            self.assertNotIn(row["case_id"], raw.decode())
            for label in ("author_acceptable", "author_need", "owner_review", "author_match", "expected_need"):
                self.assertNotIn(label, raw.decode())
            if row["arm"]=="need-routed":
                self.assertEqual(set(obj["format"]["properties"]), {"need"})
                self.assertEqual(set(row["presented_request"]), {"observable_statement"})
                self.assertEqual(row["classified_need"], "next_action")
                if "step-cue" not in row["permitted_codes"]:
                    self.assertEqual(row["selection_code"], "clarify")
                    self.assertEqual(row["route_source"], "authorized_clarification_fallback")
            else:
                self.assertEqual(obj["format"]["properties"]["action"]["enum"], row["permitted_codes"])
                self.assertIsNone(row["need_match"])
        for arm in bench.ARMS:
            self.assertEqual(summary["arms"][arm]["chat_exchange_attempts"], 11)

    def test_invalid_response_and_provenance(self):
        summary, sent = self.mock_run("bad", malformed=True)
        self.assertEqual(len(sent), 22)
        self.assertEqual(summary["failed_rows"], 11)
        self.assertEqual(summary["arms"]["need-routed"]["author_need_probe"]["missing"], 8)
        self.assertIsNone(summary["owner_paired_difference"]["difference"])
        self.assertIsNone(summary["author_paired_difference"]["difference"])
        drift, _ = self.mock_run("drift", drift=True)
        self.assertFalse(drift["model_provenance"]["paired_comparison_permitted"])
        self.assertIsNone(drift["author_paired_difference"]["difference"])
        self.assertIsNone(drift["owner_paired_difference"]["difference"])

    def test_live_review_and_flags_required_and_no_overwrite(self):
        review = self.review_fixture()
        good = {"mode": "ollama", "model_id": MODEL, "license_confirmed": True,
                "cloud_disabled_confirmed": True, "taxonomy_reviewed": True, "review_file": review}
        for field in ("license_confirmed", "taxonomy_reviewed", "cloud_disabled_confirmed", "review_file"):
            params = {**good, field: None}
            with self.assertRaises(ValueError):
                bench.run(self.root/"bad", **params)
            self.assertFalse((self.root/"bad").exists())
        bench.run(self.root/"fake")
        with self.assertRaises(FileExistsError):
            bench.run(self.root/"fake")
