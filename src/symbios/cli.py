"""Offline SYMBIOS/PRAXIS synthetic demo and auditable export bundle.

Run from a checkout with PYTHONPATH=src, or an installed package:
    python -m symbios.cli demo --seed 42 --output data/demo-42

No participant input, model inference, browser server or network access. A new
output directory is mandatory; existing runs are never overwritten.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import platform
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from praxis.metrics import build_report
from praxis.runner import run_matched
from .store import EventStore

CLI_VERSION = "offline-demo-v1"
_ARTIFACTS = ("events.sqlite", "events.jsonl", "metrics.json", "metrics.csv", "report.html")
_METRICS = ("accuracy", "prompt_use", "calibration", "error_recovery", "attempt_elapsed", "scorer_elapsed")
_COUNT_FIELDS = ("eligible", "observed", "missing", "excluded", "denominator", "numerator")
_CSV_FIELDS = (
    "run_id", "session_id", "seed", "data_mode", "condition_assignment", "condition", "phase",
    "task_set_version", "protocol_version", "script_version", "assigned_policy_version",
    "active_policy_version", "assigned_model_id", "active_model_id", "scorer_version",
    "report_version", "metric", "unit", "value", *_COUNT_FIELDS,
    "missing_reasons", "exclusion_reasons",
)


def _json(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _write_new(path: Path, content: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def _manifest_replace(directory: Path, value: dict) -> None:
    # Own new private directory; atomically replace only our initial manifest.
    stage = directory / ".manifest.pending"
    _write_new(stage, _json(value))
    stage.replace(directory / "manifest.json")


def _artifact_info(directory: Path) -> dict:
    result = {}
    for name in _ARTIFACTS:
        p = directory / name
        if not p.is_file():
            continue
        digest = hashlib.sha256()
        size = 0
        with p.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
                size += len(chunk)
        result[name] = {"bytes": size, "sha256": digest.hexdigest()}
    return result


def _write_csv(path: Path, report: dict) -> None:
    """Tidy metric rows. CSV empty cells represent JSON null, never zero."""
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=_CSV_FIELDS)
        writer.writeheader()
        for session in report["sessions"]:
            config = session["configuration"]
            for group in session["groups"]:
                for name in _METRICS:
                    m = group[name]
                    row = {key: group[key] for key in (
                        "data_mode", "condition_assignment", "condition", "phase",
                        "task_set_version", "protocol_version", "script_version",
                        "assigned_policy_version", "active_policy_version",
                        "assigned_model_id", "active_model_id", "scorer_version",
                    )}
                    row.update({
                        "run_id": config["run_id"], "session_id": session["session_id"], "seed": config["seed"],
                        "report_version": report["report_version"], "metric": name, "unit": m["unit"],
                        "value": m["value"], **{k: m[k] for k in _COUNT_FIELDS},
                        "missing_reasons": json.dumps(m["missing_reasons"], sort_keys=True),
                        "exclusion_reasons": json.dumps(m["exclusion_reasons"], sort_keys=True),
                    })
                    writer.writerow(row)


def _h(value: object) -> str:
    return html.escape("Unavailable" if value is None else str(value), quote=True)


def _rate(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:.1%}"


def _number(value: float | None, decimals: int = 2) -> str:
    return "Unavailable" if value is None else f"{value:.{decimals}f}"


def _accuracy(group: dict) -> str:
    a = group["accuracy"]
    width = min(100, max(0, 100 * (a["value"] or 0)))
    return (
        f'<div class="accuracy"><strong>{_h(_rate(a["value"]))}</strong>'
        f'<div class="track" aria-hidden="true"><span style="width:{width:.4f}%"></span></div>'
        f'<small>{_h(a["numerator"] if a["numerator"] is not None else "—")}/{a["denominator"]} observed'
        f' · {a["missing"]} missing · {a["excluded"]} excluded</small></div>'
    )


def _metric_cell(m: dict, rate: bool = False) -> str:
    main = _rate(m["value"]) if rate else _number(m["value"])
    return (f'<strong>{_h(main)}</strong><small class="metric-detail">'
            f'{m["observed"]} observed · {m["missing"]} missing · {m["excluded"]} excluded</small>')


def _phase_table(groups: dict[str, dict], phase: str, title: str, description: str) -> str:
    a, b = groups["baseline"], groups["adaptive"]
    rows = [
        ("Accuracy", _accuracy(a), _accuracy(b)),
        ("Assistance events / completed tasks",
         f'<strong>{_h(a["prompt_use"]["numerator"])}/{a["prompt_use"]["denominator"]}</strong>'
         f'<small class="metric-detail">{a["prompt_use"]["missing"]} missing · {a["prompt_use"]["excluded"]} excluded tasks</small>',
         f'<strong>{_h(b["prompt_use"]["numerator"])}/{b["prompt_use"]["denominator"]}</strong>'
         f'<small class="metric-detail">{b["prompt_use"]["missing"]} missing · {b["prompt_use"]["excluded"]} excluded tasks</small>'),
        ("Calibration · Brier score (lower is better)", _metric_cell(a["calibration"]), _metric_cell(b["calibration"])),
    ]
    if phase == "training":
        rows.append(("Error recovery before further assistance", _metric_cell(a["error_recovery"], True),
                     _metric_cell(b["error_recovery"], True)))
    rows.append(("Mean scorer latency (ms)", _metric_cell(a["scorer_elapsed"]), _metric_cell(b["scorer_elapsed"])))
    rows.append(("Mean participant response time (ms)", _metric_cell(a["attempt_elapsed"]), _metric_cell(b["attempt_elapsed"])))
    body = "".join(f'<tr><th scope="row">{_h(label)}</th><td>{left}</td><td>{right}</td></tr>'
                   for label, left, right in rows)
    return (
        f'<section class="panel" aria-labelledby="{phase}-title"><h2 id="{phase}-title">{_h(title)}</h2>'
        f'<p class="muted">{_h(description)}</p><div class="table-wrap"><table>'
        f'<thead><tr><th scope="col">Measure</th><th scope="col">Fixed</th><th scope="col">Reciprocal</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div></section>'
    )


def _event_text(event: dict) -> str:
    p, kind = event["payload"], event["event_type"]
    if kind == "task_presented":
        return f'<p>{_h(p.get("prompt"))}</p><small>Schema: {_h("; ".join(p.get("schema", [])))}</small>'
    if kind == "prediction":
        return f'<p>{_h(p.get("target"))} · probability {_h(p.get("probability"))}</p>'
    if kind == "attempt":
        return (f'<p>Submission {_h(p.get("attempt_index"))}</p>'
                f'<pre>{_h(p.get("candidate"))}</pre>')
    if kind == "outcome":
        correct = p.get("correct")
        label, css = ("Correct", "ok") if correct is True else (
            ("Incorrect", "wrong") if correct is False else ("Unobserved", "unknown"))
        reason = f' · {_h(p.get("error_class"))}' if p.get("error_class") else ""
        return (f'<p><strong class="{css}">{label}</strong>{reason}</p>'
                f'<small>{_h(p.get("phase"))} · {_h(p.get("scorer_version"))} · '
                f'{_h(p.get("evidence", {}).get("source"))} · '
                f'complete: {_h(p.get("task_complete"))}</small>')
    if kind == "correction":
        return (f'<p>Proposed <code>{_h(p.get("fact"))}</code></p>'
                f'<small>Scope: {_h(p.get("scope"))} · source: {_h(p.get("source"))}</small>')
    if kind == "context_confirmed":
        return (f'<p>Confirmed <code>{_h(p.get("fact"))}</code></p>'
                f'<small>Scope: {_h(p.get("scope"))} · explicit scripted participant confirmation</small>')
    if kind == "context_revoked":
        return f'<p>{_h(p.get("reason"))}</p>'
    if kind == "assistance":
        return (f'<p><code>{_h(p.get("selection_code"))}</code> · level {_h(p.get("prompt_level"))}</p>'
                f'<p>{_h(p.get("text"))}</p><small>{_h(event.get("policy_version"))} · '
                f'{_h(event.get("model_id"))} · model backed: {_h(p.get("model_backed"))}</small>')
    if kind == "session_started":
        c = p["configuration"]
        return (f'<p>Seed {_h(c.get("seed"))} · {_h(c.get("data_mode"))} · '
                f'{_h(c.get("condition_assignment"))}</p><small>{_h(c.get("protocol_version"))}</small>')
    if kind == "session_ended":
        return f'<p>{_h(p.get("status"))}</p>'
    return f'<pre>{_h(json.dumps(p, ensure_ascii=False))}</pre>'


def _event_row(event: dict, lookup: dict[str, int]) -> str:
    labels = {"human": "Scripted participant", "ai": "Fake selector", "system": "System"}
    links = "".join(
        f'<a href="#event-{_h(ref)}">#{_h(lookup.get(ref, ref))}</a> '
        for ref in event["evidence_ids"]
    )
    refs = f'<small class="refs">Prior evidence: {links}</small>' if links else ""
    return (
        f'<li id="event-{_h(event["event_id"])}" class="event">'
        f'<div class="event-head"><span>#{_h(event["seq"])} · {_h(event["event_type"])}</span>'
        f'<small>{_h(labels.get(event["actor"], event["actor"]))}</small></div>'
        f'{_event_text(event)}{refs}</li>'
    )


def _timeline(session: dict, records: list[dict], lookup: dict[str, int]) -> str:
    assignment = session["configuration"]["condition_assignment"]
    label = "Fixed" if assignment == "baseline" else "Reciprocal"
    rows = "".join(_event_row(e, lookup) for e in records)
    return (f'<div class="timeline {assignment}"><h3>{label}</h3>'
            f'<ol class="event-list">{rows}</ol></div>')


def _render_html(report: dict, events: list[dict]) -> str:
    """Self-contained, escaped, script-free synthetic audit view."""
    if report["data_mode"] != "synthetic_only" or len(report["sessions"]) != 2:
        raise ValueError("demo report requires exactly two synthetic sessions")
    arms = {s["configuration"]["condition_assignment"]: s for s in report["sessions"]}
    if set(arms) != {"baseline", "adaptive"}:
        raise ValueError("demo report requires fixed and reciprocal arms")
    config = arms["baseline"]["configuration"]
    phase_groups = {
        phase: {arm: next(g for g in s["groups"] if g["phase"] == phase) for arm, s in arms.items()}
        for phase in ("training", "transfer")
    }
    tables = _phase_table(phase_groups["training"], "training", "Training performance",
                          "Scored attempts during training. Each retry counts as an attempt.")
    tables += _phase_table(phase_groups["transfer"], "transfer", "Independent transfer",
                           "Distinct held-out tasks in an unaided condition. Unobserved correctness is excluded from the observed denominator.")
    by_task: dict[tuple[str, str | None], list[dict]] = defaultdict(list)
    lookup = {e["event_id"]: e["seq"] for e in events}
    for e in events:
        by_task[(e["session_id"], e["task_id"])].append(e)
    task_rows = []
    for item in arms["baseline"]["task_plan"]:
        task_id, phase = item["task_id"], item["phase"]
        base_records = by_task[(arms["baseline"]["session_id"], task_id)]
        adaptive_records = by_task[(arms["adaptive"]["session_id"], task_id)]
        def codes(records):
            return [e["payload"].get("selection_code") for e in records if e["event_type"] == "assistance"]
        a, b = codes(base_records), codes(adaptive_records)
        task_rows.append((phase, task_id, base_records, adaptive_records, a, b))
    # Open the first divergent coaching trace, not a hand-picked performance claim.
    first = next((row[1] for row in task_rows if row[4] != row[5]), None)
    traces = []
    for phase, task_id, fixed, reciprocal, before, after in task_rows:
        labels = ("Fixed: " + ", ".join(before) if before else "Fixed: no assistance")
        labels += (" · Reciprocal: " + ", ".join(after) if after else " · Reciprocal: no assistance")
        opened = " open" if task_id == first else ""
        traces.append(
            f'<details{opened}><summary><span><strong>{_h(task_id)}</strong>'
            f'<small>{_h(phase.title())} · {_h(labels)}</small></span></summary>'
            f'<div class="timeline-grid">{_timeline(arms["baseline"], fixed, lookup)}'
            f'{_timeline(arms["adaptive"], reciprocal, lookup)}</div></details>'
        )
    boundary = (
        '<details><summary>Session start and end records</summary><div class="timeline-grid">'
        + "".join(_timeline(arms[arm], by_task[(arms[arm]["session_id"], None)], lookup)
                  for arm in ("baseline", "adaptive")) + '</div></details>'
    )
    def provenance(s: dict) -> str:
        c = s["configuration"]
        details = (("Session", s["session_id"]), ("Policy", c["policy_version"]),
                   ("Model adapter", c["model_id"]), ("Model backed", c["model_backed"]),
                   ("Runner", c["runner_version"]), ("Scorer", c["scorer_version"]),
                   ("Task set", c["task_set_version"]), ("Script", c["script_version"]),
                   ("Execution order", s["execution_order"]), ("Status", s["status"]))
        return "<dl>" + "".join(f"<dt>{_h(k)}</dt><dd>{_h(v)}</dd>" for k,v in details) + "</dl>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>SYMBIOS · PRAXIS synthetic experiment</title>
<style>
:root {{color-scheme:light; --bg:#f5f4f0; --surface:#fff; --ink:#182c36; --muted:#51616b; --line:#dce2df; --fixed:#516e91; --adaptive:#16766d; --accent:#0b655c}}
* {{box-sizing:border-box}} body {{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;line-height:1.5}}
main {{max-width:1150px;margin:0 auto;padding:40px 24px 64px}} h1,h2,h3,p {{margin:0 0 10px}} h1 {{font-size:clamp(1.9rem,5vw,3rem);letter-spacing:-.045em;line-height:1.1}} h2 {{font-size:1.25rem;letter-spacing:-.025em}} h3 {{font-size:1rem}}
a {{color:#095c54;text-decoration:underline;text-underline-offset:3px}} a:focus-visible,summary:focus-visible {{outline:3px solid #156b62;outline-offset:3px}} .mast {{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;flex-wrap:wrap}} .sub {{font-weight:650;color:var(--accent);font-size:.9rem}} .muted,small {{color:var(--muted)}} small {{display:block;font-size:.82rem}} .run-meta {{font-size:.9rem;color:var(--muted)}}
.notice {{margin:22px 0;padding:15px 18px;background:#fbf4df;border-left:4px solid #a3751a;border-radius:6px;font-size:.94rem}} .kpis {{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:22px 0}} .kpi,.panel {{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:18px}} .kpi strong {{font-size:1.65rem;display:block;letter-spacing:-.04em}} .kpi span {{font-size:.88rem;color:var(--muted)}}
.panel {{margin:18px 0;padding:22px}} .table-wrap {{overflow-x:auto}} table {{width:100%;border-collapse:collapse;text-align:left;table-layout:fixed}} th,td {{padding:12px 10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}} thead th {{color:var(--muted);font-size:.83rem;text-transform:uppercase;letter-spacing:.035em}} th:first-child {{width:38%}} tbody th {{font-weight:550;font-size:.91rem}} td strong {{font-variant-numeric:tabular-nums}} .accuracy strong {{font-size:1.2rem}} .track {{height:8px;background:#e6eae9;border-radius:8px;overflow:hidden;margin:7px 0}} .track span {{display:block;height:100%;background:var(--fixed)}} td:nth-child(3) .track span {{background:var(--adaptive)}} .metric-detail {{margin-top:4px}} table tr:last-child>* {{border-bottom:0}}
.trace-heading {{margin:34px 0 12px}} details {{background:var(--surface);border:1px solid var(--line);border-radius:10px;margin:10px 0;overflow:hidden}} summary {{padding:15px 18px;cursor:pointer;list-style-position:inside}} summary strong {{font-size:.95rem;overflow-wrap:anywhere}} summary small {{margin:4px 0 0 18px}} details[open]>summary {{border-bottom:1px solid var(--line);background:#f9fbf9}} .timeline-grid {{padding:16px;display:grid;grid-template-columns:1fr 1fr;gap:14px}} .timeline {{min-width:0}} .timeline h3 {{color:var(--fixed);border-bottom:2px solid var(--fixed);padding-bottom:6px}} .timeline.adaptive h3 {{color:var(--adaptive);border-color:var(--adaptive)}} .event-list {{list-style:none;padding:0;margin:0;display:grid;gap:7px}} .event {{border:1px solid var(--line);border-radius:8px;padding:11px;overflow-wrap:anywhere}} .event:target {{outline:2px solid var(--adaptive);background:#e9f5f2;scroll-margin-top:12px}} .event-head {{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:.79rem;font-weight:700;color:#405c70;margin-bottom:7px}} .event p {{font-size:.91rem;margin:6px 0}} pre,code {{font-family:ui-monospace,Consolas,monospace;font-size:.84rem}} pre {{margin:6px 0;background:#edf2f2;padding:8px;border-radius:5px;white-space:pre-wrap;overflow-wrap:anywhere}} .refs {{border-top:1px solid var(--line);padding-top:6px;margin-top:7px}} .ok {{color:#14684e}} .wrong {{color:#a03432}} .unknown {{color:#79560f}}
.prov {{display:grid;grid-template-columns:1fr 1fr;gap:18px}} dl {{display:grid;grid-template-columns:auto minmax(0,1fr);gap:7px 10px;margin:8px 0}} dt {{font-size:.83rem;color:var(--muted)}} dd {{margin:0;font-size:.86rem;overflow-wrap:anywhere}} .downloads {{display:flex;gap:13px;flex-wrap:wrap;margin-top:12px}} .downloads a {{padding:7px 10px;border:1px solid var(--line);border-radius:7px;background:#f8faf9;font-size:.87rem}}
@media(max-width:700px) {{main {{padding:22px 13px 40px}} .kpis {{grid-template-columns:1fr}} .timeline-grid,.prov {{grid-template-columns:1fr}} .panel {{padding:12px}} th,td {{padding:9px 5px}} table {{min-width:500px}}}} @media print {{body {{background:white}} details:not([open]) {{display:none}} .downloads {{display:none}} .panel {{break-inside:avoid}}}}
</style></head><body><main>
<header class="mast"><div><p class="sub">SYMBIOS / PRAXIS</p><h1>Paired coaching experiment</h1><p class="muted">Fixed assistance compared with confirmed-context adaptation.</p></div>
<div class="run-meta">Seed {_h(config["seed"])}<br>Protocol {_h(config["protocol_version"])}</div></header>
<div class="notice"><strong>Synthetic engineering run only.</strong> The learner and adapter are deterministic scripts. Training differences are deliberately constructed, not evidence of human learning, real model accuracy, or clinical effectiveness. No participant data or inference services are used.</div>
<div class="kpis"><div class="kpi"><strong>{len(events)}</strong><span>Committed events</span></div>
<div class="kpi"><strong>{len(arms)}</strong><span>Matched sessions</span></div>
<div class="kpi"><strong>{sum(g["planned_tasks"] for s in arms.values() for g in s["groups"])}</strong><span>Planned task presentations</span></div></div>
{tables}
<section aria-labelledby="trace-title"><div class="trace-heading"><h2 id="trace-title">Interaction evidence</h2><p class="muted">Expand a task to compare sequence-numbered attempts, verified results, explicit corrections and the selected coaching response. Prior evidence links jump to the referenced event.</p></div>
{''.join(traces)}{boundary}</section>
<section class="panel" aria-labelledby="prov-title"><h2 id="prov-title">Run provenance</h2><div class="prov"><div><h3>Fixed</h3>{provenance(arms["baseline"])}</div><div><h3>Reciprocal</h3>{provenance(arms["adaptive"])}</div></div>
<p class="muted">Run ID: <code>{_h(config["run_id"])}</code></p><p class="muted">Pre/post acquisition, actual retention and complementarity are not collected in this demo. Exact timestamps and scorer latency vary across runs.</p>
<div class="downloads"><a href="events.jsonl">Event JSONL</a><a href="events.sqlite">SQLite log</a><a href="metrics.json">Metrics JSON</a><a href="metrics.csv">Metrics CSV</a><a href="manifest.json">Run manifest</a></div></section>
</main></body></html>
"""


def create_demo(output: str | Path, *, seed: int = 42) -> dict:
    """Create a new six-file local demo bundle; preserve partial failures.

    Existing paths (including an existing empty directory) are refused. Its
    parent must exist, and output must be a location the caller may write to.
    """
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be a nonnegative 32-bit integer")
    directory = Path(output)
    directory.mkdir(mode=0o700, exist_ok=False)
    manifest = {
        "status": "running", "cli_version": CLI_VERSION, "data_mode": "synthetic",
        "seed": seed, "run_id": str(uuid4()),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(), "sqlite_version": sqlite3.sqlite_version,
        "interpretation": "Scripted synthetic engineering validation only; no human learning or real model capability claim.",
    }
    _write_new(directory / "manifest.json", _json(manifest))
    try:
        with EventStore(directory / "events.sqlite") as store:
            run = run_matched(store, seed=seed, run_id=manifest["run_id"])
            events = store.replay()
            with (directory / "events.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
                count = store.export_jsonl(stream)
            if count != len(events):
                raise RuntimeError("inconsistent JSONL export count")
        report = build_report(events)
        _write_new(directory / "metrics.json", _json(report))
        _write_csv(directory / "metrics.csv", report)
        _write_new(directory / "report.html", _render_html(report, events))
        if len(report["sessions"]) != 2 or any(s["status"] != "completed" for s in report["sessions"]):
            raise RuntimeError("demo sessions incomplete")
        manifest.update({"status": "completed", "event_count": count,
                         "session_ids": list(run.session_ids), "artifacts": _artifact_info(directory)})
        _manifest_replace(directory, manifest)
    except (Exception, KeyboardInterrupt) as exc:
        # Never delete or pretend to complete a partial run. If the disk itself
        # fails, the initial running manifest or absent final marker signals it.
        manifest.update({"status": "incomplete", "error_type": type(exc).__name__})
        try:
            manifest["artifacts"] = _artifact_info(directory)
            _manifest_replace(directory, manifest)
        except OSError:
            pass
        raise
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SYMBIOS / PRAXIS offline synthetic demo")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="run paired synthetic sessions and export a new demo bundle")
    demo.add_argument("--seed", type=int, default=42, help="nonnegative 32-bit schedule seed (default: 42)")
    demo.add_argument("--output", type=Path, required=True, help="new output directory; parent must exist")
    args = parser.parse_args(argv)
    try:
        manifest = create_demo(args.output, seed=args.seed)
    except FileExistsError:
        print("Output already exists; choose a new directory. Existing files were not overwritten.", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"Invalid demo input or report: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Demo interrupted; partial output, if any, was preserved.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Demo incomplete ({type(exc).__name__}); inspect any output manifest and retained files.", file=sys.stderr)
        return 1
    print(f"Synthetic demo complete: {manifest['event_count']} events; seed {manifest['seed']}.")
    print(f"Open {args.output / 'report.html'} in your browser.")
    print("Scripted engineering validation only, not evidence of human learning.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
