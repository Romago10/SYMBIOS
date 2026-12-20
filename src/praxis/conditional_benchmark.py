"""COND-01: compare displaying confirmed applicability cards vs rules alone.

New authored synthetic probes only. No production policy change or scoring SQL.
The exact same training events exist in all four variants; cards are projected
only for rules the unchanged policy already authorizes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import sqlite3
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from praxis.conditional_cases import CARDS, CASES, CATALOG_VERSION, CARD_VERSION, Case
from praxis.selector_benchmark import (_ObservedOllama, _ProjectionGuard, _Transcript,
    _empty_audit, _json, _ratio, _stamp, _write, summarize as v1_summary)
from praxis.selector_cases import BASE_CODES
from symbios.model import ModelAdapterError, _MAX_HTTP_REQUEST, _SYSTEM
from symbios.policy import (AdapterRequest, AdaptivePolicy, FakeModel, MAX_REQUEST_BYTES,
                           PolicyError, available_rules)
from symbios.store import EventStore

VERSION = "conditional-benchmark-v1"
VARIANTS = ("plain", "plain-reversed", "conditional", "conditional-reversed")
INTERPRETATION = ("New authored synthetic contrast probes; owner-review attestation does not establish "
                  "external label validation, human learning, or generalizable model performance.")


def factors(variant: str) -> tuple[bool, bool]:
    if variant not in VARIANTS:
        raise ValueError("unknown conditional variant")
    return variant.startswith("conditional"), variant.endswith("reversed")


def make_plan(seed: int = 42, repetitions: int = 1) -> dict:
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("invalid seed")
    if type(repetitions) is not int or not 1 <= repetitions <= 10:
        raise ValueError("repetitions must be 1 through 10")
    definition = {"catalog_version": CATALOG_VERSION, "card_version": CARD_VERSION,
                  "cards": {r: c.payload() for r, c in CARDS.items()},
                  "cases": [c.frozen() for c in CASES],
                  "vocabulary": [{"id": r, "guidance": g} for r, g in available_rules()],
                  "system_instruction": _SYSTEM,
                  "variants": {v: dict(zip(("show_confirmed_cards", "reverse_display"), factors(v)))
                               for v in VARIANTS}}
    schedule = []
    for rep in range(repetitions):
        rng = random.Random(seed + rep)
        blocks = []
        for control in (False, True):
            cases = [c.id for c in CASES if (c.group == "control") == control]
            rng.shuffle(cases)
            for i, case_id in enumerate(cases):
                offset = (seed + rep + i) % 4
                blocks.append((case_id, VARIANTS[offset:] + VARIANTS[:offset]))
        rng.shuffle(blocks)
        for case_id, variants in blocks:
            for variant in variants:
                schedule.append({"case_id": case_id, "variant": variant, "repetition": rep + 1,
                                 "order": len(schedule) + 1, "arm": "adaptive"})
    return {**definition, "benchmark_version": VERSION, "seed": seed, "repetitions": repetitions,
            "definition_sha256": hashlib.sha256(_json(definition).encode()).hexdigest(),
            "schedule": schedule, "interpretation": INTERPRETATION}


def _prepare(transcript: _Transcript, case: Case) -> dict:
    training = case.task("training").presented_payload()
    probe = case.task("probe").presented_payload()
    tid = training["task_id"]
    presented = transcript.append("task_presented", training, task_id=tid)
    for rule, status in case.context:
        if status not in ("confirmed", "proposed", "revoked"):
            raise ValueError("unknown synthetic context status")
        fact = {"scope": "session", "fact": rule, "applicability": CARDS[rule].payload()}
        pid = transcript.append("correction", {**fact, "source": CATALOG_VERSION, "status": "proposed"},
                                task_id=tid, actor="human", refs=(presented,))
        if status == "proposed":
            continue
        cid = transcript.append("context_confirmed", {**fact, "correction_event_id": pid,
                              "confirming_actor": "human"}, task_id=tid, actor="human", refs=(pid,))
        if status == "revoked":
            transcript.append("context_revoked", {"confirmed_event_id": cid,
                              "reason": "synthetic prespecified revocation"}, task_id=tid,
                              actor="human", refs=(cid,))
    transcript.append("task_presented", probe, task_id=probe["task_id"])
    return probe


def verified_cards(rules: tuple[str, ...], history: tuple[dict, ...], sid: str,
                   training_id: str) -> tuple[dict, dict]:
    """Verify card content only *after* policy projection; never authorize IDs here.

    Accept exactly one linked, matching, scripted human training confirmation per
    permitted code. Check v1 scope, origin, source, version and revocation. The
    explicit catalog is a content allowlist, not a user-text interpretation engine.
    """
    by_id = {e["event_id"]: e for e in history}
    if len(by_id) != len(history) or any(e["session_id"] != sid or e["condition"] != "ai_only"
                                       for e in history):
        raise ModelAdapterError("invalid synthetic card history")
    origins = [e for e in history if e["event_type"] == "task_presented"
               and e["task_id"] == training_id and e["payload"].get("split") == "training"]
    if len(origins) != 1:
        raise ModelAdapterError("missing unique training origin")
    origin = origins[0]
    probes = [e for e in history if e["event_type"] == "task_presented"
              and e["payload"].get("split") == "probe"
              and e["payload"].get("pair_id") == origin["payload"].get("pair_id")]
    if len(probes) != 1 or probes[0]["seq"] <= origin["seq"]:
        raise ModelAdapterError("missing unique later probe")
    probe_seq = probes[0]["seq"]
    revoked = {e["payload"]["confirmed_event_id"] for e in history if e["event_type"] == "context_revoked"}
    cards, evidence = {}, {}
    for rule in rules:
        matches = [e for e in history if e["event_type"] == "context_confirmed"
                   and e["payload"].get("fact") == rule and e["event_id"] not in revoked]
        if len(matches) != 1 or rule not in CARDS:
            raise ModelAdapterError("missing or ambiguous confirmed applicability")
        conf = matches[0]
        p = conf["payload"]
        proposal = by_id.get(p.get("correction_event_id"))
        q = proposal["payload"] if proposal else {}
        card = CARDS[rule].payload()
        if (conf["task_id"] != training_id or conf["actor"] != "human" or
                p.get("confirming_actor") != "human" or p.get("scope") != "session" or
                p.get("applicability") != card or proposal is None or
                proposal["event_type"] != "correction" or proposal["actor"] != "human" or
                proposal["task_id"] != training_id or not origin["seq"] < proposal["seq"] < conf["seq"] < probe_seq or
                origin["event_id"] not in proposal["evidence_ids"] or
                proposal["event_id"] not in conf["evidence_ids"] or q.get("scope") != "session" or
                q.get("fact") != rule or q.get("status") != "proposed" or
                q.get("source") != CATALOG_VERSION or q.get("applicability") != card):
            raise ModelAdapterError("applicability confirmation does not match authorized training proposal")
        cards[rule] = p["applicability"]
        evidence[rule] = {"proposal_event_id": proposal["event_id"], "confirmation_event_id": conf["event_id"]}
    return cards, evidence


def present(request: dict, cards: dict, variant: str) -> dict:
    show, reverse = factors(variant)
    visible = json.loads(_json(request))  # detached; insertion ordering irrelevant until wire encoding
    allowed = [entry["id"] for entry in visible["confirmed_rules"]]
    if set(allowed) != set(cards) or len(allowed) != len(cards):
        raise ModelAdapterError("card set must equal policy-authorized rule set")
    for entry in visible["confirmed_rules"]:
        if set(entry) != {"id", "guidance"} or cards[entry["id"]] != CARDS[entry["id"]].payload():
            raise ModelAdapterError("invalid known card projection")
        if show:
            entry["applicability"] = cards[entry["id"]]
    if reverse:
        visible["confirmed_rules"].reverse()
    if len(_json(visible).encode()) > MAX_REQUEST_BYTES:
        raise ModelAdapterError("applicability exceeds request budget")
    return visible


@dataclass(frozen=True, slots=True)
class CardOllama(_ObservedOllama):
    variant: str = "plain"
    history: tuple[dict, ...] = ()
    sid: str = ""
    training_id: str = ""
    presentation: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def select(self, request: AdapterRequest) -> dict:
        cards, evidence = verified_cards(request.confirmed_rules, self.history, self.sid, self.training_id)
        self.presentation.update({"request": request.as_payload(), "cards": cards, "evidence": evidence})
        return super(CardOllama, self).select(request)

    def _exchange(self, method: str, path: str, body: bytes | None, limit: int, deadline: float) -> dict:
        if (method, path) == ("POST", "/api/chat"):
            if body is None or "request" not in self.presentation:
                raise ModelAdapterError("no validated card projection")
            payload = json.loads(body)
            messages = payload["messages"]
            original = json.loads(messages[1]["content"])
            if (len(messages) != 2 or messages[0]["role"] != "system" or
                    messages[1]["role"] != "user" or not messages[0]["content"].startswith(_SYSTEM)
                    or original != self.presentation["request"]):
                raise ModelAdapterError("unexpected base adapter projection")
            visible = present(original, self.presentation["cards"], self.variant)
            # Retain original user JSON key order and card field order. No other
            # request component is changed, particularly the enum and system text.
            if visible != original:
                original["confirmed_rules"] = visible["confirmed_rules"]
                # Match base rule key ordering independent of card serialization.
                original["confirmed_rules"] = [dict(id=e["id"], guidance=e["guidance"],
                    **({"applicability": e["applicability"]} if "applicability" in e else {}))
                    for e in original["confirmed_rules"]]
                messages[1]["content"] = json.dumps(original, ensure_ascii=False, allow_nan=False,
                                                     separators=(",", ":"))
            outgoing = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                  separators=(",", ":")).encode()
            if len(outgoing) > _MAX_HTTP_REQUEST:
                raise ModelAdapterError("card wire payload exceeds adapter budget")
            self.presentation.update({"presented_request": visible,
                  "wire_request_sha256": hashlib.sha256(outgoing).hexdigest()})
            body = outgoing
        return _ObservedOllama._exchange(self, method, path, body, limit, deadline)


class CardFake(FakeModel):
    """First-visible-rule fixture, intentionally ignores conditional content."""
    def __init__(self, variant: str, history: tuple[dict, ...], sid: str, training_id: str):
        self.variant, self.history, self.sid, self.training_id = variant, history, sid, training_id
        self.presentation = {}

    def select(self, request: AdapterRequest) -> dict:
        cards, evidence = verified_cards(request.confirmed_rules, self.history, self.sid, self.training_id)
        visible = present(request.as_payload(), cards, self.variant)
        self.presentation.update({"presented_request": visible, "evidence": evidence})
        return super().select(replace(request, confirmed_rules=tuple(r["id"] for r in visible["confirmed_rules"])))


def _trial(store: EventStore, run_id: str, item: dict, case: Case, factory, initial) -> dict:
    sid = str(uuid5(UUID(run_id), f"{case.id}:{item['repetition']}:{item['variant']}"))
    t = _Transcript(store, sid)
    t.append("session_started", {"configuration": {"participant_id": "synthetic-conditional-fixture",
        "seed": item["seed"], "task_set_version": CATALOG_VERSION, "condition_assignment": "ai_only",
        "data_mode": "synthetic", "consent_status": "not_applicable_synthetic", "benchmark_version": VERSION,
        "card_version": CARD_VERSION, "variant": item["variant"], "case_id": case.id,
        "repetition": item["repetition"], "run_id": run_id, "policy_version": AdaptivePolicy.version,
        "model_id": initial.model_id, "model_backed": initial.model_backed}})
    probe = _prepare(t, case)
    history = tuple(store.replay(sid))
    adapter = factory(item["variant"], history, sid, case.task("training").task_id)
    target = case.task("probe")
    guard = _ProjectionGuard(adapter, AdapterRequest(target.prompt, target.schema, target.columns,
        target.ordered, target.concept, (), case.rules, case.requested))
    selected = None
    failure = None
    started = time.monotonic()
    try:
        selected = AdaptivePolicy(guard).assist(probe, history=history, session_id=sid,
                    condition="ai_only", phase="transfer", requested=case.requested)
        if selected is None or guard.calls != int(case.requested):
            raise PolicyError("unexpected selector invocation")
        if case.requested and (not selected.requested or selected.model_id != adapter.model_id or
                               selected.model_backed is not adapter.model_backed):
            raise PolicyError("invalid selection provenance")
        if not case.requested and (selected.requested or selected.code != "wait" or
                                   selected.model_id is not None or selected.model_backed):
            raise PolicyError("invalid policy gate")
    except PolicyError:
        failure = ("projection_mismatch" if guard.projection_mismatch else
                   "adapter_failure" if guard.adapter_failed else "policy_rejected")
        selected = None
    elapsed = (time.monotonic() - started) * 1000 if guard.calls else None
    aid = None
    if selected is not None:
        fields = selected.event_fields()
        aid = t.append("assistance", fields["payload"], task_id=target.task_id, actor="ai",
                       refs=fields["evidence_ids"], policy_version=fields["policy_version"], model_id=fields["model_id"])
    t.append("session_ended", {"status": "completed" if selected else "incomplete",
                              "reason": failure or "conditional_case_completed"})
    permitted = (*BASE_CODES, *case.rules) if case.requested else ("wait",)
    eligible = set(case.preferred).intersection(permitted)
    if case.requested and not eligible:
        raise ValueError("frozen label not available")
    code = selected.code if selected else None
    observed = code is not None and case.requested
    audit = dict(adapter.audit) if isinstance(adapter, _ObservedOllama) else _empty_audit()
    return {**item, "session_id": sid, "contrast_group": case.group, "policy_version": AdaptivePolicy.version,
            "status": "failed" if failure else "observed" if case.requested else "policy_gate",
            "requested": case.requested, "selector_calls": guard.calls, "request": guard.request,
            "presented_request": adapter.presentation.get("presented_request"),
            "card_evidence": adapter.presentation.get("evidence"),
            "wire_request_sha256": adapter.presentation.get("wire_request_sha256"),
            "permitted_codes": list(permitted), "preferred_available": bool(eligible) if case.requested else None,
            "preferred_match": code in eligible if observed else None, "fallback_match": None,
            "appropriate": code in eligible if observed else None, "abstained": code == "wait" if observed else None,
            "unwanted_wait": code == "wait" and "wait" not in eligible if observed else None,
            "selection_code": code, "selected_type": selected.type if selected else None,
            "assigned_model_id": adapter.model_id, "assigned_model_backed": adapter.model_backed,
            "observed_model_id": selected.model_id if selected else None,
            "observed_model_backed": selected.model_backed if selected else None,
            "failure_reason": failure, "assistance_event_id": aid, "selector_elapsed_ms": elapsed, **audit}


def summarize(rows: list[dict], *, mode: str, version_before: str | None = None,
              version_after: str | None = None) -> dict:
    provenance = v1_summary(rows, mode=mode, version_before=version_before,
                            version_after=version_after)["model_provenance"]
    comparable = provenance["paired_comparison_permitted"]
    metrics = {}
    for variant in VARIANTS:
        group = [r for r in rows if r["variant"] == variant]
        probes = [r for r in group if r["contrast_group"] != "control"]
        controls = [r for r in group if r["contrast_group"] == "control" and r["requested"]]
        def preferred(records):
            seen = [r for r in records if type(r["preferred_match"]) is bool]
            return {**_ratio(sum(r["preferred_match"] for r in seen), len(seen)),
                    "scheduled": len(records), "missing": len(records)-len(seen)}
        pairs = {}
        for r in probes:
            pairs.setdefault((r["contrast_group"], r["repetition"]), []).append(r)
        observed_pairs = [pair for pair in pairs.values() if len(pair) == 2 and
                          all(type(r["preferred_match"]) is bool for r in pair)]
        # Both opposite obstacles must select one of their separately authored preferred codes.
        metrics[variant] = {"probe_preferred": preferred(probes), "control_preferred": preferred(controls),
            "both_obstacles_preferred": {**_ratio(sum(all(r["preferred_match"] for r in pair)
                     for pair in observed_pairs), len(observed_pairs)),
                     "scheduled": len(pairs), "missing": len(pairs)-len(observed_pairs)},
            "policy_gates": sum(r["status"] == "policy_gate" for r in group),
            "failures": sum(r["status"] == "failed" for r in group),
            "chat_exchange_attempts": sum(r["chat_exchange_attempts"] for r in group)}
    pairs = {}
    for r in rows:
        if r["contrast_group"] != "control":
            pairs.setdefault((r["case_id"], r["repetition"]), {})[r["variant"]] = r
    contrasts = {}
    for name, a, b in (("cards_at_original_order", "plain", "conditional"),
                       ("cards_at_reversed_order", "plain-reversed", "conditional-reversed"),
                       ("order_without_cards", "plain", "plain-reversed"),
                       ("order_with_cards", "conditional", "conditional-reversed")):
        diffs = []
        for p in pairs.values():
            old, new = p.get(a, {}).get("preferred_match"), p.get(b, {}).get("preferred_match")
            if type(old) is bool and type(new) is bool:
                diffs.append(int(new)-int(old))
        contrasts[name] = {"matched_observed": len(diffs), "missing": len(pairs)-len(diffs),
                           "improved": diffs.count(1) if comparable else None,
                           "worsened": diffs.count(-1) if comparable else None,
                           "unchanged": diffs.count(0) if comparable else None,
                           "difference": sum(diffs)/len(diffs) if comparable and diffs else None}
    return {"benchmark_version": VERSION, "mode": mode, "interpretation": INTERPRETATION,
            "variants": metrics, "paired_probe_contrasts": contrasts, "model_provenance": provenance,
            "row_count": len(rows), "failed_rows": sum(r["status"] == "failed" for r in rows)}


def run_benchmark(output: str | Path, *, seed: int = 42, repetitions: int = 1,
                  mode: str = "fake", model_id: str | None = None, cloud_disabled_confirmed: bool = False,
                  license_confirmed: bool = False, catalog_reviewed: bool = False, timeout: float = 60.0) -> dict:
    plan = make_plan(seed, repetitions)
    if mode == "fake":
        if model_id is not None or cloud_disabled_confirmed or license_confirmed or catalog_reviewed or timeout != 60.0:
            raise ValueError("model/review options require explicit Ollama mode")
        initial, factory = FakeModel(), CardFake
    elif mode == "ollama":
        if license_confirmed is not True or catalog_reviewed is not True:
            raise ValueError("confirm local model license and review frozen cards/case labels")
        initial = _ObservedOllama(model_id, cloud_disabled_confirmed, timeout)
        def factory(variant, history, sid, training_id):
            return CardOllama(model_id, cloud_disabled_confirmed, timeout, variant=variant,
                              history=history, sid=sid, training_id=training_id)
    else:
        raise ValueError("unknown benchmark mode")
    directory = Path(output)
    directory.mkdir(mode=0o700, exist_ok=False)
    run_id = str(uuid4())
    plan.update({"run_id": run_id, "mode": mode, "model_id": initial.model_id,
                 "model_backed": initial.model_backed, "catalog_reviewed_by_operator": catalog_reviewed,
                 "python_version": platform.python_version(), "sqlite_version": sqlite3.sqlite_version,
                 "adapter_configuration": None if mode == "fake" else {
                     "host": "127.0.0.1", "port": 11434, "socket_timeout_seconds": timeout,
                     "cloud_disabled_confirmed": True, "local_model_license_confirmed": True,
                     "temperature": 0, "num_predict": 128, "num_ctx": 8192, "stream": False, "think": False}})
    manifest = {"run_id": run_id, "status": "running", "created_utc": _stamp(),
                "planned_rows": len(plan["schedule"]), "mode": mode}
    _write(directory/"manifest.json", manifest)
    rows = []
    try:
        _write(directory/"plan.json", plan)
        before = initial.server_version() if mode == "ollama" else None
        cases = {c.id: c for c in CASES}
        with EventStore(directory/"events.sqlite") as store, (directory/"trials.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
            for item in plan["schedule"]:
                row = _trial(store, run_id, {**item, "seed": seed}, cases[item["case_id"]], factory, initial)
                stream.write(_json(row)+"\n")
                stream.flush()
                rows.append(row)
        after = initial.server_version() if mode == "ollama" else None
        summary = summarize(rows, mode=mode, version_before=before, version_after=after)
        _write(directory/"summary.json", summary)
        manifest["status"] = ("completed_with_failures" if summary["failed_rows"] else "completed" if
            summary["model_provenance"]["paired_comparison_permitted"] else "completed_unverified_provenance")
    except (Exception, KeyboardInterrupt):
        manifest["status"] = "incomplete"
        raise
    finally:
        manifest["recorded_rows"] = len(rows)
        manifest["artifacts"] = {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
                                 for p in directory.iterdir() if p.is_file() and p.name in
                                 ("plan.json", "events.sqlite", "trials.jsonl", "summary.json")}
        stage = directory/".manifest-next"
        _write(stage, manifest)
        stage.replace(directory/"manifest.json")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="New synthetic conditional coaching card benchmark")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--mode", choices=("fake", "ollama"), default="fake")
    parser.add_argument("--model", dest="model_id")
    parser.add_argument("--confirm-cloud-disabled", dest="cloud_disabled_confirmed", action="store_true")
    parser.add_argument("--confirm-local-model-license", dest="license_confirmed", action="store_true")
    parser.add_argument("--confirm-catalog-reviewed", dest="catalog_reviewed", action="store_true")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)
    try:
        summary = run_benchmark(**vars(args))
    except KeyboardInterrupt:
        print("Benchmark interrupted; preserve manifest and partial rows.", file=sys.stderr)
        return 130
    except (ValueError, OSError) as exc:
        print(f"Benchmark stopped ({type(exc).__name__}); inspect review flags, output and daemon.", file=sys.stderr)
        return 1
    print(f"{summary['mode']} conditional benchmark: {summary['row_count']} rows, {summary['failed_rows']} failures. Inspect {args.output/'summary.json'}.")
    print(INTERPRETATION)
    return int(bool(summary["failed_rows"] or not summary["model_provenance"]["paired_comparison_permitted"]))


if __name__ == "__main__":
    raise SystemExit(main())
