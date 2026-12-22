# Local portfolio demo and reproducibility

The offline demo is a synthetic engineering validation of the SYMBIOS reciprocal assistance policy and PRAXIS measurement pipeline, not a trial of actual AI or human learning. Each arm uses the same frozen task set and scripted learner; the adaptive arm can select a controlled coaching rule after a simulated proposal and explicit confirmation. Script responses intentionally exercise differences in assistance and correctness, while probe responses are fixed across arms.

## 1. Run it locally

Use Python 3.11 or later. If you do not yet have a local checkout, clone the repository once (requires Git/network access):

```powershell
git clone https://github.com/Romago10/SYMBIOS.git
cd SYMBIOS
```

If already cloned, update the checkout from your approved main branch before running. Do not overwrite local uncommitted work.

Windows PowerShell, from the repository root:

```powershell
python --version
$env:PYTHONPATH = "$PWD/src"
python -m symbios.cli demo --seed 42 --output data/demo-42
Invoke-Item data/demo-42/report.html
```

If your Windows Python installation uses the Python launcher, use `py -3` instead of `python`; verify it reports version 3.11 or newer.

macOS/Linux:

```bash
python --version
PYTHONPATH=src python -m symbios.cli demo --seed 42 --output data/demo-42
```

Open the report with your browser's normal file-open feature. The HTML is standalone, script-free and requires no web server. It starts with a plain-language overview and an explicitly illustrative everyday example. The actual run-derived practice and independent task counts are shown separately. Native expandable sections reveal the technical tables and original interaction timeline only when requested. Relative links navigate to companion exports in the same local directory.

Use a different directory (e.g. `data/demo-43`) to try a different seed. The parent directory must already exist. Existing files/directories are refused, even if empty. If a run fails, the partial event database and any completed exports remain in its new directory. A manifest marked `incomplete` (or still `running` after a disk/process failure) is not a finished run; choose a new directory rather than overwriting it.

## 2. What to inspect

| Artifact | What it contains |
|---|---|
| `report.html` | Plain-language overview and run-derived counts, plus expandable detailed metrics, provenance, all 12 matched task timelines and prior-evidence hyperlinks. |
| `events.sqlite` | Original append-only event log. Use read-only SQLite tools for inspection; do not alter it. |
| `events.jsonl` | Complete individual event envelopes in session/sequence order, one JSON object per line. |
| `metrics.json` | Report with task plans, condition/phase/source separation, paired comparisons, missing/exclusion reasons, prompt distribution, and unavailable-measure flags. |
| `metrics.csv` | Tidy per-session/phase/measure rows for Excel, SQL, Python and Power BI; empty cells mean JSON null, not measured zero. |
| `manifest.json` | Status, seed, run/session IDs, Python/SQLite/CLI versions and exact byte counts/SHA-256 hashes of the five other files. |

A successful run measures scorer latency, not participant reaction time. Real participant input, real inference, model downloads, hosted deployment and telemetry are not part of the demo. Keep the output under the ignored `data/`, `exports/` or `runs/` directories; do not commit local output. All records in this bundle are synthetic.

### Suggested walkthrough

1. Open the report. The overview explains the concept without requiring SQL or behavioral science knowledge. Practice **attempt** correctness and independent held-out **task** correctness are separate; missing/excluded counts remain visible. Expand **Technical report and original evidence** for the full metric tables.
2. Expand a task with different coaching codes (all task traces are closed by default). The two arms present the same public task and score an initial scripted incorrect submission. In each arm a scripted human-role proposal is separately confirmed. The fixed policy selects a generic hint and the reciprocal policy retrieves the permitted task-scoped rule. Compare the actual subsequent submissions and outcomes.
3. Click an evidence link to jump to the prior numbered event; this verifies that the selected assistance references the confirmed rule (and visible attempt summaries), rather than relying on an unexplained memory update. Session separation and sequence order do not depend on wall-clock ordering.
4. Expand a transfer task: the condition is unaided and there is no assistance event. The deliberately censored probe has null correctness with an explicit `row_limit` reason, not false correctness.
5. Open `metrics.csv` in Power BI/Excel or query the JSONL/SQLite records independently. Inspect the full metadata and denominators in `metrics.json`; the HTML is a presentation of the same report, not a separate computation of novel scores.

## 3. Actual seed-42 verification

A local run of the DEMO-01 implementation at seed 42 produced 148 committed events, two completed scripted sessions, and six output files.

| Observed measure | Fixed | Reciprocal |
|---|---:|---:|
| Training correctness (attempts) | 4/12 | 6/12 |
| Unaided held-out correctness (tasks) | 4/5 observed; 1 missing | 4/5 observed; 1 missing |
| Assistance events / completed training tasks | 4/6 | 4/6 |
| Observed error recoveries / eligible observed windows | 2/6 | 2/6 |
| Training Brier score (scripted p=0.5) | 0.25 | 0.25 |

Training's improvement is deliberately constructed by the synthetic script: two independent retries, two generic-retry successes and two rule-sensitive retries. Transfer scripts are identical in the two arms (four correct, one incorrect, one resource-censored). This does **not** establish that adaptive assistance improves human learning or real model accuracy. The six matched pairs are an engineering starter battery, not a validated study. Pre/post acquisition, actual retention and complementarity were not collected.

Versioned inputs include `synthetic-sql-v1`, `sqlite-exact-v1`, `engineering-paired-v1`, `scripted-learner-v1`, `synthetic-runner-v1`, `fixed-hint-v1`, `reciprocal-hint-v1`, and the non-inference adapter `fake-rule-selector-v1`. Exact session provenance is in each generated manifest, event log and report.

### Reproducibility and verification

The seed fixes task schedules and script cases. Odd/even seeds reverse condition execution order. Fresh run UUIDs, UTC timestamps, SQLite bytes and actual scorer latency vary; different manifests are expected even for the same seed. Verify semantic outcomes (task IDs/order, correctness/nulls, assistance codes, metric counts) rather than expecting bit-identical runs.

For artifact integrity, compare SHA-256 values from the manifest to the original files. Windows example:

```powershell
Get-FileHash data/demo-42/events.jsonl -Algorithm SHA256
```

The SHA-256 manifest covers the five companion artifacts, not itself. It detects changes relative to the original generated bundle; it is not a signature or protection against a file owner editing both artifacts and manifest.

Actual local test commands from a complete source checkout (each pattern is a standard-library unittest module):

```bash
for name in tasks policy runner metrics cli; do
    PYTHONPATH=src python -m unittest discover -s tests -p "test_${name}.py" -q || exit 1
done
python -m compileall -q src tests
```

- CPython 3.12.16 / SQLite 3.55.0: **83 test methods passed** (22 task, 26 policy, 8 runner, 18 metric, 9 CLI).
- CPython 3.13.5 / SQLite 3.46.1: **83 test methods passed**.
- Compile check passed. Actual CLI run produced 148 events; manifest digests, SQLite/JSONL equality, metrics JSON/CSV equality, HTML event counts/anchors/local links/escaping, collision refusal, and incomplete-run preservation verified.
- Visual rendering wasn't checked here: the local Chromium launcher lacked its browser executable. HTML structural checks passed, but browser layout/appearance still needs visual review on a real machine.
- The legacy pytest store suite and CPython 3.11 minimum runtime were not rerun in this environment (pytest and 3.11 unavailable). Prior store tests are documented in PR #12; use the full pytest suite when development dependencies are available (see README).

## 4. Next research step

The demonstration provides an auditable controlled comparison. Before any human data collection, separately review privacy, the eligible coaching vocabulary, naturally elicited corrections, model integration, task-set balance, carryover, and the experimental protocol. Real-model evaluation and a separately approved consenting pilot must be clearly distinguished from the scripted engineering fixture. No effectiveness or population-level claims are supported by this run.
