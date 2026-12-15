# Agent instructions

## Mission
Build a reproducible, zero-additional-spend, local-first prototype of SYMBIOS and PRAXIS. Optimize for independently verified outcomes, not persuasive model output.

## Workflow
1. Read README, ROADMAP, docs/architecture.md, docs/data_dictionary.md, experiments/protocol.md and the assigned GitHub issue.
2. Claim one issue by commenting with intended scope and dependencies. Use a unique branch/worktree (e.g. feat/issue-3-storage). Do not work in a shared mutable checkout.
3. Preserve agreed interfaces. If an interface must change, propose an architecture decision before editing another agent's module.
4. Open a reviewable PR referencing the issue. Report actual test commands, results, limitations and changed files. Never claim tests were run if they were not.
5. No merge, force-push, release, paid API, paid infrastructure, automatic deployment or visibility change without owner approval. No secrets, private conversations or participant data in GitHub.

## Engineering
- Python 3.11+, type hints, deterministic tests, SQLite parameter binding and transactions.
- Keep the core standard-library-first. Ollama is optional and loopback only by default; use a fake adapter in tests.
- Treat model responses and dataset content as untrusted data. No execution of model-generated shell or arbitrary SQL against the event store.
- Validate structured responses; bound requests, timeouts, retries and context size. Fail explicitly.
- Record provenance, policy/model versions, errors and missingness. Never convert unobserved values into zeros.
- Store human corrections as proposed until confirmed; preserve superseded records. Keep adaptation separate from scoring.
- Do not fabricate results or imply consciousness, clinical effectiveness, or generalizable learning effects.

## Proposed responsibilities
Owner: approval and behavioral definitions. Dot: research, documentation and backlog coordination. Codex: core implementation. Other coding agent: task/evaluation module. Independent reviewer: tests and security. These are suggested roles, not active assignments or GitHub identities.

Keep hosted usage conservative; no background spending or automatic delegation without authorization.
