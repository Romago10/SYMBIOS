# REV-01 — Merged prototype verification

**Date:** 2026-12-19  
**Reviewed tree:** `7b77b782756b5cf38b4fe34d2d30b599945e4f8d` (main after PR #17 and #18)  
**Scope:** implementation-team technical verification, not an external independent or security review. Owner review remains open. No human data, live Ollama inference, hosted execution, or additional spending.

## Decision summary

The synthetic demo is ready for an engineering walkthrough. The existing artifact is not a human experiment or a real-model experiment. The local Ollama selector is implemented but is not wired into the scripted demo. Before a real-model comparison, resolve the model-provenance gap in #19 and approve the separate benchmark design in #21. Before any human collection, separately approve and implement the pilot gates in [the protocol](../experiments/protocol.md) and ADR-011. No collection is authorized by this document.

### What was checked

| Boundary | Evidence from this review | Remaining limitation |
|---|---|---|
| Policy input/leakage | Captured all eight actual fake-selector requests during a complete matched run; compared the five public task fields against committed presentation, inspected the allowlisted attempt summary, confirmed only adaptive obtained a task-scoped explicitly confirmed rule and linked prior evidence. No probe invoked the fake selector. Existing policy tests exercise revocation, cross-session and held-out taint. | Actor labels are not authentication; caller must control projection and consent. In-process code is not a sandbox against arbitrary Python. The model never sees scorer keys, raw learner SQL or outcome records in this tested path. |
| Scorer isolation | Attempted ATTACH of the existing synthetic event store, direct read of the events table, schema inspection and write against scorer; all returned false and event replay stayed identical. Existing task tests cover limits/typed comparison. | This is not a comprehensive SQLite adversarial audit. Do not expose arbitrary file/DB paths to model code. |
| Reproducibility | Seeds 0, 1, 42 and 43, each run twice; 148 events each run; matched plans, semantic task outputs, phase-specific accuracy and reversed order by seed parity verified. Across those eight runs, training correct attempts were 4/12 versus 6/12, probe correctness was 4/5 observed with one missing in both arms, and acquisition/retention were unavailable. | These numbers are forced by the fixture, not estimates of learning. UUIDs, timestamps, scorer latency and artifact bytes vary legitimately. Six pairs are a starter battery, not validated difficulty equivalence. |
| Exports and privacy | Fresh six-file bundle manifest matched all companion hashes; read-only SQLite replay exactly matched JSONL and report; no socket connections allowed in tests. Replaying synthetic events with a non-synthetic-mode label was rejected by report generation. Malformed HTML content and local links are covered by CLI tests. | Output directories are local but not encrypted or a secure privacy sandbox. HTML/JSONL contain submissions and context evidence. Do not collect genuine participant input or share bundles with sensitive contents. File permissions differ by OS and are not a consent mechanism. |
| Failure handling | Injected fake-selector error mid-training; one call, no assistance event, incomplete session/manifest, no successful report, preserved SQLite; no second arm or fallback. Existing tests cover scoring censoring, missing outcomes and ineligible probes. | A real daemon's timeouts/errors have only been mocked; live operation and hardware/runtime bounds have not been verified. |
| Provenance | The normal synthetic runner consistently records fake, non-inference identity. | **#19, blocker for real-model evaluation:** inconsistent event-level model-backed flag is not currently checked by the metric reducer; see reproduction below. |
| Artifact integrity | Fresh bundle digest verified; read-only SQL inspection preserved bytes. | **#20:** opening the current-schema file through the writable EventStore changes the database SHA-256 even without appending events. Use a read-only SQLite URI or inspect a copy until fixed. |

## Reproduced findings

### P0 — Conflicting model-backed provenance (#19)

Starting with the actual seed-42 run, flip a single assistance payload's `model_backed` from false to true, leaving its assigned fake model ID intact. Reappend the otherwise unchanged synthetic events through the real store validator, then build the report. Both tested runtimes reported `configuration.model_backed=False`, assistance flag true, affected session status `completed`, training exclusions 0. The report currently checks policy and (non-wait) model ID, but not this event-level flag. Store validation cannot know whether inference occurred.

This fixture is fabricated solely to test the reporting guard. No mismatch was observed in the normal demo. The regression intentionally expects failure until the owning metrics PR implements the exclusion/provenance rules, including the distinction between a model-selected wait and a no-inference wait.

### P1 — Current-schema reopen changes database digest (#20)

Generate a complete bundle and verify the manifest's `events.sqlite` digest. Open the database using `EventStore(path)`, replay all 148 events and close without appending. Both tested runtimes changed the byte-level SHA-256; records remained replayable. Constructor writes `PRAGMA user_version` even when already current. With a read-only SQLite URI the digest stayed intact. This is not evidence of tampering, event loss, or a broken original manifest. The second expected-failure regression should pass after the owning storage issue is fixed.

## What the experimental comparison really measures

The original demo deliberately scripts correct/incorrect SQL retries conditional on the selected coaching code. It confirms a proposal before coaching, compares the same task and fixture across arms, and runs identical independent probes. A transfer difference cannot emerge in these scripts by design; even the training difference is predetermined. This demonstrates engineering functionality, not a causal estimate. The fake selector cannot evaluate relevance like a live model.

Task-scoped corrections affect subsequent support on that task only. Neither task scope nor a seeded schedule demonstrates generalization. A real-model selector benchmark should separately examine session-scoped, confirmed training principles and novel public prompts in AI-only replay. Fixed-policy exclusion of adaptive codes is a design property, not evidence of superior model intelligence. Use cases with multiple competing permitted codes, no relevant rule, unconfirmed and revoked rules; score independently defined acceptable choices where eligible. Different model, temperature, context budget, model digest, prior messages, or task set would invalidate a matched comparison. Preserve missing/failing calls; a timeout is not a wrong human response.

Counterbalancing order by parity works for fresh synthetic sessions. For a human self-pilot, having the same participant solve the same items twice is confounded by practice and memory; resetting the AI does not reset human learning. New matched forms, predeclared condition sequence, prior competence, order and period records, interference between related concepts, transfer items that differ in surface context, and delayed retention with actual timestamps are needed. A single adult pilot is feasibility feedback only; avoid clinical or population claims and do not use these materials as a validated instrument.

## Actual local checks

From a complete materialized review checkout, plus the new integration test module:

```sh
for p in python /usr/bin/python3; do
  for n in tasks policy runner metrics cli model integration; do
    PYTHONPATH=src "$p" -m unittest discover -s tests -p "test_${n}.py" -q || exit
  done
  PYTHONPATH=src "$p" -c 'import sqlite3, praxis, symbios; print(sqlite3.sqlite_version)'
done
python -m compileall -q src tests
```

| Suite | Methods per runtime |
|---|---:|
| Tasks | 22 |
| Policy | 26 |
| Runner | 8 |
| Metrics | 18 |
| CLI | 9 |
| Model | 14 |
| Integration | 7 (5 passed, 2 expected failures) |
| Total | 104 (102 passed, 2 expected failures) |

Both CPython 3.12.16 / SQLite 3.55.0 and CPython 3.13.5 / SQLite 3.46.1 returned success with the documented expected failures. Separate reproductions confirmed the precise failure conditions on both runtimes. Compile and import checks passed. The legacy pytest-only storage suite was not rerun because pytest was unavailable; Python 3.11, Windows, actual browser visual rendering and live Ollama were not checked in this environment. There was no locally available Ollama executable. This run is not an independent third-party audit; the owner or a separate reviewer should inspect the two findings and research plan.

## Next gates and backlog

1. [PROV-01 (#19)](https://github.com/Romago10/SYMBIOS/issues/19): reject inconsistent event/session model provenance, including wait semantics. Resolve before live comparisons.
2. [STORE-02 (#20)](https://github.com/Romago10/SYMBIOS/issues/20): preserve current-schema file checksum on no-change reopen. Read-only workaround available.
3. [LIVE-01 (#21)](https://github.com/Romago10/SYMBIOS/issues/21): implement separate, preregistered synthetic local-model selection experiment (mocked offline tests first; owner-provided local model smoke test later). No automatic model pull or paid inference. Update stale README wording when doing the owning documentation: optional Ollama adapter is now implemented, not merely planned, while the demo remains fake-only.
4. Owner/external review of the instrument, scoring and limitations. Optional self-pilot is a distinct future decision; require local consent/retention handling and new task forms before human input. The present runner/report accepts synthetic data only.

Do not close the external independent-review or pilot gate based solely on this implementation-team review.
