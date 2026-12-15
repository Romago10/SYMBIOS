# Data contract v0.1 — freeze proposal

**Pending owner approval under ADR-008/009/010/011 in [decisions.md](decisions.md).**
The store compatibility reference is PR #12 at
`0026981e0f81c30ae605f38ee543eab73ed95340`. Runner/policy/metrics rules below
are downstream contracts, not claims that the store enforces those responsibilities.

## Canonical envelope

UTF-8 JSON object. All fields are required, including nullable fields. Only append
input may omit seq for transactional allocation. Unknown envelope fields are rejected;
extra JSON payload fields are allowed for provenance.

| Field | Type | Rule |
|---|---|---|
| event_id | UUID string | Canonical lowercase hyphenated spelling; globally unique and stable |
| session_id | UUID string | Canonical lowercase hyphenated spelling; required |
| seq | integer | Starts at 1 per session; unique and contiguous; explicit value must equal next sequence; maximum 2^63-1; no boolean/float |
| timestamp_utc | ISO 8601 UTC | T separator and explicit UTC zone (Z or zero offset); no naive timestamp |
| schema_version | integer | Exactly 1, not boolean |
| actor | enum | human, ai, system |
| event_type | enum | session_started, task_presented, prediction, attempt, assistance, correction, context_confirmed, context_revoked, outcome, session_ended |
| task_id | string/null | Nonempty when present; required for task_presented, prediction, attempt, assistance, outcome and scope=task corrections/confirmations |
| condition | enum | baseline, adaptive, unaided, ai_only |
| policy_version | string/null | Nonempty when present; required for assistance |
| model_id | string/null | Nonempty when present; required when assistance declares model_backed=true |
| payload | JSON object | Required fields below; no non-JSON values, non-string object keys or non-finite numbers |
| evidence_ids | array of UUID strings | No duplicates; every ID identifies a prior committed event in this session |

New appends are limited to **1 MiB of compact UTF-8 JSON**, including allocated seq,
and **32 container levels**, including envelope and payload. Null means unavailable
where allowed; zero is observed zero. Empty text is not null. Nonempty text contains
at least one non-whitespace character.

## Required payload fields

| Event | Required payload and store validation |
|---|---|
| session_started | configuration object: participant_id, task_set_version, condition_assignment, data_mode are nonempty strings; seed is integer, not boolean |
| task_presented | JSON object; task-specific prompt/version structure belongs to TASK-01, not a store-invented universal prompt schema |
| prediction | target: nonempty string; probability: finite number in [0,1], not boolean; cannot append after an outcome for this session/task |
| attempt | candidate: string, including empty/whitespace; attempt_index: integer >=1, not boolean; elapsed_ms: finite nonnegative number/null |
| assistance | type: wait/clarify/conceptual_hint/direct; prompt_level: integer 0..3, not boolean; text: string (may be empty); optional model_backed: boolean |
| correction | scope, fact, source: nonempty strings; status: exactly proposed |
| context_confirmed | correction_event_id: prior correction UUID; confirming_actor: human/ai/system; scope, fact: nonempty strings; scope matches referenced correction |
| context_revoked | confirmed_event_id: prior context_confirmed UUID; reason: nonempty string |
| outcome | correct: boolean/null; error_class: nonempty string/null; scorer_version: nonempty string; elapsed_ms: finite nonnegative number/null; phase: pre/training/post/transfer/retention; evidence: object with source=machine-verified/self-reported/annotated |
| session_ended | status: nonempty string; runner explicitly records completion/incompleteness |

Assistance producers must set model_backed=true and supply model_id for model-backed
assistance. Omitting model_backed means non-model-backed for validation; a non-null
model_id also records model provenance. The store cannot detect undeclared model use.
Policy/runner must supply truthful model/policy versions.

Use scope=task for task-specific facts and scope=session for session-wide facts. Store
preserves other nonempty scope strings as provenance, but policy must not retrieve
unrecognized scopes without a later approved definition. Typed links to task-scoped
context retain the referenced task_id. Proposals require explicit confirmation;
revocation does not delete prior records.

Outcome evidence.source is classification, not proof. Extra evidence fields may record
missingness and scorer provenance. Event references belong in envelope evidence_ids;
arbitrary IDs inside free-form payload fields are not validated references. TASK-01/runner
must link each verified outcome to its scored attempt through evidence_ids. Self-reported
and annotated evidence stays separate and is never silently relabeled machine-verified.

## Session, privacy and lifecycle responsibilities

Runner records actual condition assignment, pseudonymous or explicitly synthetic
participant_id, seed, task-set version and data_mode in configuration. Before retaining
human input it records consent status/version in configuration, enforces explicit consent,
and requires the owner-approved retention/deletion plan in ADR-011. No identifying/private
metadata by default. Store checks configuration shape, not identity, consent or retention.

Runner owns session/task ordering, probe eligibility, completion state, duplicate-outcome
resolution and unaided-probe assistance restrictions. An absent end event is incomplete,
not silently excluded. Store is not a full lifecycle state machine and does not infer
completion from an outcome. Scorer records failures and missing observations explicitly.

## Ordering, references and retrieval

- Append is atomic; validation, ID conflict, insert and commit failures consume no seq.
  SQLite transactions serialize writers.
- v0.1 permits **same-session references only**. Cross-session context needs a new
  authorization ADR; a scope string alone never grants permission.
- A prior event has a smaller committed sequence. No self, missing or future IDs.
  Wall-clock timestamps are provenance, not the causal ordering rule.
- History permits no UPDATE, DELETE or replacement. This is an application integrity
  contract, not a security boundary against the database file owner.
- Policy retrieves permitted confirmed non-revoked facts, never answer keys or held-out
  outcome records. Runner/policy verify confirmation authority per ADR-009; labels are
  not authentication.

## Replay, export and metrics

append returns stable event_id. replay(session_id) returns detached complete envelopes
in ascending seq; unfiltered replay orders by session_id then seq. Caller mutations
of returned objects do not alter storage.

export_jsonl writes deterministic complete JSON objects, one per line, to a caller-owned
UTF-8 text stream, returning event count. It preserves nulls/provenance and adds no metric
records. Current implementation holds a snapshot in memory. Stream failures propagate
and may leave partial output; atomic file replacement is a caller responsibility.

PRAXIS metric/report export computes ADR-010 measures and denominators. Report eligible,
observed, missing and excluded counts; zero denominators yield null. Distinguish attempts
from completed probe tasks; separate conditions, phases and evidence sources. Raw JSONL
alone is not a metric report.

## Schema evolution

Envelope schema_version=1 and SQLite user_version are independent. PR #12 uses DB
version 2; its atomic v1-to-v2 migration adds replacement protection without rewriting
event bytes. Older records accepted by weaker validation remain replayable/exportable;
no source classification is fabricated. These records may require explicit remediation
before reimport through current append validation. DATA-01 has no general JSONL importer.

Unknown/modified DB schemas and nonempty unrelated DBs fail closed. Breaking payload
changes require a new envelope version and approved compatibility decision. Migrations
require rollback/preservation tests. Only explicitly synthetic fixtures may be committed.
Consent and owner approvals remain separate from compatibility and test success.
