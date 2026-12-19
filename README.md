# SYMBIOS

An open-source human–AI reciprocal intelligence framework for adaptive collaboration, behavioral evaluation, and independent skill development.

**Status:** pre-alpha, runnable synthetic engineering prototype. No empirical effectiveness or novelty claims have been established.

SYMBIOS records and evaluates how humans and AI correct misunderstandings and adapt their collaboration over time. PRAXIS, its companion evaluation module, is designed to distinguish immediate assisted performance from independent performance, retention and transfer. The current scripted demonstration validates the engineering pipeline, not human learning or real model capability.

## Run the demo

Requirements: Python 3.11+ and a local checkout. The demo uses only Python's standard library and SQLite; no package installation, model, API key, server, or internet connection is needed after obtaining the source.

From the repository root in **Windows PowerShell**:

```powershell
python --version
$env:PYTHONPATH = "$PWD/src"
python -m symbios.cli demo --seed 42 --output data/demo-42
Invoke-Item data/demo-42/report.html
```

On macOS/Linux:

```bash
PYTHONPATH=src python -m symbios.cli demo --seed 42 --output data/demo-42
```

Open `data/demo-42/report.html` in a browser. Choose a new output directory for every run; the command refuses to overwrite any existing directory. The seed fixes synthetic task scheduling and responses, not session IDs, timestamps or measured latency.

The report compares fixed and reciprocal assistance and exposes the sequence-numbered interaction evidence. The output directory also contains the SQLite event log, raw JSONL, metrics JSON, analysis-ready CSV, and manifest with provenance and file hashes. See the [demo walkthrough](docs/demo.md) for what to inspect, reproduce, and interpret.

## Version 0.1

- Local-first Python and SQLite; optional local Ollama adapter planned.
- Evidence-linked interaction events and explicit, reversible context updates.
- Automatically scored SQL tasks using synthetic data.
- Versioned fixed and adaptive assistance based on an explicitly confirmed coaching vocabulary.
- Matched scripted experiments, independent held-out probes, descriptive metrics, and offline exports.

No paid API, infrastructure, or external telemetry is required. Model weights remain fixed: adaptation refers to context and policy changes, not model retraining. Real inference and human participation are not enabled in this demo.

## Development

See the [roadmap](ROADMAP.md), [architecture](docs/architecture.md), [data dictionary](docs/data_dictionary.md), [experiment protocol](experiments/protocol.md), and [agent instructions](AGENTS.md). GitHub issues are the live backlog.

The demo and its standard-library tests run directly from source:

```powershell
$env:PYTHONPATH = "$PWD/src"
foreach ($name in @("tasks", "policy", "runner", "metrics", "cli")) {
    python -m unittest discover -s tests -p "test_$name.py" -q
    if ($LASTEXITCODE -ne 0) { break }
}
```

For the full pytest suite, including the legacy event-store tests, use a virtual environment with the project and development dependencies installed (`python -m pip install -e ".[dev]"` when dependency installation is available), then run `python -m pytest -q`. Dependency installation may require network access; it is not needed for the demo or the targeted standard-library checks.

## Research boundaries

The prototype is exploratory, not clinical software. No participant collection is authorized by the demo. A future consenting self-pilot requires a separately approved protocol, consent and retention/deletion plan; its results would be descriptive feasibility evidence, not population-level effects. Never commit participant transcripts, databases, credentials or identifiable records.

Code license: MIT; see [LICENSE](LICENSE). Dataset and model licenses are independent.
