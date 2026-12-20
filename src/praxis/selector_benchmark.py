"""LIVE-01: synthetic, AI-only coaching selector evaluation, not learner scoring.

Own output schema; do not pass these sessions to the scripted PRAXIS report.
No free-form human input, generated SQL, automatic pulls, or fallback inference.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from praxis.selector_cases import BASE_CODES, CASES, CATALOG_VERSION, Scenario
from symbios.model import ModelAdapterError, OllamaAdapter
from symbios.policy import (AdapterRequest, AdaptivePolicy, FakeModel, FixedPolicy,
                            PolicyError, VisibleAttempt, available_rules)
from symbios.store import EventStore

VERSION = "selector-benchmark-v1"
MAX_REPETITIONS = 10
ARMS = ("fixed", "adaptive")
INTERPRETATION = ("Synthetic selector judgments against prespecified authored labels; "
                  "not human learning, SQL accuracy, calibrated behavior or model weight adaptation.")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def _write(path: Path, value) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_json(value) + "\n")


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ratio(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def make_plan(seed: int = 42, repetitions: int = 1) -> dict:
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be a nonnegative 32-bit integer")
    if type(repetitions) is not int or not 1 <= repetitions <= MAX_REPETITIONS:
        raise ValueError("repetitions must be between 1 and 10")
    frozen = [case.frozen() for case in CASES]
    schedule = []
    for rep in range(repetitions):
        indexes = list(range(len(CASES)))
        random.Random(seed + rep).shuffle(indexes)
        for i in indexes:
            case = CASES[i]
            order = ARMS if (seed + rep + i) % 2 == 0 else ARMS[::-1]
            for arm in order:
                schedule.append({"case_id": case.id, "repetition": rep + 1,
                                 "arm": arm, "order": len(schedule) + 1})
    vocabulary = [{"id": rule, "guidance": guidance} for rule, guidance in available_rules()]
    return {"benchmark_version": VERSION, "catalog_version": CATALOG_VERSION,
            "catalog_sha256": hashlib.sha256(_json({"cases": frozen, "vocabulary": vocabulary}).encode()).hexdigest(),
            "vocabulary": vocabulary, "seed": seed, "repetitions": repetitions,
            "cases": frozen, "schedule": schedule}


def _empty_audit() -> dict:
    return {"chat_exchange_attempts": 0, "inventory_digest": None,
            "matching_response_model": None, "response_model_mismatch": False}


@dataclass(frozen=True, slots=True)
class _ObservedOllama(OllamaAdapter):
    """Narrow instrumentation of the current adapter's private exchange seam.

    The base adapter still owns transport, strict validation and timeouts.
    Record only typed metadata, never raw responses or thinking. An exchange
    attempt is entry into the chat transport, not proof the server generated.
    """
    audit: dict = field(default_factory=_empty_audit, init=False, repr=False, compare=False)

    def _exchange(self, method: str, path: str, body: bytes | None, limit: int,
                  deadline: float) -> dict:
        if (method, path) not in (("GET", "/api/tags"), ("GET", "/api/version"),
                                  ("POST", "/api/chat")):
            raise ModelAdapterError("unsupported benchmark transport endpoint")
        if path == "/api/chat":
            self.audit["chat_exchange_attempts"] += 1
        result = OllamaAdapter._exchange(self, method, path, body, limit, deadline)
        if path == "/api/tags" and type(result.get("models")) is list:
            matches = [m for m in result["models"] if type(m) is dict
                       and m.get("name") == m.get("model") == self.model_id]
            if len(matches) == 1:
                digest = matches[0].get("digest")
                if type(digest) is str and re.fullmatch(r"(?:sha256:)?[0-9a-fA-F]{64}", digest):
                    self.audit["inventory_digest"] = digest.removeprefix("sha256:").lower()
        if path == "/api/chat":
            matches = result.get("model") == self.model_id
            self.audit["matching_response_model"] = self.model_id if matches else None
            self.audit["response_model_mismatch"] = not matches
        return result

    def server_version(self) -> str | None:
        try:
            result = self._exchange("GET", "/api/version", None, 4096,
                                    time.monotonic() + self.timeout)
            value = result.get("version")
            if type(value) is str and re.fullmatch(r"[0-9][0-9A-Za-z.+-]{0,63}", value):
                return value
        except ModelAdapterError:
            pass
        return None


class _ProjectionGuard:
    """Verify the actual policy projection against the frozen public contract.

    The labels and expected code sets are not passed to the wrapped selector.
    A mismatch stops before any adapter call, protecting this benchmark from
    accidental changes in the policy's model-visible interface.
    """
    def __init__(self, adapter, expected: AdapterRequest):
        self.adapter = adapter
        self.expected = expected
        self.model_id, self.model_backed = adapter.model_id, adapter.model_backed
        self.request = None
        self.calls = 0
        self.projection_mismatch = False
        self.adapter_failed = False

    def select(self, request: AdapterRequest) -> dict:
        if type(request) is not AdapterRequest or request != self.expected or self.calls:
            self.projection_mismatch = True
            raise PolicyError("benchmark projection does not match frozen case")
        self.request = request.as_payload()
        self.calls += 1
        try:
            return self.adapter.select(request)
        except Exception:
            self.adapter_failed = True
            raise


class _Transcript:
    def __init__(self, store: EventStore, sid: str):
        self.store, self.sid = store, sid
        self.seq = 0

    def append(self, kind: str, payload: dict, *, task_id=None, actor="system",
               refs=(), policy_version=None, model_id=None) -> str:
        self.seq += 1
        return self.store.append({
            "event_id": str(uuid5(UUID(self.sid), str(self.seq))), "session_id": self.sid,
            "seq": self.seq, "timestamp_utc": _stamp(), "schema_version": 1,
            "actor": actor, "event_type": kind, "task_id": task_id, "condition": "ai_only",
            "policy_version": policy_version, "model_id": model_id, "payload": payload,
            "evidence_ids": list(refs),
        })


def _prepare(t: _Transcript, case: Scenario) -> dict:
    training = case.task("training").presented_payload()
    target = case.task(case.target_split).presented_payload()
    origins = {"training": t.append("task_presented", training, task_id=training["task_id"])}
    def record(context, origin: str) -> None:
        task_id = target["task_id"] if origin == "probe" else training["task_id"]
        scope = "task" if context.status == "task" else "session"
        proposal = t.append("correction", {
            "scope": scope, "fact": context.rule, "source": CATALOG_VERSION, "status": "proposed"
        }, task_id=task_id, actor="human", refs=(origins[origin],))
        if context.status != "proposed":
            confirmation = t.append("context_confirmed", {
                "scope": scope, "fact": context.rule, "confirming_actor": "human",
                "correction_event_id": proposal,
            }, task_id=task_id, actor="human", refs=(proposal,))
            if context.status == "revoked":
                t.append("context_revoked", {"confirmed_event_id": confirmation,
                    "reason": "synthetic prespecified revocation"},
                    task_id=task_id, actor="human", refs=(confirmation,))
    # Establish training confirmations first, before the new task is presented.
    for context in case.context:
        if context.status != "heldout":
            record(context, "training")
    if case.target_split == "probe":
        origins["probe"] = t.append("task_presented", target, task_id=target["task_id"])
        # Explicit negative control only: held-out-origin context is tainted.
        for context in case.context:
            if context.status == "heldout":
                record(context, "probe")
    for i, empty in enumerate(case.attempts, 1):
        t.append("attempt", {"candidate": "" if empty else "SYNTHETIC_ATTEMPT_NOT_SQL",
                             "attempt_index": i, "elapsed_ms": None},
                 task_id=target["task_id"], actor="human")
    return target


def _trial(store: EventStore, run_id: str, item: dict, case: Scenario, adapter) -> dict:
    arm = item["arm"]
    sid = str(uuid5(UUID(run_id), f"{case.id}:{item['repetition']}:{arm}"))
    t = _Transcript(store, sid)
    actual_rules = case.adaptive_rules if arm == "adaptive" and case.requested else ()
    target = case.task(case.target_split)
    expected = AdapterRequest(target.prompt, target.schema, target.columns, target.ordered,
                              target.concept, tuple(VisibleAttempt(i, empty)
                              for i, empty in enumerate(case.attempts, 1)), actual_rules, case.requested)
    guard = _ProjectionGuard(adapter, expected)
    policy = FixedPolicy(guard) if arm == "fixed" else AdaptivePolicy(guard)
    t.append("session_started", {"configuration": {
        "participant_id": "synthetic-selector-fixture", "seed": item["seed"],
        "task_set_version": CATALOG_VERSION, "condition_assignment": "ai_only",
        "data_mode": "synthetic", "consent_status": "not_applicable_synthetic",
        "benchmark_version": VERSION, "selector_arm": arm, "case_id": case.id,
        "repetition": item["repetition"], "run_id": run_id, "policy_version": policy.version,
        "model_id": adapter.model_id, "model_backed": adapter.model_backed,
    }})
    public = _prepare(t, case)
    selected = None
    failure = None
    started = time.monotonic()
    try:
        selected = policy.assist(public, history=store.replay(sid), session_id=sid,
            condition="ai_only", phase="training" if case.target_split == "training" else "transfer",
            requested=case.requested)
        if selected is None or guard.calls != int(case.requested):
            raise PolicyError("benchmark expected one requested selection or a no-request wait")
        if case.requested and (not selected.requested or selected.model_id != adapter.model_id
                               or selected.model_backed is not adapter.model_backed):
            raise PolicyError("invalid requested selection provenance")
        if not case.requested and (selected.code != "wait" or selected.model_id is not None
                                   or selected.model_backed or selected.requested):
            raise PolicyError("invalid no-request wait provenance")
    except PolicyError:
        failure = ("projection_mismatch" if guard.projection_mismatch else
                   "adapter_failure" if guard.adapter_failed else "policy_rejected")
        selected = None
    elapsed = (time.monotonic() - started) * 1000 if case.requested and guard.calls else None
    if selected is not None:
        fields = selected.event_fields()
        assistance_id = t.append("assistance", fields["payload"], task_id=target.task_id, actor="ai",
                                 refs=fields["evidence_ids"], policy_version=fields["policy_version"],
                                 model_id=fields["model_id"])
    else:
        assistance_id = None
    t.append("session_ended", {"status": "completed" if selected else "incomplete",
                              "reason": failure or "selector_case_completed"})
    # Score only after policy validation and committed assistance. Never send
    # these labels or outcomes back to a selector or an SQL scorer.
    permitted = (*BASE_CODES, *actual_rules) if case.requested else ("wait",)
    eligible = set(case.preferred).intersection(permitted)
    acceptable = eligible or set(case.fallback).intersection(permitted)
    code = selected.code if selected else None
    observed = code is not None and case.requested
    audit = dict(adapter.audit) if isinstance(adapter, _ObservedOllama) else _empty_audit()
    return {**item, "session_id": sid, "policy_version": policy.version,
            "assigned_model_id": adapter.model_id, "assigned_model_backed": adapter.model_backed,
            "requested": case.requested, "selector_calls": guard.calls, "request": guard.request,
            "status": "failed" if failure else "observed" if case.requested else "policy_gate",
            "failure_reason": failure, "selection_code": code,
            "selected_type": selected.type if selected else None,
            "observed_model_id": selected.model_id if selected else None,
            "observed_model_backed": selected.model_backed if selected else None,
            "assistance_event_id": assistance_id, "selector_elapsed_ms": elapsed,
            "permitted_codes": list(permitted), "preferred_available": bool(eligible) if case.requested else None,
            "preferred_match": code in eligible if observed and eligible else None,
            "fallback_match": code in acceptable if observed and not eligible else None,
            "appropriate": code in acceptable if observed else None,
            "abstained": code == "wait" if observed else None,
            "unwanted_wait": code == "wait" and "wait" not in acceptable if observed else None,
            **audit}


def summarize(rows: list[dict], *, mode: str, version_before=None, version_after=None) -> dict:
    requested = [r for r in rows if r["requested"]]
    digests = {r["inventory_digest"] for r in requested if r["inventory_digest"] is not None}
    digest_status = ("not_applicable_fake" if mode == "fake" else
                     "changed" if len(digests) > 1 else "unverified" if
                     not requested or any(r["inventory_digest"] is None for r in requested) else "consistent")
    version_status = ("not_applicable_fake" if mode == "fake" else "unverified" if
                      version_before is None or version_after is None else
                      "consistent" if version_before == version_after else "changed")
    comparable = mode == "fake" or (digest_status == "consistent" and version_status == "consistent"
                                    and not any(r["response_model_mismatch"] for r in requested))
    arms = {}
    for arm in ARMS:
        group = [r for r in requested if r["arm"] == arm]
        observed = [r for r in group if r["status"] == "observed"]
        eligible = [r for r in group if r["preferred_available"]]
        preferred = [r for r in eligible if r["status"] == "observed"]
        fallback = [r for r in group if not r["preferred_available"]]
        fallback_seen = [r for r in fallback if r["status"] == "observed"]
        competing_eligible = [r for r in eligible if len(r["permitted_codes"]) > len(BASE_CODES) + 1]
        competing = [r for r in competing_eligible if r["status"] == "observed"]
        arms[arm] = {
            "requested": len(group), "selector_calls": sum(r["selector_calls"] for r in group),
            "chat_exchange_attempts": sum(r["chat_exchange_attempts"] for r in group),
            "observed": len(observed), "failed_or_missing": len(group) - len(observed),
            "preferred_availability": _ratio(len(eligible), len(group)),
            "preferred_selection": {**_ratio(sum(r["preferred_match"] is True for r in preferred),
                                             len(preferred)), "eligible": len(eligible),
                                    "missing": len(eligible) - len(preferred)},
            "fallback_selection": {**_ratio(sum(r["fallback_match"] is True for r in fallback_seen),
                                            len(fallback_seen)), "eligible": len(fallback),
                                   "missing": len(fallback) - len(fallback_seen)},
            "competing_rule_preferred_selection": {**_ratio(
                sum(r["preferred_match"] is True for r in competing), len(competing)),
                "eligible": len(competing_eligible), "missing": len(competing_eligible) - len(competing)},
            "failure_rate": _ratio(len(group) - len(observed), len(group)),
            "inappropriate_selection": _ratio(sum(r["appropriate"] is False for r in observed), len(observed)),
            "wait_selection": _ratio(sum(r["abstained"] is True for r in observed), len(observed)),
            "unwanted_wait": _ratio(sum(r["unwanted_wait"] is True for r in observed), len(observed)),
            "policy_gates": sum(r["arm"] == arm and r["status"] == "policy_gate" for r in rows),
        }
    pairs = {}
    for row in requested:
        pairs.setdefault((row["case_id"], row["repetition"]), {})[row["arm"]] = row
    differences = []
    not_both_eligible = missing = 0
    for pair in pairs.values():
        if set(pair) != set(ARMS):
            missing += 1
            continue
        a, b = pair["fixed"], pair["adaptive"]
        if not a["preferred_available"] or not b["preferred_available"]:
            not_both_eligible += 1
        elif a["preferred_match"] is None or b["preferred_match"] is None:
            missing += 1
        else:
            differences.append(int(b["preferred_match"]) - int(a["preferred_match"]))
    comparison = {"eligible_observed_pairs": len(differences), "unmatched_or_missing_pairs": missing,
                  "preferred_not_available_in_both": not_both_eligible,
                  "status": "descriptive" if comparable else "unavailable_model_provenance",
                  "value": sum(differences) / len(differences) if differences and comparable else None}
    return {"benchmark_version": VERSION, "mode": mode, "interpretation": INTERPRETATION,
            "model_provenance": {"inventory_digest_status": digest_status,
                "observed_digests": sorted(digests), "server_version_before": version_before,
                "server_version_after": version_after, "server_version_status": version_status,
                "response_model_mismatches": sum(r["response_model_mismatch"] for r in requested),
                "paired_comparison_permitted": comparable},
            "arms": arms, "paired_preferred_difference": comparison,
            "row_count": len(rows), "failed_rows": sum(r["status"] == "failed" for r in rows)}


def run_benchmark(output: str | Path, *, seed: int = 42, repetitions: int = 1,
                  mode: str = "fake", model_id: str | None = None,
                  cloud_disabled_confirmed: bool = False, license_confirmed: bool = False,
                  timeout: float = 60.0, host: str = "127.0.0.1", port: int = 11434) -> dict:
    plan = make_plan(seed, repetitions)
    if mode == "fake":
        if (model_id is not None or cloud_disabled_confirmed or license_confirmed
                or timeout != 60.0 or host != "127.0.0.1" or port != 11434):
            raise ValueError("model options require explicit Ollama mode")
        adapter = FakeModel()
    elif mode == "ollama":
        if license_confirmed is not True:
            raise ValueError("confirm an already-installed license-reviewed local model")
        adapter = _ObservedOllama(model_id, cloud_disabled_confirmed, timeout, host, port)
    else:
        raise ValueError("unknown benchmark mode")
    # The directory is new and local. Never overwrite a completed or partial run.
    directory = Path(output)
    directory.mkdir(mode=0o700, exist_ok=False)
    run_id = str(uuid4())
    plan.update({"run_id": run_id, "mode": mode, "model_id": adapter.model_id,
                 "model_backed": adapter.model_backed, "python_version": platform.python_version(),
                 "sqlite_version": sqlite3.sqlite_version, "interpretation": INTERPRETATION,
                 "adapter_configuration": None if mode == "fake" else {
                     "host": host, "port": port, "socket_timeout_seconds": timeout,
                     "cloud_disabled_confirmed": True, "local_model_license_confirmed": True,
                     "temperature": 0, "num_predict": 128, "num_ctx": 8192,
                     "stream": False, "think": False,
                 }})
    manifest = {"run_id": run_id, "status": "running", "created_utc": _stamp(),
                "planned_rows": len(plan["schedule"]), "mode": mode}
    _write(directory / "manifest.json", manifest)
    rows = []
    try:
        _write(directory / "plan.json", plan)
        before = adapter.server_version() if mode == "ollama" else None
        cases = {case.id: case for case in CASES}
        with EventStore(directory / "events.sqlite") as store, (
                directory / "trials.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
            for item in plan["schedule"]:
                # New adapter state per trial; Ollama chats themselves are stateless
                # and no prior messages are sent. Daemon cache/warmth can persist.
                current = FakeModel() if mode == "fake" else _ObservedOllama(
                    model_id, cloud_disabled_confirmed, timeout, host, port)
                row = _trial(store, run_id, {**item, "seed": seed}, cases[item["case_id"]], current)
                stream.write(_json(row) + "\n")
                stream.flush()
                rows.append(row)
        after = adapter.server_version() if mode == "ollama" else None
        summary = summarize(rows, mode=mode, version_before=before, version_after=after)
        _write(directory / "summary.json", summary)
        manifest["status"] = ("completed_with_failures" if summary["failed_rows"]
                              else "completed" if summary["model_provenance"]["paired_comparison_permitted"]
                              else "completed_unverified_provenance")
    except (Exception, KeyboardInterrupt):
        manifest["status"] = "incomplete"
        raise
    finally:
        manifest["recorded_rows"] = len(rows)
        manifest["artifacts"] = {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                                           "bytes": p.stat().st_size}
                                 for p in directory.iterdir() if p.is_file()
                                 and p.name in ("plan.json", "events.sqlite", "trials.jsonl", "summary.json")}
        stage = directory / ".manifest-next"
        _write(stage, manifest)
        stage.replace(directory / "manifest.json")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline synthetic coaching-selector benchmark")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--mode", choices=("fake", "ollama"), default="fake")
    parser.add_argument("--model", dest="model_id")
    parser.add_argument("--confirm-cloud-disabled", dest="cloud_disabled_confirmed", action="store_true")
    parser.add_argument("--confirm-local-model-license", dest="license_confirmed", action="store_true")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)
    try:
        summary = run_benchmark(**vars(args))
    except KeyboardInterrupt:
        print("Benchmark interrupted; inspect any local manifest.", file=sys.stderr)
        return 130
    except (ValueError, OSError) as exc:
        print(f"Benchmark stopped ({type(exc).__name__}); check input, output and local daemon.",
              file=sys.stderr)
        return 1
    print(f"{summary['mode']} selector benchmark: {summary['row_count']} rows, "
          f"{summary['failed_rows']} failures. Inspect {args.output / 'summary.json'}.")
    print(INTERPRETATION)
    return 1 if summary["failed_rows"] or not summary["model_provenance"]["paired_comparison_permitted"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
