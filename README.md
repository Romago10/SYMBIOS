# SYMBIOS

**A local-first framework for studying how humans and AI learn to collaborate.**

What happens when a person corrects an AI's approach rather than simply correcting its answer? SYMBIOS explores whether explicitly confirmed coaching principles can change how an AI offers support. Its companion evaluation module, PRAXIS, separates the performance achieved with assistance from what a learner can accomplish independently.

> Pre-alpha research software. The runnable demonstration uses scripted synthetic data and a deterministic fake selector. It establishes that the engineering pipeline works, not that adaptive assistance improves human learning. Real-model evaluation and human participation remain separate.

## Try it yourself

[Open the interactive coaching walkthrough](demo/README.md). Download the standalone HTML file or open it from a local checkout. Choose a quick exercise or a more challenging multi-constraint planning route, give feedback on a hint, confirm how you prefer to be helped, see the next requested hint reflect that choice, then try a new task on your own. No AI model, Python setup or account required. This is a prewritten educational demonstration, not human learning evidence.

[Try the coaching decision lab](docs/coaching-lab.md) in a terminal as an offline fixture or with a local Ollama model. Review how a proposed, confirmed or removed preference changes permitted assistance; the coach selects bounded actions and uses authored hints. No session data is retained by the lab.

[Try the behavioral hypothesis lab](docs/behavioral-hypothesis-lab.md) to see identical fictional mistakes lead to different observable checks and requested coaching cues. The lab is offline and scripted; no AI inference or human-learning claims. See [research-to-design notes](docs/research-foundations.md) for foundational readings and the proposed owner learning workflow.

## How it works

```mermaid
flowchart TD
    H["Human role: attempt, propose, confirm"] --> R["Session runner"]
    R --> E[("SQLite interaction history")]
    E --> P["SYMBIOS policy: permitted confirmed context"]
    R --> P
    P --> M["Fake selector or optional local Ollama"]
    M --> P
    P -->|"Validated coaching code"| R
    R --> S["PRAXIS: isolated SQL task scorer"]
    S -->|"Verified outcome"| E
    E --> A["PRAXIS: phase-specific metrics and report"]
```

- The fixed policy sees the public task and observable attempt summaries. The adaptive policy may also retrieve relevant, explicitly confirmed and non-revoked context from the same session.
- A selector chooses from a bounded coaching vocabulary; policy-authored text is rendered only after validation. It does not receive answer keys or execute tools.
- The independent scorer measures correctness. The report keeps training attempts, unaided probes, missing observations and model provenance separate. Fixed model weights are not retrained.

## Run the demo

Python 3.11 or newer. No API key, model, package installation, server or network access is needed after obtaining the source.

Clone the repository if needed:

```sh
git clone https://github.com/Romago10/SYMBIOS.git
cd SYMBIOS
```

Windows PowerShell:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m symbios.cli demo --seed 42 --output data/demo-42
Invoke-Item data/demo-42/report.html
```

macOS/Linux:

```sh
PYTHONPATH=src python -m symbios.cli demo --seed 42 --output data/demo-42
```

Open `data/demo-42/report.html` in a browser. Start with the plain-language walkthrough and simulated results; expand **Technical report and original evidence** for the full scoring and event history. The output parent must already exist; use a new output directory each time. The command refuses to overwrite existing files. The seed fixes the synthetic task schedule and script cases, not IDs, timestamps or measured scorer latency.

### What the demo produces

| Measure (seed 42) | Fixed | Adaptive |
|---|---:|---:|
| Training correct attempts | 4 / 12 | 6 / 12 |
| Unaided transfer correct tasks | 4 / 5 observed | 4 / 5 observed |
| Missing transfer observation | 1 | 1 |
| Assistance events per six completed training tasks | 4 | 4 |

These differences are deliberately constructed by the script. They are not effect estimates, human observations or real model accuracy. See an [actual synthetic evidence trace](docs/example.md) for how to inspect a correction, its confirmation, and the resulting policy choice.

The offline bundle contains an HTML report, SQLite event database, JSONL history, metrics JSON/CSV and a manifest with artifact hashes. See the [demo walkthrough](docs/demo.md) for reproducibility and interpretation.

## Under development

| Component | Current state |
|---|---|
| Append-only interaction history and explicit corrections | Implemented |
| Fixed and confirmed-context adaptive policy | Implemented |
| Isolated synthetic SQL tasks/scorer and paired metrics | Implemented |
| Offline demo and evidence-linked report | Implemented |
| Optional local Ollama selector adapter | Implemented; owner-run local smoke completed |
| Real-model selection benchmark | [Implemented](docs/selector-benchmark.md); [initial owner-reported local results](docs/live-selector-results.md) |
| Contextual relevance diagnostic | [Known-case diagnostic](docs/relevance-diagnostic.md); owner-run results reported |
| Conditional coaching applicability | [New synthetic contrast benchmark](docs/conditional-benchmark.md); owner-run results reported |
| Observable need routing | [Diagnostic](docs/need-routing-diagnostic.md); owner-reported 4/8 → 8/8 on known synthetic probes |
| Cross-domain observable coaching requests | [Prospective diagnostic](docs/cross-domain-benchmark.md); owner annotation before local inference |
| Consenting self-pilot | Not implemented or authorized |

The code includes an optional loopback-only Ollama adapter, but the demo deliberately uses the fake selector. The separate [selector benchmark](docs/selector-benchmark.md) evaluates frozen synthetic coaching choices; run its fake mode before any approved local-model smoke test. Real inference requires a preinstalled, license-reviewed model and an operator-confirmed trusted daemon with cloud features disabled. There is no automatic download, paid API, hosted service or telemetry. See [architecture](docs/architecture.md) and [the staged protocol](experiments/protocol.md).

## Reproduce and contribute

Run the standard-library checks from the repository root on Windows, macOS or Linux:

```sh
python scripts/check.py
```

This checks imports, compilation and the unittest suites without dependencies. The original pytest-only store/import tests require the optional development dependency:

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
```

Install dependencies only when available; the offline demo and standard-library checks do not need them. See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) for issue ownership, tests and review.

| Read more | |
|---|---|
| [Research landscape](docs/research.md) | Related research and artifact licensing |
| [Behavioral framework](docs/behavioral_framework.md) | Behavioral measures and evidence labels |
| [Architecture](docs/architecture.md) · [Data dictionary](docs/data_dictionary.md) | Interfaces and event contracts |
| [Protocol](experiments/protocol.md) · [Technical review](docs/review.md) | Research gates, weaknesses and reproducible checks |
| [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) · [Open issues](https://github.com/Romago10/SYMBIOS/issues) | Engineering backlog and changes |

## Research and privacy boundaries

SYMBIOS is exploratory, not clinical software. No participant collection is authorized by this repository or the demo. A human pilot needs a separately approved consent process, retention/deletion plan, matched task forms and runner safeguards. Never commit private conversations, participant records, credentials or unreviewed datasets.

The code is MIT-licensed; model and dataset licenses are independent. To cite the software, use [CITATION.cff](CITATION.cff) and record the exact commit used. See [SECURITY.md](SECURITY.md) for reporting.
