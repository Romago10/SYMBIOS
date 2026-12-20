"""REL-01: factorial, synthetic diagnostic on known LIVE-01 cases.

This is not a new coaching policy, human intervention, or validation dataset.
Only presentation of already-authorized context and system instruction change.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import sqlite3
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from praxis.selector_benchmark import (
    _ObservedOllama, _json, _ratio, _stamp, _trial, _write, make_plan as live_plan,
    summarize as live_summary,
)
from praxis.selector_cases import CASES
from symbios.model import ModelAdapterError, _MAX_HTTP_REQUEST, _SYSTEM
from symbios.policy import AdapterRequest, FakeModel
from symbios.store import EventStore

VERSION = "relevance-diagnostic-v1"
INTERPRETATION = ("Known synthetic selector cases; repeated diagnostic, not independent "
                  "validation, human learning, or model weight adaptation.")
# This is a generic decision criterion, not a rule ranking or expected answer.
PRIORITY = (" Focus on the learner's stated immediate question or preference, not just the "
            "broad task topic. Compare each authorized principle with that specific obstacle. "
            "Choose the most directly applicable principle when one fits. If none fits, "
            "consider a general action; respect an explicit request to work independently "
            "or an explicitly unspecified obstacle. List position is not evidence of relevance.")
VARIANTS = ("original", "reversed", "priority", "priority-reversed")
COMPETING_IDS = ("order-competing", "count-competing", "join-competing", "clarification-first")
CONTROL_IDS = ("null-relevant", "revoked-rule", "requested-selector-wait", "no-request-policy-gate")
CASE_IDS = COMPETING_IDS + CONTROL_IDS


def _variant(variant: str) -> tuple[bool, bool]:
    if variant not in VARIANTS:
        raise ValueError("unknown diagnostic variant")
    return variant in ("reversed", "priority-reversed"), variant in ("priority", "priority-reversed")


def make_plan(seed: int = 42, repetitions: int = 1) -> dict:
    source = live_plan(seed, repetitions)  # also validates bounds/types
    frozen = [case.frozen() for case in CASES if case.id in CASE_IDS]
    factors = {v: dict(zip(("reverse_visible_rules", "priority_instruction"), _variant(v)))
               for v in VARIANTS}
    # Balance every position within the competing and control strata separately.
    # Shuffle case blocks after assigning the rotations.
    schedule = []
    for rep in range(repetitions):
        rng = random.Random(seed + rep)
        blocks = []
        for stratum in (COMPETING_IDS, CONTROL_IDS):
            shuffled = list(stratum)
            rng.shuffle(shuffled)
            for i, case_id in enumerate(shuffled):
                offset = (seed + rep + i) % len(VARIANTS)
                blocks.append((case_id, VARIANTS[offset:] + VARIANTS[:offset]))
        rng.shuffle(blocks)
        for case_id, order in blocks:
            for variant in order:
                schedule.append({"case_id": case_id, "variant": variant, "arm": "adaptive",
                                 "repetition": rep + 1, "order": len(schedule) + 1})
    definition = {"source_catalog_version": source["catalog_version"],
                  "source_catalog_sha256": source["catalog_sha256"], "cases": frozen,
                  "vocabulary": source["vocabulary"], "variants": factors,
                  "base_system_instruction": _SYSTEM, "priority_suffix": PRIORITY}
    return {**definition, "diagnostic_version": VERSION, "seed": seed, "repetitions": repetitions,
            "definition_sha256": hashlib.sha256(_json(definition).encode()).hexdigest(),
            "schedule": schedule, "interpretation": INTERPRETATION}


def transform(body: bytes, request: dict, variant: str) -> tuple[bytes, dict]:
    """Change only system suffix and visible list order; preserve response enum.

    The base adapter builds and bounds all requests and validates all responses.
    Assert its exact observed projection before changing presentation. No labels
    or case identifiers are arguments to this function.
    """
    reverse, priority = _variant(variant)
    try:
        payload = json.loads(body)
        messages = payload["messages"]
        if (len(messages) != 2 or messages[0]["role"] != "system"
                or messages[1]["role"] != "user" or json.loads(messages[1]["content"]) != request
                or not messages[0]["content"].startswith(_SYSTEM)):
            raise ModelAdapterError("unexpected base adapter projection")
        presented = json.loads(messages[1]["content"])
        if reverse:
            presented["confirmed_rules"].reverse()
            messages[1]["content"] = json.dumps(presented, ensure_ascii=False, allow_nan=False,
                                                 separators=(",", ":"))
        if priority:
            messages[0]["content"] += PRIORITY
        # Use base adapter encoding; original variant must be byte-identical.
        outgoing = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                              separators=(",", ":")).encode("utf-8")
        if len(outgoing) > _MAX_HTTP_REQUEST:
            raise ModelAdapterError("diagnostic request exceeds adapter budget")
        return outgoing, {"presented_request": presented,
                          "wire_request_sha256": hashlib.sha256(outgoing).hexdigest()}
    except (TypeError, ValueError, IndexError, KeyError, AttributeError, RecursionError) as exc:
        raise ModelAdapterError("invalid base diagnostic request") from exc


@dataclass(frozen=True, slots=True)
class DiagnosticOllama(_ObservedOllama):
    variant: str = "original"
    presentation: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def select(self, request: AdapterRequest) -> dict:
        _variant(self.variant)
        self.presentation["original_request"] = request.as_payload()
        return super(DiagnosticOllama, self).select(request)

    def _exchange(self, method: str, path: str, body: bytes | None, limit: int,
                  deadline: float) -> dict:
        if (method, path) == ("POST", "/api/chat"):
            if body is None or "original_request" not in self.presentation:
                raise ModelAdapterError("missing validated projection")
            body, observed = transform(body, self.presentation["original_request"], self.variant)
            self.presentation.update(observed)
        return _ObservedOllama._exchange(self, method, path, body, limit, deadline)


class DiagnosticFake(FakeModel):
    """First-visible-rule fixture. Does not simulate following a prompt."""

    def __init__(self, variant: str):
        self.variant = variant
        self.presentation = {}

    def select(self, request: AdapterRequest) -> dict:
        reverse, _ = _variant(self.variant)
        visible = replace(request, confirmed_rules=request.confirmed_rules[::-1]) if reverse else request
        self.presentation["presented_request"] = visible.as_payload()
        return super().select(visible)


def summarize(rows: list[dict], *, mode: str, version_before=None, version_after=None) -> dict:
    # Use only the shared provenance calculation; v1 arm statistics are NOT
    # applicable to this factorial design, whose rows are all adaptive policy.
    provenance = live_summary(rows, mode=mode, version_before=version_before,
                              version_after=version_after)["model_provenance"]
    comparable = provenance["paired_comparison_permitted"]
    metrics = {}
    for variant in VARIANTS:
        group = [r for r in rows if r["variant"] == variant]
        competing = [r for r in group if r["case_id"] in COMPETING_IDS]
        controls = [r for r in group if r["case_id"] in CONTROL_IDS and r["requested"]]
        def preferred(group):
            seen = [r for r in group if r["status"] == "observed"]
            return {**_ratio(sum(r["preferred_match"] is True for r in seen), len(seen)),
                    "scheduled": len(group), "missing": len(group) - len(seen)}
        metrics[variant] = {"competing_preferred": preferred(competing),
                            "requested_control_preferred": preferred(controls),
                            "policy_gates": sum(r["status"] == "policy_gate" for r in group),
                            "failures": sum(r["status"] == "failed" for r in group),
                            "chat_exchange_attempts": sum(r["chat_exchange_attempts"] for r in group)}
    # Pair by case/repetition. Four separate contrasts isolate one factor at a
    # time, with the other fixed; no pooling repeated trials as independent cases.
    pairs = {}
    for row in rows:
        if row["case_id"] in COMPETING_IDS:
            pairs.setdefault((row["case_id"], row["repetition"]), {})[row["variant"]] = row
    contrasts = {}
    comparisons = (("order_at_original_prompt", "original", "reversed"),
                   ("order_at_priority_prompt", "priority", "priority-reversed"),
                   ("priority_at_original_order", "original", "priority"),
                   ("priority_at_reversed_order", "reversed", "priority-reversed"))
    for name, before, after in comparisons:
        diffs = []
        for pair in pairs.values():
            a = pair.get(before, {}).get("preferred_match")
            b = pair.get(after, {}).get("preferred_match")
            if type(a) is bool and type(b) is bool:
                diffs.append(int(b) - int(a))
        contrasts[name] = {"matched_observed": len(diffs), "missing": len(pairs) - len(diffs),
                           "improved": diffs.count(1) if comparable else None,
                           "worsened": diffs.count(-1) if comparable else None,
                           "unchanged": diffs.count(0) if comparable else None,
                           "difference": sum(diffs) / len(diffs) if comparable and diffs else None}
    return {"diagnostic_version": VERSION, "mode": mode, "interpretation": INTERPRETATION,
            "variants": metrics, "paired_competing_contrasts": contrasts,
            "model_provenance": provenance, "row_count": len(rows),
            "failed_rows": sum(r["status"] == "failed" for r in rows)}


def run_diagnostic(output: str | Path, *, seed: int = 42, repetitions: int = 1,
                   mode: str = "fake", model_id: str | None = None,
                   cloud_disabled_confirmed: bool = False, license_confirmed: bool = False,
                   timeout: float = 60.0) -> dict:
    plan = make_plan(seed, repetitions)
    if mode == "fake":
        if model_id is not None or cloud_disabled_confirmed or license_confirmed or timeout != 60.0:
            raise ValueError("model options require explicit Ollama mode")
        factory = DiagnosticFake
    elif mode == "ollama":
        if license_confirmed is not True:
            raise ValueError("confirm a license-reviewed installed model")
        def factory(variant):
            return DiagnosticOllama(model_id, cloud_disabled_confirmed, timeout, variant=variant)
    else:
        raise ValueError("unknown diagnostic mode")
    adapter = factory("original")
    directory = Path(output)
    directory.mkdir(mode=0o700, exist_ok=False)
    run_id = str(uuid4())
    # v1 session IDs include case, repetition, arm; separate derived run IDs
    # avoid collisions across variants while preserving the v1 history contract.
    run_ids = {v: str(uuid5(UUID(run_id), v)) for v in VARIANTS}
    plan.update({"run_id": run_id, "variant_run_ids": run_ids, "mode": mode,
                 "model_id": adapter.model_id, "model_backed": adapter.model_backed,
                 "python_version": platform.python_version(), "sqlite_version": sqlite3.sqlite_version,
                 "adapter_configuration": None if mode == "fake" else {
                     "host": "127.0.0.1", "port": 11434, "socket_timeout_seconds": timeout,
                     "cloud_disabled_confirmed": True, "local_model_license_confirmed": True,
                     "temperature": 0, "num_predict": 128, "num_ctx": 8192,
                     "stream": False, "think": False}})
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
                current = factory(item["variant"])
                row = _trial(store, run_ids[item["variant"]], {**item, "seed": seed},
                             cases[item["case_id"]], current)
                row.update({"diagnostic_version": VERSION, "variant_run_id": run_ids[item["variant"]],
                            "presented_request": current.presentation.get("presented_request"),
                            "wire_request_sha256": current.presentation.get("wire_request_sha256")})
                stream.write(_json(row) + "\n")
                stream.flush()
                rows.append(row)
        after = adapter.server_version() if mode == "ollama" else None
        summary = summarize(rows, mode=mode, version_before=before, version_after=after)
        _write(directory / "summary.json", summary)
        manifest["status"] = ("completed_with_failures" if summary["failed_rows"] else
                              "completed" if summary["model_provenance"]["paired_comparison_permitted"]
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
    parser = argparse.ArgumentParser(description="Known-case coaching relevance diagnostic")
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
        summary = run_diagnostic(**vars(args))
    except KeyboardInterrupt:
        print("Diagnostic interrupted; inspect any local manifest.", file=sys.stderr)
        return 130
    except (ValueError, OSError) as exc:
        print(f"Diagnostic stopped ({type(exc).__name__}); inspect input, output and daemon.", file=sys.stderr)
        return 1
    print(f"{summary['mode']} relevance diagnostic: {summary['row_count']} rows, "
          f"{summary['failed_rows']} failures. Inspect {args.output / 'summary.json'}.")
    print(INTERPRETATION)
    return int(bool(summary["failed_rows"] or not summary["model_provenance"]["paired_comparison_permitted"]))


if __name__ == "__main__":
    raise SystemExit(main())
