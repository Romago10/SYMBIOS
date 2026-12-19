# Architecture decision log — v0.1 accepted contracts

Prepared 2026-12-15 for [FND-01 / issue #2](https://github.com/Romago10/SYMBIOS/issues/2).
**Status: owner approved groups A–F on 2026-12-15; ADR-001–011 accepted.**
Implementation conformance and merge permission are separate gates.
PR #1 was merged at `eb14a8cb5e2aebba7bc96f673b0be1ffe74a90c6`; that does not substitute
for the explicit foundation review requested in issue #2. The store compatibility
reference is PR #12 at `0026981e0f81c30ae605f38ee543eab73ed95340`.

## Owner-approved decisions

| Approval | Approved decision | ADRs | Main consequence / alternative |
|---|---|---|---|
| A — platform and boundaries | Python 3.11+, standard-library core, separate SQLite event/task databases, fixed model weights, existing module ownership | 001–005 | Keep the local prototype small; web/cloud/training remain deferred |
| B — event contract | Freeze the concrete fields in data_dictionary.md, including canonical UUIDs, next-sequence appends, 1 MiB / 32-level limits and explicit evidence source | 008 | Align producers with PR #12; alternative spellings or constraints require coordinated changes before freeze |
| C — evidence and context | Same-session references only in v0.1; human facts require explicit human confirmation before policy retrieval | 002, 004, 009 | Cross-session retrieval needs a separate authorization ADR; store acceptance is not proof of truth or consent |
| D — measurement | Adopt the units, grouping, eligibility, denominators and missingness rules below | 010 | Comparable descriptive reports; no aggregate intelligence score or synthetic human-learning claim |
| E — privacy and pilot gate | Synthetic data by default; no real human records until explicit consent and an owner-approved retention/deletion plan | 011 | Optional self-pilot stays separately gated; this does not approve collecting participant data |
| F — license and execution | Retain existing MIT code license and local-only tests; no hosted CI or additional spending without separate approval | 006–007 | Dataset/model rights remain separate; contract approval authorizes neither services nor merge |

All six groups were explicitly approved at the reviewed commit. The durable approval
reference is recorded below. No merge permission or pilot authorization was granted.

## How to record the freeze

1. Owner reviews these ADRs with [architecture.md](architecture.md) and
   [data_dictionary.md](data_dictionary.md), identifying the exact reviewed commit.
2. Record the approval date, owner, decision groups and durable approval reference below.
   Resolve amendments in all three documents before marking the affected decisions accepted.
3. Change accepted ADR statuses from proposed to accepted. Do not label v0.1 frozen
   while required groups remain unresolved.
4. Verify that the store PR still matches the approved contract. Record FND-01 completion
   separately. **Merging either PR still requires an explicit owner instruction.**

| Reviewed commit | Groups approved | Owner | Approval date | Approval reference |
|---|---|---|---|---|
| `419ef7011a20a8abbd36bdea739799ea3e14f37f` | A–F | Romago10 | 2026-12-15 | [Owner approval record](https://github.com/Romago10/SYMBIOS/pull/13#issuecomment-7747526507) |

## ADR-001 — Local-first runtime

- Status: accepted; approval group A; prepared 2026-12-15.
- Context: the prototype must be reproducible with zero additional spend.
- Options: local Python/SQLite; hosted services; a larger analytical stack.
- Decision: Python 3.11+ and standard-library core, local SQLite, optional
  loopback Ollama. Defer web API, vector database, cloud hosting and training.
- Consequences: test the minimum Python version and the development runtime;
  scaling changes need demonstrated need. No new service is approved.

## ADR-002 — Adaptation without changing model weights

- Status: accepted; approval groups A/C; prepared 2026-12-15.
- Context: context selection and scoring must remain independently testable.
- Options: confirmed-context policy adaptation; unreviewed memory; model fine-tuning.
- Decision: fixed weights, versioned fixed/adaptive policies and explicit
  confirmation/revocation records. Apply ADR-009 retrieval rules.
- Consequences: proposals are never silently promoted. Confirmation records a
  provenance-backed decision, not a claim that the store independently verified a fact.

## ADR-003 — Isolated synthetic task execution

- Status: accepted; approval group A; prepared 2026-12-15.
- Context: generated SQL is untrusted and must not operate on interaction records.
- Options: isolated read-only task DB; shared task/event DB; model-judged correctness.
- Decision: deterministic scorer on a separate synthetic read-only database.
  Deny writes, ATTACH, PRAGMA and extension loading for candidate SQL; enforce time/work
  and result limits. Task versions declare columns, ordering, duplicate, type and null
  semantics. Keys and held-out outcomes are never policy inputs.
- TASK-01 boundary: at least 12 synthetic tasks across 3 SQL concepts, disjoint training/
  probe IDs and frozen keys; no dataset expansion or model-generated answer keys here.
- Consequences: scorer reports machine-verified results and version; model/dataset text
  is never executed as shell commands. Task/scorer implementation stays in TASK-01.

## ADR-004 — Immutable evidence history

- Status: accepted; approval groups A/C; prepared 2026-12-15.
- Context: corrections, revocations and missing observations must remain auditable.
- Options: append-only events; mutable current-state records; summary-only storage.
- Decision: validated envelopes, transactional per-session sequence and immutable
  records. Reject duplicate IDs, replacements and invalid prior references. Reports read
  history without rewriting it or turning null observations into zero.
- Consequences: deletion of a whole local session database is an explicit privacy operation
  outside the event API, not a reason to silently alter historical rows.

## ADR-005 — Module ownership and interface boundaries

- Status: accepted; approval group A; prepared 2026-12-15.
- Context: independent modules need stable interfaces and file ownership.
- Options: one repo with separate packages; separate repos; one coupled module.
- Decision: retain SYMBIOS and PRAXIS in one repo and architecture.md ownership.
  Store validates storage; runner owns consent/lifecycle; policy owns permitted-context
  retrieval; scorer owns correctness; metrics owns denominators.
- Consequences: freeze does not claim downstream modules are implemented. Interface
  changes need a new/amended ADR before edits to another module.

## ADR-006 — Local verification and approval gates

- Status: accepted; approval group F; prepared 2026-12-15.
- Context: hosted execution can incur costs; a proposed responsibility is not an assignment.
- Options: local tests; hosted CI after explicit free-quota approval; paid execution.
- Decision: local tests with offline core tests. No hosted CI, paid API,
  paid infrastructure, automatic delegation, deployment, release, force-push or merge
  without applicable owner authorization. No automatic background spending.
- Consequences: PRs report actual commands, runtimes, results and limitations.
  An accepted ADR or green tests do not authorize merge.

## ADR-007 — Existing MIT code license

- Status: accepted; approval group F; prepared 2026-12-15.
- Context: LICENSE contains MIT terms, while foundation text calls the choice proposed.
- Options: explicitly retain MIT; owner chooses another license before freeze.
- Decision: confirm existing MIT code license; no LICENSE changes in this PR.
  Evaluate dataset/model licenses separately before adding or redistributing them.
- Consequences: no implied license to third-party data, weights or participant content;
  no claim of legal review or third-party clearance.

## ADR-008 — Event schema and compatibility

- Status: accepted; approval group B; prepared 2026-12-15.
- Context: initial prose left payload spellings, references and migration behavior open.
- Options: freeze PR #12's concrete contract; revise producers/store together before freeze.
- Decision: adopt data_dictionary.md. Envelope schema_version is 1; SQLite
  user_version is an independent migration number (2 in reviewed PR #12). Append input
  may omit seq; persisted/exported envelopes are complete.
- Consequences: new appends are bounded and strictly validated. The v1-to-v2 DB migration
  preserves original bytes. Legacy records remain exportable without silent reclassification;
  stricter append validation may reject reimport. Future payload-breaking changes require
  a new schema version, migration/compatibility tests and approval; no reinterpretation of history.

## ADR-009 — Evidence scope and authority

- Status: accepted; approval group C; prepared 2026-12-15.
- Context: the foundation allowed approved cross-session scope without authorization rules.
- Options: same-session-only v0.1; design and approve cross-session permissions now.
- Decision: reject cross-session event references in v0.1. Evidence IDs identify
  prior committed events in that session; sequence defines causality, not wall-clock order.
  Typed context links retain the task for task-scoped records. Policy retrieves only
  confirmed, non-revoked, permitted facts. Human corrections need explicit human confirmation;
  automated confirmation is limited to machine-verifiable task facts with recorded evidence.
  Unknown scopes are not retrieved by default.
- Consequences: runner/policy enforce authorization; labels are not identity or truth.
  Cross-session reuse needs a later ADR for consent, scope, provenance and revocation.
  Answer keys and held-out outcome records never enter policy context.

## ADR-010 — Metric units and missingness

- Status: accepted; approval group D; prepared 2026-12-15.
- Context: attempt accuracy, task accuracy and independent performance have different denominators.
- Options: explicit per-measure denominators; blended score; silently dropping missing results.
- Decision: PRAXIS computes metrics at report/export time, separately from raw store
  JSONL. Group by condition, phase, task-set version and comparable model/policy configuration.
  Keep machine-verified, self-reported and annotated evidence separate.

| Measure | Approved unit, eligibility and denominator |
|---|---|
| Immediate accuracy | Correct machine-verified eligible attempts / attempts with observed boolean correctness during training; repeated attempts remain attempts, not independent tasks |
| Independent / transfer / retention accuracy | Correct completed eligible unaided probe tasks / completed eligible probes with observed boolean correctness; one designated scored submission per probe, predeclared by task/runner; transfer uses held-out related tasks; retention needs an actual prespecified follow-up |
| Acquisition | Post minus pre independent accuracy on matched skill sets; report both denominators and matched-pair counts; paired change is null if either side is missing |
| Prompt use | Assistance event counts and prompt_level distribution per completed eligible task, with task denominator; preserve all types including wait and report types separately |
| Calibration | Mean (probability - outcome)^2 over eligible preregistered binary prediction/outcome pairs; predictions precede outcomes; match target, task and evidence ID; report pair counts and unmatched/missing predictions |
| Error recovery | Eligible erroneous attempts followed by a correct unaided attempt on that task before further assistance / eligible erroneous attempts with an observable recovery window; report censored windows separately |
| Complementarity | Joint accuracy minus max(human-only, AI-only accuracy) only on comparable matched task sets; report each denominator; null when a comparison is unavailable |

- Consequences: every measure reports eligible, observed, missing and excluded counts with
  exclusion reasons. Zero denominators yield null. Time summaries use observed nonnegative
  elapsed_ms, retain actual zeros, and report observed/missing counts. Non-machine evidence
  never enters verified accuracy. Do not combine phases into an intelligence score or infer
  human learning from synthetic runs. Version pairing/eligibility before collection;
  EVAL-01 implements and tests these rules.

## ADR-011 — Local privacy and optional human pilot

- Status: accepted; approval group E; prepared 2026-12-15.
- Context: immutable records must not accidentally retain private or sensitive content.
- Options: synthetic default with separately consented self-pilot; human input by default.
- Decision: synthetic fixtures/local storage by default. Real sessions need explicit
  consent before retention, pseudonymous identifier, recorded consent/data mode, and an
  owner-approved retention/deletion plan before starting. No private metadata by default;
  no telemetry or participant records in GitHub. Stop a pilot on withdrawal.
- Consequences: freeze authorizes no human pilot and establishes no retention duration.
  Runner enforces consent; store cannot identify sensitive text. Erasure includes relevant
  DBs, exports and backups under the approved local plan. Self-pilot is descriptive feasibility
  evidence, not a clinical or population-level claim.
