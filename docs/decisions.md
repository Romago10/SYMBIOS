# Architecture decision log

All entries are proposed until owner review.

- ADR-001: local-first Python 3.11+ / SQLite; defer web API and analytical DB. Reason: two-week budget and minimal dependency surface.
- ADR-002: fixed model weights, reversible context/policy adaptation. Reason: isolate the intervention and avoid training expense.
- ADR-003: synthetic SQL tasks with deterministic scoring, isolated task DB. Reason: objective reproducibility without private data.
- ADR-004: append-only evidence events; separate scoring and assistance. Reason: auditability and leakage prevention.
- ADR-005: use one repo with SYMBIOS and PRAXIS packages. Reason: shared contracts without cross-repo coordination.
- ADR-006: no hosted CI until owner confirms free quota and approves; run tests locally. Reason: zero additional spending.
- ADR-007: proposed MIT code license; dataset and model licenses remain separate.

Future entries include status, date, context, options, decision, consequences and approval.
