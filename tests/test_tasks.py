"""Offline tests for the task contract, literal keys and candidate SQL bounds."""

import json
import tempfile
import unittest
from collections import Counter
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from praxis import tasks
from praxis.tasks import get_task, list_tasks, score


SOLUTIONS = {
    "filter-order-training": "SELECT order_id, quantity FROM orders WHERE quantity >= 10 ORDER BY quantity DESC, order_id",
    "filter-order-probe": "SELECT shipment_id, weight FROM shipments WHERE weight >= 12 ORDER BY weight DESC, shipment_id",
    "filter-null-training": "SELECT region FROM tickets WHERE resolved_at IS NULL",
    "filter-null-probe": "SELECT category FROM packages WHERE delivered_at IS NULL",
    "join-inner-training": "SELECT c.name, o.order_id FROM customers c JOIN orders o ON c.customer_id=o.customer_id",
    "join-inner-probe": "SELECT a.name, t.track_id FROM artists a JOIN tracks t ON a.artist_id=t.artist_id",
    "join-left-training": "SELECT d.name, e.name AS employee_name FROM departments d LEFT JOIN employees e ON d.department_id=e.department_id",
    "join-left-probe": "SELECT t.name, m.name AS member_name FROM teams t LEFT JOIN members m ON t.team_id=m.team_id",
    "group-sum-training": "SELECT product, SUM(units) AS total_units FROM sales GROUP BY product",
    "group-sum-probe": "SELECT station, SUM(visits) AS total_visits FROM traffic GROUP BY station",
    "group-count-training": "SELECT class, COUNT(grade) AS graded_count FROM grades GROUP BY class",
    "group-count-probe": "SELECT zone, COUNT(temperature) AS reading_count FROM readings GROUP BY zone",
}


class TaskTests(unittest.TestCase):
    def setUp(self):
        def deny(*args, **kwargs):
            raise AssertionError("Task tests must not use network")
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(target, side_effect=deny)
            guard.start()
            self.addCleanup(guard.stop)

    def assert_correct(self, task_id, query):
        actual = score(task_id, query)
        self.assertIs(actual.correct, True, actual)
        self.assertIsNone(actual.error_class)
        self.assertGreaterEqual(actual.elapsed_ms, 0)
        self.assertEqual(actual.scorer_version, tasks.SCORER_VERSION)

    def assert_result(self, task_id, query, correct, error, **kwargs):
        actual = score(task_id, query, **kwargs)
        self.assertIs(actual.correct, correct, actual)
        self.assertEqual(actual.error_class, error)
        self.assertGreaterEqual(actual.elapsed_ms, 0)
        return actual

    def test_catalog_pairs_and_concepts(self):
        all_tasks = list_tasks()
        self.assertEqual(len(all_tasks), 12)
        self.assertEqual(len({t.task_id for t in all_tasks}), 12)
        self.assertEqual({t.concept for t in all_tasks}, {"filtering", "joining", "aggregation"})
        train, probe = list_tasks("training"), list_tasks("probe")
        self.assertEqual(len(train), 6)
        self.assertEqual(len(probe), 6)
        self.assertFalse({t.task_id for t in train} & {t.task_id for t in probe})
        self.assertEqual(Counter(t.concept for t in train), Counter(t.concept for t in probe))
        paired = {t.pair_id: t for t in probe}
        for t in train:
            other = paired[t.pair_id]
            self.assertEqual((t.concept, t.difficulty, t.ordered),
                             (other.concept, other.difficulty, other.ordered))
            self.assertNotEqual(t.prompt, other.prompt)
            self.assertNotEqual(t.schema, other.schema)
            self.assertEqual(t.task_set_version, tasks.TASK_SET_VERSION)

    def test_public_payload_has_no_keys_or_fixture_data(self):
        expected = {"task_id", "pair_id", "split", "concept", "difficulty", "prompt",
                    "schema", "columns", "ordered", "task_set_version"}
        for spec in list_tasks():
            self.assertEqual(set(spec.presented_payload()), expected)
            self.assertEqual(set(spec.__dataclass_fields__), expected)
            self.assertEqual(json.loads(json.dumps(spec.presented_payload())), spec.presented_payload())
            payload = spec.presented_payload()
            payload["schema"].clear()
            self.assertTrue(get_task(spec.task_id).schema)
            with self.assertRaises(FrozenInstanceError):
                spec.prompt = "changed"

    def test_unknown_catalog_ids_and_splits(self):
        with self.assertRaises(KeyError):
            get_task("missing")
        with self.assertRaises(KeyError):
            score("missing", "SELECT 1")
        with self.assertRaises(ValueError):
            list_tasks("unknown")

    def test_all_frozen_keys_against_independent_reference_queries(self):
        self.assertEqual(set(SOLUTIONS), {t.task_id for t in list_tasks()})
        for task_id, query in SOLUTIONS.items():
            with self.subTest(task_id=task_id):
                self.assert_correct(task_id, query)

    def test_equivalent_queries_are_accepted(self):
        self.assert_correct("filter-order-training", """
            WITH eligible AS (SELECT * FROM orders WHERE quantity BETWEEN 10 AND 100)
            SELECT order_id, quantity FROM eligible ORDER BY quantity DESC, order_id ASC
        """)
        self.assert_correct("join-inner-training", """
            SELECT c.name, o.order_id FROM orders o, customers c
            WHERE c.customer_id = o.customer_id ORDER BY o.order_id DESC
        """)

    def test_order_required_with_tie_break(self):
        self.assert_result("filter-order-training",
                           "SELECT order_id, quantity FROM orders WHERE quantity>=10 ORDER BY quantity DESC, order_id DESC",
                           False, "result_mismatch")
        self.assert_result("filter-order-training",
                           "SELECT order_id, quantity FROM orders WHERE quantity>=10 ORDER BY order_id",
                           False, "result_mismatch")

    def test_unordered_multiset_preserves_duplicates(self):
        self.assert_correct("filter-null-training",
                            "SELECT region FROM tickets WHERE resolved_at IS NULL ORDER BY region DESC")
        self.assert_result("filter-null-training",
                           "SELECT DISTINCT region FROM tickets WHERE resolved_at IS NULL",
                           False, "result_mismatch")
        self.assert_result("join-left-training",
                           "SELECT DISTINCT d.name, e.name AS employee_name FROM departments d LEFT JOIN employees e ON d.department_id=e.department_id",
                           False, "result_mismatch")

    def test_null_is_not_zero_or_empty_string(self):
        self.assert_result("group-sum-training",
                           "SELECT product, COALESCE(SUM(units),0) AS total_units FROM sales GROUP BY product",
                           False, "result_mismatch")
        self.assert_result("filter-null-training",
                           "SELECT COALESCE(region,'') AS region FROM tickets WHERE resolved_at IS NULL",
                           False, "result_mismatch")
        self.assert_result("filter-null-training",
                           "SELECT region FROM tickets WHERE resolved_at IS NULL OR resolved_at=''",
                           False, "result_mismatch")

    def test_exact_types_and_column_shape(self):
        self.assert_result("filter-order-training",
                           "SELECT order_id, CAST(quantity AS REAL) AS quantity FROM orders WHERE quantity>=10 ORDER BY quantity DESC, order_id",
                           False, "result_mismatch")
        self.assert_result("filter-order-training",
                           "SELECT order_id, quantity AS wrong FROM orders WHERE quantity>=10 ORDER BY quantity DESC, order_id",
                           False, "column_mismatch")
        self.assert_result("filter-order-training",
                           "SELECT quantity, order_id FROM orders WHERE quantity>=10 ORDER BY quantity DESC, order_id",
                           False, "column_mismatch")
        self.assert_result("filter-order-training",
                           "SELECT order_id, quantity, 0 AS extra FROM orders WHERE quantity>=10 ORDER BY quantity DESC, order_id",
                           False, "column_mismatch")

    def test_group_count_includes_non_null_zero_and_duplicates(self):
        self.assert_result("group-count-training",
                           "SELECT class, COUNT(*) AS graded_count FROM grades GROUP BY class",
                           False, "result_mismatch")
        self.assert_result("group-count-training",
                           "SELECT class, COUNT(DISTINCT grade) AS graded_count FROM grades GROUP BY class",
                           False, "result_mismatch")

    def test_invalid_or_empty_sql(self):
        for query, error in (("", "empty_submission"), (" \n", "empty_submission"),
                             ("SELEC 1", "invalid_sql"), ("SELECT * FROM nonexistent", "invalid_sql"),
                             ("SELECT 1; SELECT 2", "invalid_sql"), ("SELECT ?", "invalid_sql"),
                             ("SELECT\x00 1", "invalid_sql"), ("SELECT '\ud800'", "invalid_sql")):
            with self.subTest(query=repr(query)):
                self.assert_result("filter-order-training", query, False, error)

    def test_mutating_or_external_commands_denied(self):
        queries = (
            "INSERT INTO orders VALUES (99,99)", "UPDATE orders SET quantity=0",
            "DELETE FROM orders", "DROP TABLE orders", "CREATE TABLE x (id INTEGER)",
            "ALTER TABLE orders ADD COLUMN extra TEXT", "CREATE TEMP TABLE x (id INTEGER)",
            "ATTACH DATABASE ':memory:' AS other", "PRAGMA table_info(orders)",
            "PRAGMA query_only=OFF", "BEGIN", "SELECT load_extension('bad')",
            "SELECT name FROM sqlite_master", "SELECT name FROM sqlite_temp_master",
            "SELECT randomblob(1000000000)",
            "WITH x AS (SELECT 1) DELETE FROM orders",
        )
        for query in queries:
            with self.subTest(query=query):
                self.assert_result("filter-order-training", query, False, "unauthorized_sql")
        # CLI extensions may not exist in Python's SQLite build. If registered,
        # the function allowlist denies them; otherwise the query is invalid.
        result = score("filter-order-training", "SELECT readfile('event.sqlite')")
        self.assertIs(result.correct, False)
        self.assertIn(result.error_class, ("unauthorized_sql", "invalid_sql"))
        # A failed candidate leaves no persistent state or altered fixture rows.
        self.assert_correct("filter-order-training", SOLUTIONS["filter-order-training"])

    def test_task_database_isolation(self):
        # The other member of this pair has a separate schema and file.
        self.assert_result("filter-order-training", "SELECT shipment_id FROM shipments",
                           False, "invalid_sql")
        self.assert_result("filter-order-probe", "SELECT order_id FROM orders",
                           False, "invalid_sql")
        self.assert_result("filter-order-training", "SELECT envelope FROM events",
                           False, "invalid_sql")

    def test_row_cap_censors_result(self):
        self.assert_result("filter-order-training", SOLUTIONS["filter-order-training"],
                           None, "row_limit", row_cap=2)
        self.assert_correct("filter-order-training", SOLUTIONS["filter-order-training"])

    def test_work_budget_interrupts_recursive_query(self):
        query = """WITH RECURSIVE seq(n) AS (
                    SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<10000000
                   ) SELECT SUM(n) AS quantity FROM seq"""
        self.assert_result("filter-order-training", query, None, "work_limit", max_steps=500)

    def test_deadline_censors_result(self):
        # Deterministic clock: setup and query start at zero, then expired.
        clock = iter([0.0, 0.0, 1.0] + [1.0] * 20)
        with patch("praxis.tasks.monotonic", side_effect=lambda: next(clock)):
            self.assert_result("filter-order-training", SOLUTIONS["filter-order-training"],
                               None, "timeout", timeout_s=0.1)

    def test_query_size_is_bounded_in_utf8(self):
        for query in ("SELECT " + "x" * tasks.MAX_QUERY_BYTES,
                      "SELECT '" + "é" * (tasks.MAX_QUERY_BYTES // 2) + "'"):
            self.assert_result("filter-order-training", query, None, "query_limit")

    def test_can_only_tighten_limits(self):
        for kwargs in ({"row_cap": 0}, {"row_cap": tasks.MAX_ROWS+1}, {"row_cap": True},
                       {"timeout_s": 0}, {"timeout_s": float("inf")}, {"timeout_s": 1},
                       {"max_steps": 0}, {"max_steps": tasks.MAX_VM_STEPS+1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                score("filter-order-training", "SELECT 1", **kwargs)
        with self.assertRaises(TypeError):
            score("filter-order-training", None)

    def test_outcome_payload_keeps_missing_correctness(self):
        actual = score("filter-order-training", SOLUTIONS["filter-order-training"], row_cap=2)
        payload = actual.outcome_payload("transfer")
        self.assertIsNone(payload["correct"])
        self.assertEqual(payload["error_class"], "row_limit")
        self.assertEqual(payload["evidence"], {"source": "machine-verified", "missing_reason": "row_limit"})
        self.assertEqual(set(payload), {"correct", "error_class", "elapsed_ms", "scorer_version",
                                       "phase", "evidence"})
        with self.assertRaises(ValueError):
            actual.outcome_payload("unknown")

    def test_score_result_contains_no_keys_or_rows(self):
        actual = score("filter-order-training", SOLUTIONS["filter-order-training"])
        self.assertEqual(set(actual.__dataclass_fields__),
                         {"correct", "error_class", "elapsed_ms", "scorer_version"})
        self.assertEqual(actual.outcome_payload("training")["evidence"], {"source": "machine-verified"})

    def test_infrastructure_failure_not_a_learner_error(self):
        with patch("praxis.tasks._build", side_effect=OSError("synthetic failure")):
            self.assert_result("filter-order-training", SOLUTIONS["filter-order-training"],
                               None, "scorer_error")

    def test_scored_attempt_payload_is_accepted_by_event_store(self):
        from symbios.store import EventStore
        spec = get_task("filter-order-training")
        candidate = SOLUTIONS[spec.task_id]
        def envelope(n, kind, payload, evidence):
            return {"event_id": str(UUID(int=n)), "session_id": str(UUID(int=100)),
                    "timestamp_utc": "2026-12-19T00:00:00Z", "schema_version": 1,
                    "actor": "system", "event_type": kind, "task_id": spec.task_id,
                    "condition": "baseline", "policy_version": None, "model_id": None,
                    "payload": payload, "evidence_ids": evidence}
        with tempfile.TemporaryDirectory() as directory:
            with EventStore(Path(directory)/"events.sqlite") as store:
                presented = store.append(envelope(1, "task_presented", spec.presented_payload(), []))
                attempt = store.append(envelope(2, "attempt",
                    {"candidate": candidate, "attempt_index": 1, "elapsed_ms": None}, [presented]))
                scored = score(spec.task_id, candidate)
                store.append(envelope(3, "outcome", scored.outcome_payload("training"), [attempt]))
                replay = store.replay()
                self.assertEqual([e["seq"] for e in replay], [1,2,3])
                self.assertEqual(replay[-1]["evidence_ids"], [attempt])
                self.assertIs(replay[-1]["payload"]["correct"], True)


if __name__ == "__main__":
    unittest.main()
