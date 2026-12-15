# SYMBIOS

An open-source human–AI reciprocal intelligence framework for adaptive collaboration, behavioral evaluation, and independent skill development.

**Status:** pre-alpha research prototype. No empirical effectiveness or novelty claims have been established.

SYMBIOS records and evaluates how humans and AI correct misunderstandings and adapt their collaboration over time. PRAXIS, its companion evaluation module, measures whether assistance supports independent performance, retention and transfer rather than merely immediate task success.

## Version 0.1
- Local-first Python and SQLite; optional local Ollama inference.
- Evidence-linked interaction events and explicit, reversible context updates.
- Automatically scored SQL tasks using synthetic data.
- Comparison of fixed assistance against reciprocal adaptation, with independent held-out probes.
- Reproducible exports and a minimal demonstration interface.

No paid API, infrastructure, or external telemetry is required. Model weights remain fixed: adaptation refers to context and policy changes, not model retraining.

## Development
The initial foundation is documentation and package scaffolding, not a working experiment runner. See [roadmap](ROADMAP.md), [architecture](docs/architecture.md), [data dictionary](docs/data_dictionary.md), [experiment protocol](experiments/protocol.md), and [agent instructions](AGENTS.md). GitHub issues are the live backlog.

After cloning, use Python 3.11+ and a virtual environment. Install with `python -m pip install -e ".[dev]"` and run `python -m pytest`. These commands are proposed for the scaffold; execution must be verified on a development machine. No Ollama installation is needed for the scaffold tests.

## Research boundaries
The prototype is exploratory, not clinical software. Use synthetic fixtures or explicitly consented local observations. Never commit participant transcripts, databases, credentials or identifiable records. A single-person pilot validates feasibility, not population-level learning effects.

License: proposed MIT; see LICENSE. Dataset and model licenses are independent.
