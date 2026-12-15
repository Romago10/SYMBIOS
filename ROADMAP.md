# Roadmap — two-week target (proposed)

## Week 1: vertical slice
- P0: approve project contracts and evidence model.
- P0: implement event store with synthetic replay and export.
- P0: implement read-only SQL task harness and deterministic scorer.
- P0: implement baseline/fixed and adaptive policy interfaces, fake model adapter.
- P0: demonstrate correction → confirmed context → later held-out task.

## Week 2: evaluation
- P0: run paired baseline/adaptive AI trials on matched synthetic tasks.
- P0: capture optional human self-pilot, including unaided pre/post/transfer probes.
- P1: optional local Ollama adapter and minimal CLI/dashboard.
- P1: reproducibility report, independent review, documentation and portfolio demo.

## Exit criteria
One local command produces a synthetic session and export; tests pass without network; baseline and adaptive policies share task/scoring contracts; provenance and policy versions are recorded; held-out answer keys are unavailable to assistance; missing outcomes are explicit; no participant records are committed.

## Deferred
Multimodal sensors, cloud hosting, fine-tuning, multi-agent orchestration, vector databases, FastAPI, DuckDB, large datasets and human-subject generalization claims. Add only when justified by measurable needs.
