# Architecture v0.1 — freeze proposal

**Pending owner approval.** [decisions.md](decisions.md) lists approval groups and
the record needed to freeze this contract for FND-01. This proposal does not authorize
merge, participant-data collection, paid services or hosted execution.

A single local process is sufficient initially. Separate policy, task execution, evidence store and evaluation so they can be tested independently.

    CLI / optional UI
         |
    session runner
      /       \
    policy    PRAXIS task + scorer
      |           |
    model adapter |  (isolated read-only task DB)
      \         /
       event store (separate SQLite DB)
              |
       JSONL/CSV export + metrics

## Module ownership
- src/symbios/store.py and migrations: append-only event store, atomic writes, retrieval/export.
- src/symbios/policy.py: fixed/adaptive assistance; only confirmed context is retrieved.
- src/symbios/model.py: fake and optional Ollama adapter; no tool execution.
- src/praxis/tasks.py: synthetic tasks, separate read-only task DB, deterministic scoring.
- src/praxis/metrics.py and runner.py: condition assignment, outcome metrics, reproducible report.
- CLI/UI integration follows contract review.

## Boundary contracts
The store takes validated event envelopes (see data_dictionary.md), returns stable IDs and lists events by session/sequence. The policy takes task prompt, condition, permitted context, past visible attempts; returns assistance type, text, optional clarification, model/policy version. It must not see answer keys or held-out outcome data. The scorer takes a task ID and candidate SQL; returns correctness, error class and elapsed time, using a separate synthetic DB. The session runner writes events in order, obtains consent before retaining human input and records actual condition, intervention and outcome. Scoring never relies on model judgments.

### Validation and enforcement ownership

| Component | Contract responsibility | Outside this component |
|---|---|---|
| Store | Strict envelope/payload shape, atomic sequence, same-session prior references, typed context links, immutable history, deterministic replay/raw JSONL | Consent, identity, truth verification, full lifecycle, metric denominators |
| Task/scorer | Synthetic task version, allowed schema, execution limits, deterministic result equivalence, verified outcome and attempt evidence link | SQL against event DB; exposing keys to policy |
| Policy/model adapter | Declare model use/version, validate responses, retrieve authorized confirmed non-revoked context, respect condition/prompt constraints | Implicit promotion of proposals; self-scoring; retrieving held-out answers/outcomes |
| Runner | Session/task ordering, consent/data mode, condition/phase/task-set assignment, probe eligibility, failure/incomplete records | Treating store acceptance as consent or truth |
| Metrics/report | Pair eligible events, compute ADR-010 measures/denominators, retain missingness, separate phase/condition/source | Rewriting history or interpreting synthetic results as human learning |

Store compatibility reference: PR #12 at `0026981e0f81c30ae605f38ee543eab73ed95340`.
This proposal does not claim downstream modules are implemented; validate them in
their owning issues. Concrete event fields are in [data_dictionary.md](data_dictionary.md).
v0.1 restricts evidence references to the current session. Cross-session reuse needs
an ADR defining authorization, consent, scope and revocation. Envelope schema version
is independent of the SQLite migration version.

## Security
Use SQLite read-only URI and query-only mode plus an authorizer allowing only SELECT/read operations, deny ATTACH, PRAGMA, extension loading and writes, enforce progress/time limits and result row cap. No execution against the interaction DB. Canonicalize result rows with explicit ordering/duplicate/null semantics. Treat generated SQL and text as untrusted. For public repo, default data dir is ignored; only sanitized synthetic fixtures may be tracked.

These restrictions apply to **candidate SQL on the task DB**. Internal store migrations
and parameter-bound inserts need write access to the separate event DB; model-provided
SQL never enters that connection. Task versions specify column/result shape, whether
row order matters, duplicate multiplicity and null/type comparison. Compare exact typed
values by default; any numeric tolerance must be declared by the task, not guessed by a
model. Record timeout/result-limit failures.

Store bounds new envelopes to 1 MiB compact UTF-8 JSON and 32 container levels. Constraints
and triggers prevent accidental mutation/replacement, not file-owner tampering. Raw replay
is history, not a policy-safe context view; policy must filter before model input.

### Privacy and measurement gates

Synthetic data is the default. Real sessions require consent before retention and an
owner-approved retention/deletion plan (ADR-011); no participant records/private
conversations in GitHub. This freeze does not authorize a pilot.

Raw JSONL belongs to store; metric reports belong to PRAXIS. Apply ADR-010 units,
denominators and missing/excluded counts. Keep verified/self-reported/annotated evidence
separate and do not mix pre/training/post/transfer/retention phases. Make no synthetic
human-learning, clinical or population-level claim.

## Definition of adaptation
Fixed model weights; a versioned policy selects questions/hints and retrieves confirmed context records. Proposed corrections are never silently promoted. Re-test capability claims with unseen tasks. No inference of hidden mental states from behavior.
