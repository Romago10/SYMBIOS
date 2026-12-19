"""EVAL-01: reproducible synthetic engineering sessions, not human research.

The scripted learner is intentionally simple and may have prewritten SQL. Its
responses demonstrate event/metric plumbing and controlled coaching behavior,
not AI or human capability. No public entry point accepts participant input,
external models, consent flags, or arbitrary SQL. Only trusted fixture queries
are sent to the isolated TASK-01 scorer. The policy sees public metadata only.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4, uuid5

from symbios.policy import AdaptivePolicy, FixedPolicy, FakeModel
from symbios.store import EventStore
from .tasks import SCORER_VERSION, TASK_SET_VERSION, ScoreResult, get_task, list_tasks, score

RUNNER_VERSION = "synthetic-runner-v1"
PROTOCOL_VERSION = "engineering-paired-v1"
SCRIPT_VERSION = "scripted-learner-v1"
PREDICTION_TARGET = "first_attempt_correct"

# Independently authored scripted submissions. Not passed to the policy or
# read from the scorer's private frozen keys. Wrong queries are intentional.
_TRAINING = {
    "filter-order-training": (
        "sort-ties",
        "SELECT order_id,quantity FROM orders WHERE quantity>=10 ORDER BY quantity DESC,order_id DESC",
        "SELECT order_id,quantity FROM orders WHERE quantity>=10 ORDER BY quantity DESC,order_id",
    ),
    "filter-null-training": (
        "null-is-missing",
        "SELECT region FROM tickets WHERE resolved_at = NULL",
        "SELECT region FROM tickets WHERE resolved_at IS NULL",
    ),
    "join-inner-training": (
        "matching-keys",
        "SELECT c.name,o.order_id FROM customers c CROSS JOIN orders o",
        "SELECT c.name,o.order_id FROM customers c JOIN orders o ON c.customer_id=o.customer_id",
    ),
    "join-left-training": (
        "preserve-unmatched",
        "SELECT d.name,e.name AS employee_name FROM departments d JOIN employees e ON d.department_id=e.department_id",
        "SELECT d.name,e.name AS employee_name FROM departments d LEFT JOIN employees e ON d.department_id=e.department_id",
    ),
    "group-sum-training": (
        "aggregate-null",
        "SELECT product,COALESCE(SUM(units),0) AS total_units FROM sales GROUP BY product",
        "SELECT product,SUM(units) AS total_units FROM sales GROUP BY product",
    ),
    "group-count-training": (
        "count-observed",
        "SELECT class,COUNT(*) AS graded_count FROM grades GROUP BY class",
        "SELECT class,COUNT(grade) AS graded_count FROM grades GROUP BY class",
    ),
}
_PROBES = {
    "filter-order-probe": "SELECT shipment_id,weight FROM shipments WHERE weight>=12 ORDER BY weight DESC,shipment_id",
    "filter-null-probe": "SELECT category FROM packages WHERE delivered_at IS NULL",
    "join-inner-probe": "SELECT a.name,t.track_id FROM artists a JOIN tracks t ON a.artist_id=t.artist_id",
    "join-left-probe": "SELECT t.name,m.name AS member_name FROM teams t LEFT JOIN members m ON t.team_id=m.team_id",
    "group-sum-probe": "SELECT station,SUM(visits) AS total_visits FROM traffic GROUP BY station",
    "group-count-probe": "SELECT zone,COUNT(temperature) AS reading_count FROM readings GROUP BY zone",
}


@dataclass(frozen=True, slots=True)
class MatchedRun:
    run_id: str
    seed: int
    session_ids: tuple[str, str]  # execution order


def _uuid_text(value: str | None) -> UUID:
    if value is None:
        return uuid4()
    if type(value) is not str:
        raise ValueError("run_id must be a canonical UUID")
    parsed = UUID(value)
    if str(parsed) != value:
        raise ValueError("run_id must be a canonical UUID")
    return parsed


def _make_plan(seed: int, condition: str) -> list[dict]:
    rng = random.Random(seed)
    train = [t.task_id for t in list_tasks("training")]
    probes = [t.task_id for t in list_tasks("probe")]
    if set(train) != set(_TRAINING) or set(probes) != set(_PROBES):
        raise RuntimeError("script and frozen task catalog do not match")
    rng.shuffle(train)
    rng.shuffle(probes)
    independent = set(rng.sample(train, 2))
    generic_success = set(rng.sample([t for t in train if t not in independent], 2))
    probe_failure, probe_censor = rng.sample(probes, 2)
    plan = []
    for task_id in train + probes:
        spec = get_task(task_id)
        training = spec.split == "training"
        case = ("independent_retry" if task_id in independent else
                "generic_retry_succeeds" if task_id in generic_success else "rule_sensitive_retry") if training else (
                "probe_wrong" if task_id == probe_failure else
                "probe_resource_censor" if task_id == probe_censor else "probe_correct")
        plan.append({
            "task_id": task_id, "pair_id": spec.pair_id, "split": spec.split,
            "phase": "training" if training else "transfer",
            "condition": condition if training else "unaided",
            "designated_attempt_index": None if training else 1,
            "prediction_target": PREDICTION_TARGET,
            "prediction_attempt_index": 1, "script_case": case,
        })
    return plan


class _Session:
    def __init__(self, store: EventStore, session_id: UUID, run_id: UUID, seed: int,
                 condition: str, order: int):
        self.store, self.session_id, self.run_id = store, str(session_id), str(run_id)
        self.seed, self.condition, self.order = seed, condition, order
        self.plan = _make_plan(seed, condition)
        self.policy = FixedPolicy() if condition == "baseline" else AdaptivePolicy()
        self.seq = 0

    def append(self, kind: str, payload: dict, *, task_id: str | None = None,
               condition: str | None = None, actor: str = "system",
               evidence_ids: tuple[str, ...] = (), policy_version: str | None = None,
               model_id: str | None = None) -> str:
        seq = self.seq + 1
        eid = str(uuid5(UUID(self.session_id), str(seq)))
        saved = self.store.append({
            "event_id": eid, "session_id": self.session_id, "seq": seq,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "schema_version": 1, "actor": actor, "event_type": kind, "task_id": task_id,
            "condition": condition or self.condition, "policy_version": policy_version,
            "model_id": model_id, "payload": payload, "evidence_ids": list(evidence_ids),
        })
        self.seq = seq
        return saved

    def _submit(self, item: dict, candidate: str, index: int, *, complete: bool,
                prediction: str | None = None, row_cap: int | None = None) -> tuple[str, ScoreResult]:
        task_id, condition = item["task_id"], item["condition"]
        aid = self.append("attempt", {"candidate": candidate, "attempt_index": index,
                                     "elapsed_ms": None}, task_id=task_id,
                          condition=condition, actor="human")
        kwargs = {} if row_cap is None else {"row_cap": row_cap}
        assessed = score(task_id, candidate, **kwargs)
        payload = assessed.outcome_payload(item["phase"])
        # Explicit task completion and designated submission, not inferred from
        # existence of an outcome; scorer latency is distinct from attempt time.
        payload.update({"task_complete": complete, "attempt_index": index,
                        "designated_submission": index == item["designated_attempt_index"]})
        refs = (aid,)
        if prediction is not None:
            payload["prediction_target"] = item["prediction_target"]
            refs += (prediction,)
        outcome_id = self.append("outcome", payload, task_id=task_id, condition=condition,
                                 evidence_ids=refs)
        return outcome_id, assessed

    def _task(self, item: dict) -> None:
        task_id, condition, phase = item["task_id"], item["condition"], item["phase"]
        public = get_task(task_id).presented_payload()
        presentation = self.append("task_presented", public, task_id=task_id, condition=condition)
        pred = self.append("prediction", {"target": item["prediction_target"],
                                        "probability": 0.5, "source": SCRIPT_VERSION},
                           task_id=task_id, condition=condition, evidence_ids=(presentation,))
        case = item["script_case"]
        if phase == "training":
            rule, wrong, right = _TRAINING[task_id]
            first, assessed = self._submit(item, wrong, 1, complete=False, prediction=pred)
            if assessed.correct is not False:
                # A resource/infrastructure failure or unexpected fixture result
                # is not evidence of the planned error; keep it and stop explicitly.
                raise RuntimeError("scripted first attempt did not yield an observed error")
            if case == "independent_retry":
                self._submit(item, right, 2, complete=True)
                return
            # Simulated human role only, in a synthetic session. Correction
            # explicitly references the scored error, then a separate confirmation.
            correction = self.append("correction", {"scope": "task", "fact": rule,
                "source": SCRIPT_VERSION, "status": "proposed"}, task_id=task_id,
                condition=condition, actor="human", evidence_ids=(first,))
            self.append("context_confirmed", {"correction_event_id": correction,
                "scope": "task", "fact": rule, "confirming_actor": "human"}, task_id=task_id,
                condition=condition, actor="human", evidence_ids=(correction,))
            assistance = self.policy.assist(public, history=self.store.replay(self.session_id),
                session_id=self.session_id, condition=condition, phase=phase)
            if assistance is None:
                raise RuntimeError("expected training assistance")
            fields = assistance.event_fields()
            self.append("assistance", fields["payload"], task_id=task_id, condition=condition,
                actor="ai", evidence_ids=tuple(fields["evidence_ids"]),
                policy_version=fields["policy_version"], model_id=fields["model_id"])
            # Deliberately constructed response rule. No inference: the adaptive
            # condition can improve this toy script by selecting the expected hint.
            candidate = right if assistance.code == rule or case == "generic_retry_succeeds" else wrong
            self._submit(item, candidate, 2, complete=True)
        else:
            # Verify no policy intervention for the unaided probe. Probe scripts
            # are fixed across conditions; no synthetic carryover claim.
            if self.policy.assist(public, history=self.store.replay(self.session_id),
                    session_id=self.session_id, condition="unaided", phase=phase) is not None:
                raise RuntimeError("unaided probe assistance prohibited")
            candidate = "SELECT 1 AS wrong_column" if case == "probe_wrong" else _PROBES[task_id]
            self._submit(item, candidate, 1, complete=True, prediction=pred,
                         row_cap=1 if case == "probe_resource_censor" else None)

    def run(self) -> None:
        self.append("session_started", {"configuration": {
            "participant_id": "synthetic-scripted-role", "task_set_version": TASK_SET_VERSION,
            "seed": self.seed, "condition_assignment": self.condition, "data_mode": "synthetic",
            "consent_status": "not_applicable_synthetic", "run_id": self.run_id,
            "execution_order": self.order, "runner_version": RUNNER_VERSION,
            "protocol_version": PROTOCOL_VERSION, "script_version": SCRIPT_VERSION,
            "policy_version": self.policy.version, "model_id": FakeModel.model_id,
            "model_backed": False, "scorer_version": SCORER_VERSION,
            "task_plan": self.plan,
        }})
        try:
            for item in self.plan:
                self._task(item)
        except Exception:
            # Preserve failures/incomplete status; if storage itself failed,
            # absence of an end event also means incomplete. Never hide original error.
            try:
                self.append("session_ended", {"status": "incomplete", "reason": "runner_failure"})
            except Exception:
                pass
            raise
        self.append("session_ended", {"status": "completed"})


def run_matched(store: EventStore, *, seed: int = 0, run_id: str | None = None) -> MatchedRun:
    """Run two paired synthetic sessions in counterbalanced order.

    Same task IDs/order, script cases, and prediction targets; no shared context
    across arms. Odd/even seeds reverse arm order. A run UUID namespaces fresh
    session/event IDs; timestamps and measured scorer latency are not fixed.
    No human data collection or real model invocation is implemented.
    """
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be a nonnegative 32-bit integer")
    rid = _uuid_text(run_id)
    arms = ("baseline", "adaptive") if seed % 2 == 0 else ("adaptive", "baseline")
    sessions = tuple(uuid5(rid, arm) for arm in arms)
    if any(store.replay(str(sid)) for sid in sessions):
        raise ValueError("run ID already exists; choose a fresh run ID")
    for i, (arm, sid) in enumerate(zip(arms, sessions), 1):
        _Session(store, sid, rid, seed, arm, i).run()
    return MatchedRun(str(rid), seed, (str(sessions[0]), str(sessions[1])))
