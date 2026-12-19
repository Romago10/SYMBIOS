"""Descriptive, phase-separated PRAXIS report over committed synthetic events.

The predeclared plan supplies task denominators even if execution never reaches
a task. Accuracy, prompt burden, calibration, recovery and latency have distinct
units. A censored observation is not a zero, and no synthetic run measures
human learning. This module reads snapshots only; it never modifies storage.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

REPORT_VERSION = "praxis-descriptive-v2"
_PHASES = ("pre", "training", "post", "transfer", "retention")
_KINDS = {"task_presented", "prediction", "attempt", "assistance", "outcome"}
_SOURCES = ("machine-verified", "self-reported", "annotated")
_TYPES = ("wait", "clarify", "conceptual_hint", "direct")
_CONFIG_KEYS = ("data_mode", "seed", "task_set_version", "condition_assignment",
                "runner_version", "protocol_version", "script_version", "policy_version",
                "model_id", "model_backed", "scorer_version", "run_id")


@dataclass
class _Measure:
    unit: str
    values: list[float] = field(default_factory=list)
    missing: Counter = field(default_factory=Counter)
    excluded: Counter = field(default_factory=Counter)

    def observe(self, value: float) -> None:
        self.values.append(value)

    def miss(self, reason: str, count: int = 1) -> None:
        self.missing[reason] += count

    def exclude(self, reason: str, count: int = 1) -> None:
        self.excluded[reason] += count

    def result(self) -> dict:
        n = len(self.values)
        missing = sum(self.missing.values())
        return {
            "unit": self.unit, "value": sum(self.values) / n if n else None,
            "denominator": n, "numerator": sum(self.values) if n else None,
            "eligible": n + missing, "observed": n, "missing": missing,
            "excluded": sum(self.excluded.values()),
            "missing_reasons": dict(sorted(self.missing.items())),
            "exclusion_reasons": dict(sorted(self.excluded.items())),
        }


# (status, observed correctness, reason) — values are never coerced to bool.
_Observation = tuple[str, bool | None, str | None]


def _record(metric: _Measure, observation: _Observation) -> None:
    status, correct, reason = observation
    if status == "observed":
        metric.observe(int(correct))
    elif status == "missing":
        metric.miss(reason or "unobserved")
    else:
        metric.exclude(reason or "ineligible")


def _finite_number(value: object) -> bool:
    return type(value) in (int, float) and (type(value) is int or math.isfinite(value))


def _time(metric: _Measure, value: object) -> None:
    if _finite_number(value) and value >= 0:
        metric.observe(value)
    else:
        metric.miss("elapsed_unavailable")


@dataclass
class _Task:
    plan: dict
    events: list[dict]
    presented: dict | None = None
    attempts: list[dict] = field(default_factory=list)
    outcomes: dict[str, dict] = field(default_factory=dict)
    predictions: list[dict] = field(default_factory=list)
    assistance: list[dict] = field(default_factory=list)
    final_attempt: dict | None = None
    invalid: str | None = None

    @property
    def complete(self) -> bool:
        return not self.invalid and self.final_attempt is not None

    def observed(self, attempt: dict) -> _Observation:
        if self.invalid:
            return "excluded", None, self.invalid
        outcome = self.outcomes.get(attempt["event_id"])
        if outcome is None:
            return "missing", None, "outcome_unavailable"
        p = outcome["payload"]
        source = p.get("evidence", {}).get("source")
        if source != "machine-verified":
            return "excluded", None, "non_machine_evidence:" + str(source)
        if type(p.get("correct")) is bool:
            return "observed", p["correct"], None
        return "missing", None, p.get("error_class") or "correctness_unobserved"

    def final_observed(self) -> _Observation:
        if self.invalid:
            return "excluded", None, self.invalid
        if not self.complete:
            return "missing", None, "task_incomplete"
        return self.observed(self.final_attempt)


def _nonempty_text(value: object) -> bool:
    return type(value) is str and bool(value.strip())


def _assistance_provenance_error(event: dict, config: dict) -> str | None:
    """Require explicit invocation provenance; these are declarations, not attestation.

    Legacy storage may omit model_backed/requested. That history remains
    replayable, but the report cannot safely infer whether a selector ran.
    Current policy distinguishes a requested selector-chosen wait (same
    provenance as any other requested action) from a no-request wait.
    """
    if event["policy_version"] != config["policy_version"]:
        return "assistance_version_mismatch"
    payload = event["payload"]
    requested, backed = payload.get("requested"), payload.get("model_backed")
    if type(requested) is not bool or type(backed) is not bool:
        return "assistance_provenance_missing_or_invalid"
    model_id = event["model_id"]
    if not requested:
        if payload["type"] != "wait" or model_id is not None or backed:
            return "assistance_no_request_provenance_mismatch"
        return None
    if (not _nonempty_text(model_id) or model_id != config["model_id"]
            or backed is not config["model_backed"]):
        return "assistance_model_provenance_mismatch"
    return None


def _review(plan: dict, events: list[dict], config: dict) -> _Task:
    t = _Task(plan, events)
    presentations = [e for e in events if e["event_type"] == "task_presented"]
    t.attempts = [e for e in events if e["event_type"] == "attempt"]
    t.predictions = [e for e in events if e["event_type"] == "prediction"]
    t.assistance = [e for e in events if e["event_type"] == "assistance"]
    outcomes = [e for e in events if e["event_type"] == "outcome"]
    if not events:
        return t
    if len(presentations) != 1:
        t.invalid = "missing_or_duplicate_presentation"
        return t
    t.presented = presentations[0]
    p = t.presented["payload"]
    if any(p.get(key) != plan[key] for key in ("task_id", "pair_id", "split")) or p.get("task_set_version") != config["task_set_version"]:
        t.invalid = "presentation_plan_mismatch"
        return t
    if any(e["condition"] != plan["condition"] or e["seq"] < t.presented["seq"] for e in events):
        t.invalid = "condition_or_task_order_mismatch"
        return t
    if [a["payload"].get("attempt_index") for a in t.attempts] != list(range(1, len(t.attempts)+1)):
        t.invalid = "invalid_attempt_indices"
        return t
    by_id = {a["event_id"]: a for a in t.attempts}
    completed = []
    for e in outcomes:
        pay = e["payload"]
        links = [ref for ref in e["evidence_ids"] if ref in by_id]
        if len(links) != 1 or links[0] in t.outcomes or by_id[links[0]]["seq"] >= e["seq"]:
            t.invalid = "unlinked_or_duplicate_outcome"
            return t
        a = by_id[links[0]]
        if (pay.get("phase") != plan["phase"] or pay.get("scorer_version") != config["scorer_version"]
                or pay.get("attempt_index") != a["payload"]["attempt_index"]
                or type(pay.get("task_complete")) is not bool
                or type(pay.get("designated_submission")) is not bool):
            t.invalid = "outcome_contract_mismatch"
            return t
        if pay["designated_submission"] != (a["payload"]["attempt_index"] == plan["designated_attempt_index"]):
            t.invalid = "designated_submission_mismatch"
            return t
        t.outcomes[links[0]] = e
        if pay["task_complete"]:
            completed.append((a, e))
    if len(completed) > 1:
        t.invalid = "multiple_completion_markers"
    elif completed:
        a, e = completed[0]
        if a != t.attempts[-1] or any(x["seq"] > e["seq"] for x in events):
            t.invalid = "events_after_task_completion"
        else:
            t.final_attempt = a
    # A probe with any recorded assistance is ineligible regardless of
    # whether the record also has a provenance error (no-inference wait too).
    if t.assistance and plan["phase"] != "training" and plan["condition"] == "unaided":
        t.invalid = t.invalid or "assistance_during_probe"
    for assistance in t.assistance:
        reason = _assistance_provenance_error(assistance, config)
        if reason:
            t.invalid = t.invalid or reason
    return t


def _retention_allowed(t: _Task, tasks: dict[str, _Task]) -> bool:
    """A later probe requires a prespecified due time and earlier matched task."""
    try:
        previous = tasks[t.plan["retention_from_task_id"]]
        due = datetime.fromisoformat(t.plan["retention_due_utc"])
        before = datetime.fromisoformat(previous.outcomes[previous.final_attempt["event_id"]]["timestamp_utc"])
        presented = datetime.fromisoformat(t.presented["timestamp_utc"])
        return (previous is not t and previous.complete and previous.plan["pair_id"] == t.plan["pair_id"]
                and previous.plan["phase"] in ("training", "post", "transfer")
                and previous.outcomes[previous.final_attempt["event_id"]]["seq"] < t.presented["seq"]
                and before < due <= presented)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _probe(t: _Task, tasks: dict[str, _Task]) -> _Observation:
    if t.invalid:
        return "excluded", None, t.invalid
    if t.plan["split"] != "probe" or t.plan["condition"] != "unaided":
        return "excluded", None, "not_unaided_heldout_probe"
    if t.assistance:
        return "excluded", None, "assistance_during_probe"
    if t.plan["phase"] == "transfer":
        training = [x for x in tasks.values() if x.plan["phase"] == "training"
                    and x.plan["pair_id"] == t.plan["pair_id"] and x.plan["split"] == "training"]
        if len(training) != 1:
            return "excluded", None, "unmatched_training_pair"
        if not training[0].complete:
            return "missing", None, "matched_training_incomplete"
        if t.presented is not None and training[0].outcomes[training[0].final_attempt["event_id"]]["seq"] >= t.presented["seq"]:
            return "excluded", None, "probe_not_heldout_after_training"
    if t.plan["phase"] == "retention" and not _retention_allowed(t, tasks):
        return "excluded", None, "retention_followup_not_verified"
    if not t.complete:
        return "missing", None, "probe_incomplete"
    if (len(t.attempts) != 1 or t.final_attempt["payload"]["attempt_index"] != t.plan["designated_attempt_index"]):
        return "excluded", None, "not_single_designated_submission"
    return t.final_observed()


def _calibration(t: _Task, measure: _Measure, eligibility: _Observation | None = None) -> None:
    if t.invalid:
        measure.exclude(t.invalid)
        return
    if eligibility and eligibility[0] == "excluded":
        measure.exclude(eligibility[2] or "ineligible_probe")
        return
    if not t.predictions:
        measure.miss("prediction_unavailable")
        return
    if len(t.predictions) != 1:
        measure.exclude("multiple_predictions")
        return
    prediction = t.predictions[0]
    p = prediction["payload"]
    probability = p.get("probability")
    if p.get("target") != t.plan["prediction_target"] or not _finite_number(probability) or not 0 <= probability <= 1:
        measure.exclude("prediction_target_or_probability_mismatch")
        return
    attempt = next((a for a in t.attempts if a["payload"]["attempt_index"] == t.plan["prediction_attempt_index"]), None)
    if attempt is None:
        measure.miss("predicted_attempt_unavailable")
        return
    outcome = t.outcomes.get(attempt["event_id"])
    if prediction["seq"] >= attempt["seq"]:
        measure.exclude("prediction_not_prospective")
        return
    if outcome is None:
        measure.miss("predicted_outcome_unavailable")
        return
    linked = [e for e in t.outcomes.values() if prediction["event_id"] in e["evidence_ids"]]
    if (linked != [outcome] or outcome["payload"].get("prediction_target") != p["target"]):
        measure.exclude("prediction_outcome_link_mismatch")
        return
    if eligibility and eligibility[0] == "missing":
        measure.miss(eligibility[2] or "probe_unobserved")
        return
    status, correct, reason = t.observed(attempt)
    if status == "observed":
        measure.observe((probability - int(correct))**2)
    elif status == "missing":
        measure.miss(reason or "predicted_outcome_unobserved")
    else:
        measure.exclude(reason or "ineligible_outcome")


def _recovery(t: _Task, metric: _Measure) -> None:
    """One window per verified wrong training attempt.

    A further assistance event closes the window as non-recovery. A later
    verified correct attempt before assistance is recovery. At task completion,
    at least one observed retry with no success is non-recovery; no observed
    opportunity (or unresolved later outcome) is censored, not zero.
    """
    for attempt in t.attempts:
        status, correct, reason = t.observed(attempt)
        if status != "observed":
            metric.exclude(reason or "error_status_unobserved")
            continue
        if correct:
            metric.exclude("not_erroneous")
            continue
        outcome = t.outcomes[attempt["event_id"]]
        closing = min((e["seq"] for e in t.assistance if e["seq"] > outcome["seq"]), default=math.inf)
        later = [a for a in t.attempts if outcome["seq"] < a["seq"] < closing]
        observed_retry, unresolved, recovered = False, False, False
        for next_attempt in later:
            s, c, _ = t.observed(next_attempt)
            if s != "observed":
                unresolved = True
            else:
                observed_retry = True
                if c:
                    recovered = True
                    break
        if recovered:
            metric.observe(1)
        elif unresolved:
            metric.miss("censored_unobserved_retry")
        elif closing != math.inf or (t.complete and observed_retry):
            metric.observe(0)
        else:
            metric.miss("censored_no_observed_recovery_opportunity")


def _group(rows: list[_Task], all_tasks: dict[str, _Task], config: dict, phase: str, condition: str) -> dict:
    training = phase == "training"
    accuracy = _Measure("training_attempt" if training else "designated_unaided_probe_task")
    prompt = _Measure("assistance_events_per_completed_task")
    calibration = _Measure("brier_score_prediction_pair")
    recovery = _Measure("erroneous_training_attempt_recovery")
    attempt_time, scorer_time = _Measure("attempt_elapsed_ms"), _Measure("scorer_elapsed_ms")
    types, levels, raw_types, sources, source_boolean = Counter(), Counter(), Counter(), Counter(), Counter()
    task_results = []
    for t in rows:
        for e in t.events:
            if e["event_type"] == "outcome":
                source = e["payload"].get("evidence", {}).get("source", "unknown")
                sources[source] += 1
                if type(e["payload"].get("correct")) is bool:
                    source_boolean[source] += 1
        for e in t.assistance:
            raw_types[e["payload"]["type"]] += 1
        observation = t.final_observed() if training else _probe(t, all_tasks)
        if training:
            for a in t.attempts:
                _record(accuracy, t.observed(a))
            _recovery(t, recovery)
        else:
            _record(accuracy, observation)
        _calibration(t, calibration, None if training else observation)
        if t.invalid or (not training and observation[0] == "excluded"):
            reason = t.invalid or observation[2] or "ineligible_probe"
            prompt.exclude(reason)
            for _ in t.attempts:
                attempt_time.exclude(reason)
                scorer_time.exclude(reason)
        else:
            if t.complete:
                prompt.observe(len(t.assistance))
                for e in t.assistance:
                    types[e["payload"]["type"]] += 1
                    levels[str(e["payload"]["prompt_level"])] += 1
            else:
                prompt.miss("task_incomplete")
            for a in t.attempts:
                _time(attempt_time, a["payload"].get("elapsed_ms"))
                outcome = t.outcomes.get(a["event_id"])
                if outcome is None:
                    scorer_time.miss("outcome_unavailable")
                elif outcome["payload"].get("evidence", {}).get("source") != "machine-verified":
                    scorer_time.exclude("non_machine_evidence")
                else:
                    _time(scorer_time, outcome["payload"].get("elapsed_ms"))
        task_results.append({
            "task_id": t.plan["task_id"], "pair_id": t.plan["pair_id"], "split": t.plan["split"],
            "status": "excluded" if t.invalid else ("completed" if t.complete else "incomplete"),
            "invalid_reason": t.invalid, "attempts": len(t.attempts),
            "final_correct": observation[1], "final_observation": observation[0],
            "final_reason": observation[2],
            "assistance_codes": [e["payload"].get("selection_code") for e in t.assistance],
        })
    return {
        "condition": condition, "condition_assignment": config["condition_assignment"], "phase": phase,
        "task_set_version": config["task_set_version"], "scorer_version": config["scorer_version"],
        "assigned_policy_version": config["policy_version"], "assigned_model_id": config["model_id"],
        "active_policy_version": None if condition == "unaided" else config["policy_version"],
        "active_model_id": None if condition == "unaided" else config["model_id"],
        "protocol_version": config["protocol_version"], "script_version": config["script_version"],
        "data_mode": config["data_mode"], "planned_tasks": len(rows),
        "presented_tasks": sum(t.presented is not None for t in rows),
        "completed_tasks": sum(t.complete for t in rows),
        "incomplete_tasks": sum(not t.complete and not t.invalid for t in rows),
        "invalid_tasks": sum(bool(t.invalid) for t in rows),
        "accuracy": accuracy.result(),
        "calibration": calibration.result(),
        "error_recovery": recovery.result() if training else {
            **recovery.result(), "unavailable_reason": "not_training"},
        "prompt_use": {
            **prompt.result(), "by_type": {x: types[x] for x in _TYPES},
            "by_level": {str(i): levels[str(i)] for i in range(4)},
            "all_recorded_by_type": {x: raw_types[x] for x in _TYPES},
        },
        "attempt_elapsed": attempt_time.result(), "scorer_elapsed": scorer_time.result(),
        "evidence_counts": {x: sources[x] for x in _SOURCES},
        "boolean_outcomes_by_source": {x: source_boolean[x] for x in _SOURCES},
        "tasks": task_results,
    }


def _plan(config: dict) -> list[dict]:
    plan = config.get("task_plan")
    if type(plan) is not list or not plan:
        raise ValueError("missing predeclared task plan")
    ids = set()
    for item in plan:
        if type(item) is not dict or not all(k in item for k in (
                "task_id", "pair_id", "split", "phase", "condition", "designated_attempt_index",
                "prediction_target", "prediction_attempt_index")):
            raise ValueError("invalid task plan item")
        if (not isinstance(item["task_id"], str) or not item["task_id"] or item["task_id"] in ids
                or not isinstance(item["pair_id"], str) or not item["pair_id"]
                or item["split"] not in ("training", "probe") or item["phase"] not in _PHASES
                or item["condition"] not in ("baseline", "adaptive", "unaided", "ai_only")
                or not isinstance(item["prediction_target"], str) or not item["prediction_target"]
                or type(item["prediction_attempt_index"]) is not int
                or item["prediction_attempt_index"] < 1):
            raise ValueError("invalid or duplicate task plan item")
        designated = item["designated_attempt_index"]
        if item["phase"] == "training":
            if designated is not None or item["split"] != "training":
                raise ValueError("invalid training plan")
        elif type(designated) is not int or designated < 1:
            raise ValueError("probe must predeclare a designated submission")
        ids.add(item["task_id"])
    return plan


def _acquisition(tasks: dict[str, _Task]) -> dict:
    pre, post, change = _Measure("pre_probe_task"), _Measure("post_probe_task"), _Measure("matched_skill_pair")
    before, after = defaultdict(list), defaultdict(list)
    for t in tasks.values():
        if t.plan["phase"] == "pre":
            before[t.plan["pair_id"]].append(t)
            _record(pre, _probe(t, tasks))
        elif t.plan["phase"] == "post":
            after[t.plan["pair_id"]].append(t)
            _record(post, _probe(t, tasks))
    pairs = []
    for pair in sorted(before.keys() | after.keys()):
        a, b = before[pair], after[pair]
        if len(a) != 1 or len(b) != 1:
            change.miss("unmatched_or_ambiguous_pre_post")
            pairs.append({"pair_id": pair, "pre_correct": None, "post_correct": None, "change": None})
            continue
        x, y = _probe(a[0], tasks), _probe(b[0], tasks)
        ordered = (a[0].complete and b[0].presented is not None and
                   a[0].outcomes[a[0].final_attempt["event_id"]]["seq"] < b[0].presented["seq"])
        if a[0].complete and b[0].presented is not None and not ordered:
            value = None
            change.exclude("pre_post_order_mismatch")
        elif x[0] == y[0] == "observed":
            value = int(y[1]) - int(x[1])
            change.observe(value)
        elif "excluded" in (x[0], y[0]):
            value = None
            change.exclude("ineligible_probe_pair")
        else:
            value = None
            change.miss("unobserved_probe_pair")
        pairs.append({"pair_id": pair, "pre_correct": x[1], "post_correct": y[1], "change": value})
    report = change.result()
    if report["missing"] or report["excluded"]:
        report["value"] = None  # do not present complete-case change as full acquisition
    return {**report, "pre": pre.result(), "post": post.result(), "pairs": pairs,
            "unavailable_reason": "no_pre_post_pairs" if not pairs else None}


def _session(events: list[dict]) -> dict:
    sid = events[0]["session_id"]
    if [e["seq"] for e in events] != list(range(1, len(events)+1)):
        return {"session_id": sid, "status": "unreportable", "reason": "missing_or_unordered_history"}
    starts = [e for e in events if e["event_type"] == "session_started"]
    ends = [e for e in events if e["event_type"] == "session_ended"]
    if len(starts) != 1 or starts[0] != events[0]:
        return {"session_id": sid, "status": "unreportable", "reason": "invalid_session_start"}
    if ends and (len(ends) != 1 or ends[0] != events[-1]):
        return {"session_id": sid, "status": "unreportable", "reason": "invalid_session_end"}
    config = starts[0]["payload"].get("configuration", {})
    if config.get("data_mode") != "synthetic":
        return {"session_id": sid, "status": "unreportable", "reason": "non_synthetic_mode_not_supported"}
    if not all(k in config for k in _CONFIG_KEYS):
        return {"session_id": sid, "status": "unreportable", "reason": "missing_configuration_provenance"}
    # Check types, not Python truthiness/equality (True == 1).
    # Null model identity is only meaningful for an unbacked assignment;
    # a requested selector still needs a declared ID on both records.
    if (type(config["model_backed"]) is not bool
            or not _nonempty_text(config["policy_version"])
            or (config["model_id"] is not None and not _nonempty_text(config["model_id"]))
            or (config["model_backed"] and config["model_id"] is None)):
        return {"session_id": sid, "status": "unreportable", "reason": "invalid_configuration_provenance"}
    try:
        plan = _plan(config)
    except ValueError as exc:
        return {"session_id": sid, "status": "unreportable", "reason": str(exc)}
    by_task = defaultdict(list)
    for e in events:
        if e["event_type"] in _KINDS:
            by_task[e["task_id"]].append(e)
    tasks = {p["task_id"]: _review(p, by_task.pop(p["task_id"], []), config) for p in plan}
    # Any unplanned task's events are recorded as protocol deviations, never included.
    unexpected = {str(k): len(v) for k, v in by_task.items()}
    # Require sequential task blocks (no interleaving or out-of-plan presentation).
    active = [t for t in tasks.values() if t.events]
    for i, t in enumerate(active):
        for later in active[i+1:]:
            if t.events[-1]["seq"] >= later.events[0]["seq"]:
                t.invalid = t.invalid or "task_block_order_mismatch"
                later.invalid = later.invalid or "task_block_order_mismatch"
        if (t.plan["phase"] == "training" and
                t.plan["condition"] != config["condition_assignment"]):
            t.invalid = t.invalid or "training_condition_assignment_mismatch"
    completed = (len(ends) == 1 and ends[0] == events[-1] and
                 ends[0]["payload"].get("status") == "completed" and
                 all(t.complete for t in tasks.values()) and not unexpected)
    groups = defaultdict(list)
    for t in tasks.values():
        groups[(t.plan["phase"], t.plan["condition"])].append(t)
    return {
        "session_id": sid, "status": "completed" if completed else "incomplete",
        "configuration": {k: config[k] for k in _CONFIG_KEYS},
        "execution_order": config.get("execution_order"),
        "task_plan": plan,
        "unexpected_task_event_counts": unexpected,
        "groups": [_group(rows, tasks, config, phase, condition)
                   for (phase, condition), rows in groups.items()],
        "acquisition": _acquisition(tasks),
        "retention_planned": any(p["phase"] == "retention" for p in plan),
        "retention_collected": any(t.plan["phase"] == "retention"
                                   and _probe(t, tasks)[0] == "observed" for t in tasks.values()),
    }


def _matched(sessions: list[dict]) -> list[dict]:
    by_run = defaultdict(list)
    for s in sessions:
        if "configuration" in s:
            by_run[s["configuration"]["run_id"]].append(s)
    result = []
    for run_id, members in sorted(by_run.items()):
        arms = {s["configuration"]["condition_assignment"]: s for s in members}
        if len(members) != 2 or set(arms) != {"baseline", "adaptive"}:
            result.append({"run_id": run_id, "status": "unavailable", "reason": "missing_or_duplicate_arm"})
            continue
        base, adaptive = arms["baseline"], arms["adaptive"]
        def comparable(s):
            return {k: v for k, v in s["configuration"].items()
                    if k not in ("condition_assignment", "policy_version")}
        def plan_signature(s):
            return [{k: v for k, v in p.items() if k != "condition"} for p in s["task_plan"]]
        if comparable(base) != comparable(adaptive) or plan_signature(base) != plan_signature(adaptive):
            result.append({"run_id": run_id, "status": "unavailable", "reason": "unmatched_configuration_or_plan"})
            continue
        def tasks(s):
            return {t["task_id"]: (g["phase"], t) for g in s["groups"] for t in g["tasks"]}
        a, b = tasks(base), tasks(adaptive)
        comparisons = {}
        for phase in _PHASES:
            measure = _Measure("matched_final_task_accuracy_difference")
            base_accuracy, adaptive_accuracy = _Measure("matched_baseline_task"), _Measure("matched_adaptive_task")
            pairs = []
            for task_id, (p, x) in a.items():
                if p != phase:
                    continue
                y = b[task_id][1]
                for m, t in ((base_accuracy, x), (adaptive_accuracy, y)):
                    _record(m, (t["final_observation"], t["final_correct"], t["final_reason"]))
                if x["final_observation"] == y["final_observation"] == "observed":
                    difference = int(y["final_correct"]) - int(x["final_correct"])
                    measure.observe(difference)
                elif "excluded" in (x["final_observation"], y["final_observation"]):
                    difference = None
                    measure.exclude("ineligible_task_pair")
                else:
                    difference = None
                    measure.miss("unobserved_task_pair")
                pairs.append({"task_id": task_id, "baseline_correct": x["final_correct"],
                              "adaptive_correct": y["final_correct"], "difference": difference,
                              "baseline_codes": x["assistance_codes"], "adaptive_codes": y["assistance_codes"]})
            if pairs:
                comparisons[phase] = {**measure.result(), "baseline": base_accuracy.result(),
                                      "adaptive": adaptive_accuracy.result(), "pairs": pairs}
        result.append({"run_id": run_id, "status": "paired", "seed": base["configuration"]["seed"],
                       "phases": comparisons,
                       "interpretation": "scripted engineering comparison only; no human learning or model accuracy claim"})
    return result


def complementarity(joint: dict[str, bool | None] | None = None,
                    human_only: dict[str, bool | None] | None = None,
                    ai_only: dict[str, bool | None] | None = None, *,
                    comparable: bool = False) -> dict:
    """Compute ADR-010 complementarity only for explicitly comparable task sets.

    Caller must establish matching conditions, task versions/scoring and
    eligible observed accuracy before supplying task-ID maps. This synthetic
    runner does not collect the comparators. Missing members make the full
    matched contrast unavailable rather than silently imputing or dropping them.
    """
    metric = _Measure("matched_joint_minus_max_comparator")
    arm_metrics = [_Measure("comparator_task") for _ in range(3)]
    arms = (joint, human_only, ai_only)
    for arm, m in zip(arms, arm_metrics):
        if arm is None:
            continue
        for value in arm.values():
            if type(value) is bool:
                m.observe(int(value))
            else:
                m.miss("comparator_correctness_unobserved")
    reason = None
    if not comparable or any(arm is None for arm in arms):
        reason = "no_matched_human_only_and_ai_only_comparators"
    elif not joint or set(joint) != set(human_only) or set(joint) != set(ai_only):
        reason = "unmatched_comparator_task_sets"
    else:
        for key in joint:
            if all(type(arm[key]) is bool for arm in arms):
                metric.observe(0)  # observed triplet count; contrast calculated below
            else:
                metric.miss("unobserved_comparator_triplet")
        if metric.missing:
            reason = "incomplete_comparator_observations"
    result = metric.result()
    summaries = [m.result() for m in arm_metrics]
    result["numerator"] = None  # contrast of means, not a sum of successes
    result["value"] = (summaries[0]["value"] - max(summaries[1]["value"], summaries[2]["value"])
                       if reason is None else None)
    return {**result, "unavailable_reason": reason,
            "joint_accuracy": summaries[0], "human_only_accuracy": summaries[1],
            "ai_only_accuracy": summaries[2]}


def build_report(events: list[dict]) -> dict:
    """JSON-compatible report; separate sessions, conditions, phases and sources.

    Accept committed EventStore replay in any session ordering, but each session
    must be in contiguous sequence. No human sessions are interpreted in v0.1.
    """
    by_session = defaultdict(list)
    for e in events:
        by_session[e["session_id"]].append(e)
    sessions = [_session(rows) for _, rows in sorted(by_session.items())]
    return {
        "report_version": REPORT_VERSION, "data_mode": "synthetic_only",
        "interpretation": "Synthetic scripted engineering validation; not evidence of human learning, clinical effects, or real model capability.",
        "sessions": sessions, "matched_comparisons": _matched(sessions),
        "complementarity": complementarity(),
    }
