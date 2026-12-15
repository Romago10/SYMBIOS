# Data contract v0.1 (proposal)

Canonical event envelope, serialized as UTF-8 JSON/JSONL, stored in SQLite with constraints:

| Field | Type | Rule |
|---|---|---|
| event_id | UUID string | unique, stable |
| session_id | UUID string | required |
| seq | integer | >= 1, unique within session |
| timestamp_utc | ISO 8601 UTC | required |
| schema_version | integer | 1 |
| actor | enum | human, ai, system |
| event_type | enum | session_started, task_presented, prediction, attempt, assistance, correction, context_confirmed, context_revoked, outcome, session_ended |
| task_id | string/null | required for task-specific events |
| condition | enum | baseline, adaptive, unaided, ai_only |
| policy_version | string/null | required for assistance |
| model_id | string/null | required for model-backed assistance |
| payload | JSON object | event-specific schema |
| evidence_ids | array of UUID strings | prior events supporting derived claims |

Session configuration includes pseudonymous participant ID (or synthetic), seed, task-set version, condition assignment, consent/data mode. Real sessions remain local. Do not store private metadata by default.

Payload definitions:
- prediction: target, probability (0..1), made before outcome.
- attempt: candidate, attempt_index, elapsed_ms (nonnegative; nullable if unavailable).
- assistance: type (wait, clarify, conceptual_hint, direct), prompt_level (0..3), visible text.
- correction: scope, proposed fact, source, status proposed.
- context_confirmed: correction event ID, confirming actor, scope, verified fact.
- context_revoked: confirmed event ID, reason.
- outcome: correct (boolean/null), error_class (nullable), scorer_version, elapsed_ms, phase (pre, training, post, transfer, retention), evidence.
- session_started/session_ended: configuration/status; record incomplete sessions explicitly.

Invariants: append-only, UTC timestamps, transactionally allocated sequence, valid references within session or approved cross-session context scope, no future evidence IDs. Derived metrics computed at export; missing values are null and denominators reported. Distinguish machine-verified task correctness from self-reported or annotated evidence. Never store answer keys in policy context.

Example fixtures must be explicitly labeled synthetic. Schema evolution requires documented migration and compatibility tests.
