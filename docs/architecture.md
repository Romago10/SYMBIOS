# Architecture v0.1 — proposed contract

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

## Security
Use SQLite read-only URI and query-only mode plus an authorizer allowing only SELECT/read operations, deny ATTACH, PRAGMA, extension loading and writes, enforce progress/time limits and result row cap. No execution against the interaction DB. Canonicalize result rows with explicit ordering/duplicate/null semantics. Treat generated SQL and text as untrusted. For public repo, default data dir is ignored; only sanitized synthetic fixtures may be tracked.

## Definition of adaptation
Fixed model weights; a versioned policy selects questions/hints and retrieves confirmed context records. Proposed corrections are never silently promoted. Re-test capability claims with unseen tasks. No inference of hidden mental states from behavior.
