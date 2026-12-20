"""COND-01 offline tests. No real sockets or model inference."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from praxis import conditional_benchmark as bench
from praxis.conditional_cases import CARDS, CASES, CATALOG_VERSION
from symbios.model import ModelAdapterError
from symbios.store import EventStore

MODEL = "synthetic-local:1"
DIGEST = "ab" * 32


class Response(io.BytesIO):
    status = 200
    def __init__(self, value):
        super().__init__(json.dumps(value).encode())
    def getheader(self, name, default=None):
        return "application/json" if name == "Content-Type" else default


class ConditionalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(target, side_effect=AssertionError("real network forbidden"))
            guard.start()
            self.addCleanup(guard.stop)

    def rows(self, name):
        return [json.loads(s) for s in (self.root/name/"trials.jsonl").read_text().splitlines()]

    def test_frozen_opposite_obstacle_pairs(self):
        plan = bench.make_plan(42, 2)
        self.assertEqual(plan, bench.make_plan(42, 2))
        self.assertEqual(plan["definition_sha256"], bench.make_plan(99)["definition_sha256"])
        self.assertEqual(len(plan["schedule"]), 96)
        pairs = {}
        for c in CASES:
            self.assertEqual(c.task("probe").task_set_version, CATALOG_VERSION)
            self.assertNotEqual(c.task("probe").task_id, c.task("training").task_id)
            if c.group != "control":
                pairs.setdefault(c.group, []).append(c)
        self.assertEqual(len(pairs), 4)
        for a, b in pairs.values():
            self.assertEqual(a.context, b.context)
            self.assertEqual(a.rules, b.rules)
            self.assertFalse(set(a.preferred).intersection(b.preferred))
            self.assertEqual(a.task("probe").schema, b.task("probe").schema)
            self.assertNotEqual(a.observation, b.observation)
            self.assertEqual(a.task("probe").prompt.split(" Synthetic coaching observation:")[0],
                             b.task("probe").prompt.split(" Synthetic coaching observation:")[0])
        for rep in (1, 2):
            for control in (True, False):
                cases = [c.id for c in CASES if (c.group == "control") == control]
                blocks = [[i["variant"] for i in plan["schedule"] if i["case_id"] == c
                           and i["repetition"] == rep] for c in cases]
                for col in range(4):
                    self.assertTrue(all(sum(block[col] == v for block in blocks) == len(cases)//4
                                        for v in bench.VARIANTS))
        for seed, reps in ((True, 1), (-1, 1), (1, 0), (1, 11)):
            with self.assertRaises(ValueError):
                bench.make_plan(seed, reps)

    def test_fake_evidence_and_both_obstacles_metric(self):
        summary = bench.run_benchmark(self.root/"fake")
        rows = self.rows("fake")
        self.assertEqual((summary["row_count"], summary["failed_rows"]), (48, 0))
        self.assertEqual(len({r["session_id"] for r in rows}), 48)
        self.assertEqual(sum(r["selector_calls"] for r in rows), 44)
        self.assertEqual(sum(r["chat_exchange_attempts"] for r in rows), 0)
        for v in bench.VARIANTS:
            self.assertEqual(summary["variants"][v]["probe_preferred"]["numerator"], 4)
            self.assertEqual(summary["variants"][v]["both_obstacles_preferred"]["numerator"], 0)
            self.assertEqual(summary["variants"][v]["policy_gates"], 1)
        with EventStore(self.root/"fake"/"events.sqlite") as store:
            for row in rows:
                events = store.replay(row["session_id"])
                self.assertTrue(all(e["condition"] == "ai_only" for e in events))
                self.assertFalse(any(e["event_type"] == "outcome" for e in events))
                self.assertEqual(events[0]["payload"]["configuration"]["variant"], row["variant"])
                self.assertEqual(events[0]["payload"]["configuration"]["task_set_version"], CATALOG_VERSION)
                if not row["requested"]:
                    self.assertIsNone(row["presented_request"])
                    continue
                seen = row["presented_request"]["confirmed_rules"]
                actual = [r["id"] for r in seen]
                expected = [r["id"] for r in row["request"]["confirmed_rules"]]
                if row["variant"].endswith("reversed"):
                    expected.reverse()
                self.assertEqual(actual, expected)
                self.assertEqual(set(row["card_evidence"]), set(expected))
                for item in seen:
                    evidence = row["card_evidence"][item["id"]]
                    by_id = {e["event_id"]: e for e in events}
                    proposal, conf = by_id[evidence["proposal_event_id"]], by_id[evidence["confirmation_event_id"]]
                    self.assertEqual(conf["payload"]["applicability"], proposal["payload"]["applicability"])
                    if row["variant"].startswith("conditional"):
                        self.assertEqual(item["applicability"], conf["payload"]["applicability"])
                    else:
                        self.assertNotIn("applicability", item)
                if row["case_id"] in ("revoked-card", "proposed-card"):
                    self.assertEqual(seen, [])
        manifest = json.loads((self.root/"fake"/"manifest.json").read_text())
        self.assertEqual(manifest["status"], "completed")
        for name, meta in manifest["artifacts"].items():
            self.assertEqual(hashlib.sha256((self.root/"fake"/name).read_bytes()).hexdigest(), meta["sha256"])

    def test_cards_fail_closed_if_changed_unconfirmed_or_unauthorized(self):
        bench.run_benchmark(self.root/"fake")
        row = next(r for r in self.rows("fake") if r["case_id"] == "appointments-order")
        with EventStore(self.root/"fake"/"events.sqlite") as store:
            history = tuple(store.replay(row["session_id"]))
            revoked_row = next(r for r in self.rows("fake") if r["case_id"] == "revoked-card")
            revoked = tuple(store.replay(revoked_row["session_id"]))
        ids = tuple(r["id"] for r in row["request"]["confirmed_rules"])
        training_id = row["case_id"] + "-training"
        cards, _ = bench.verified_cards(ids, history, row["session_id"], training_id)
        self.assertEqual(set(cards), set(ids))
        with self.assertRaises(ModelAdapterError):
            bench.present(row["request"], {**cards, "matching-keys": CARDS["matching-keys"].payload()}, "conditional")
        with self.assertRaises(ModelAdapterError):
            bench.verified_cards(("matching-keys",), revoked, revoked_row["session_id"], "revoked-card-training")
        for event_type in ("correction", "context_confirmed"):
            changed = copy.deepcopy(history)
            event = next(e for e in changed if e["event_type"] == event_type and e["payload"]["fact"] == ids[0])
            event["payload"]["applicability"]["when"] = "unconfirmed modification"
            with self.assertRaises(ModelAdapterError):
                bench.verified_cards(ids, changed, row["session_id"], training_id)
        with self.assertRaises(ModelAdapterError):
            bench.verified_cards(ids, history, row["session_id"], row["case_id"]+"-probe")

    def run_mocked(self, name, *, malformed=False, drift=False):
        sent, tags = [], []
        def factory(host, port, timeout):
            self.assertEqual((host, port), ("127.0.0.1", 11434))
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
                    value = {"model": MODEL, "done": True, "done_reason": "stop", "message": {
                        "role": "assistant", "content": "bad" if malformed else '{"type":"conceptual_hint","code":"generic-hint"}'}}
                else:
                    self.fail("unexpected endpoint")
                conn.getresponse.return_value = Response(value)
            conn.request.side_effect = request
            return conn
        with patch("symbios.model.http.client.HTTPConnection", side_effect=factory):
            summary = bench.run_benchmark(self.root/name, mode="ollama", model_id=MODEL,
                         cloud_disabled_confirmed=True, license_confirmed=True, catalog_reviewed=True)
        return summary, sent

    def test_mocked_wire_changes_only_card_visibility_and_display_order(self):
        summary, sent = self.run_mocked("real")
        self.assertEqual(summary["failed_rows"], 0)
        self.assertEqual(len(sent), 44)
        self.assertTrue(summary["model_provenance"]["paired_comparison_permitted"])
        by_case = {}
        for row, body in zip([r for r in self.rows("real") if r["requested"]], sent):
            self.assertEqual(hashlib.sha256(body).hexdigest(), row["wire_request_sha256"])
            obj = json.loads(body)
            visible = json.loads(obj["messages"][1]["content"])
            self.assertEqual(visible, row["presented_request"])
            self.assertFalse(any(s in body.decode() for s in ('"preferred"', '"rationale"', 'confirmation_event_id', 'proposal_event_id')))
            self.assertFalse(obj["stream"])
            self.assertFalse(obj["think"])
            self.assertEqual(obj["options"], {"temperature": 0,"num_predict": 128,"num_ctx": 8192})
            by_case.setdefault(row["case_id"], {})[row["variant"]] = obj
        for variants in by_case.values():
            base = variants["plain"]
            for v, actual in variants.items():
                expected = copy.deepcopy(base)
                data = json.loads(expected["messages"][1]["content"])
                show, reverse = bench.factors(v)
                if show:
                    for r in data["confirmed_rules"]:
                        r["applicability"] = CARDS[r["id"]].payload()
                if reverse:
                    data["confirmed_rules"].reverse()
                actual_data = json.loads(actual["messages"][1]["content"])
                self.assertEqual(actual_data, data)
                expected["messages"][1]["content"] = actual["messages"][1]["content"]
                self.assertEqual(expected, actual)

    def test_invalid_outputs_and_drift_preserve_missingness(self):
        bad, sent = self.run_mocked("bad", malformed=True)
        self.assertEqual((bad["failed_rows"], len(sent)), (44, 44))
        for v in bench.VARIANTS:
            self.assertEqual(bad["variants"][v]["probe_preferred"]["missing"], 8)
            self.assertIsNone(bad["variants"][v]["both_obstacles_preferred"]["value"])
        self.assertTrue(all(c["difference"] is None and c["missing"] == 8 for c in bad["paired_probe_contrasts"].values()))
        drift, _ = self.run_mocked("drift", drift=True)
        self.assertFalse(drift["model_provenance"]["paired_comparison_permitted"])
        self.assertTrue(all(c["difference"] is None for c in drift["paired_probe_contrasts"].values()))

    def test_live_review_and_license_flags_required_no_overwrite(self):
        for kwargs in ({"mode": "ollama", "model_id": MODEL, "license_confirmed": True, "cloud_disabled_confirmed": True},
                       {"mode": "ollama", "model_id": MODEL, "catalog_reviewed": True, "cloud_disabled_confirmed": True},
                       {"mode": "ollama", "model_id": MODEL, "catalog_reviewed": True, "license_confirmed": True},
                       {"catalog_reviewed": True}):
            with self.assertRaises(ValueError):
                bench.run_benchmark(self.root/"invalid", **kwargs)
            self.assertFalse((self.root/"invalid").exists())
        bench.run_benchmark(self.root/"fake")
        with self.assertRaises(FileExistsError):
            bench.run_benchmark(self.root/"fake")

if __name__ == "__main__":
    unittest.main()
