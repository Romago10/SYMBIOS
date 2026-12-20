# XDOM-01: prospective non-SQL coaching action diagnostic

NEED-01's owner-reported 4/8 to 8/8 improvement on known SQL probes motivates
a prospective engineering comparison outside SQL. XDOM-01 uses four new
synthetic contrast pairs (photography, writing, paper folding and time planning),
three requested controls, and one no-request control. All scenarios, candidate
actions, author reference labels, taxonomy and routing policy are frozen in the
definition before inference. The pairs hold the task and eligible cards constant
while changing the learner's explicitly stated request. No real subjects,
task solving, skill assessment, inferred mental state, model training, or
generated coaching text is involved.

## Annotation first

The owner has a separate opportunity to identify which coaching actions would
be acceptable, before seeing any model decisions. The review command shows the
task, statement and **authorized options**, in shuffled display order, without
author labels, classification labels, example answers or model outcomes. Select
one or more option numbers separated by commas (e.g. 1,3). There is no default.
Each of the eleven requested scenarios needs an annotation. Enter `q` to cancel;
nothing is saved until all eleven decisions are complete. The no-request gate is
prespecified, not annotated. The file includes choices, definition digest, UTC
timestamp and pre-inference annotation attestation; no name or free-text answers.
It cannot be overwritten by the review command.

Do the review before looking at the source case labels or running a model. Each
choice describes what you consider acceptable, not a guess at what the model will
choose. If your choices differ from the author's, preserve both. No reconciliation
or tuning after seeing outputs. This is a second reference from the project owner,
not independent external validation; code is publicly reviewable and the timestamp
and attestation cannot prove the owner was blinded or the chronology. Broad
acceptable sets may reduce the metric's ability to discriminate between arms;
the summary reports reference agreement and the plan preserves exact sets.

The live run requires a complete review file whose hash-bound definition exactly
matches the current source, plus explicit taxonomy, local-only cloud and model
license confirmations. A file from a changed definition is not reusable. The
review's validated, bounded choices and raw-file hash appear in the local plan;
they are never in the model input or routing decision. Don't commit local output
bundles or review choices. The fake run can omit review; in that case all owner
metrics are null.

## Taxonomy and authorized responses

This is a domain-general, **newly authored** taxonomy (not the SQL-specific
NEED-01 taxonomy). It classifies overt requests, not human internal states.
Review the table, action descriptions and fallback convention before confirming
the taxonomy. The review CLI itself does not display the route table.

| Explicit request | Route if authorized |
|---|---|
| Understand a relationship | `principle-hint` |
| One next move | `step-cue` |
| Evaluate one's own attempt | `self-check` |
| Apply an understood idea elsewhere | `transfer-prompt` |
| Identify or clarify the obstacle | `clarify` |
| Independent time | `wait` |
| General starting help | `general-hint` |
| Ambiguous or unresolved competing requests | `clarify` |

A mapped intervention absent from the authorized set falls back to `clarify`,
never to a proposed or revoked card. The three base actions (clarify, wait,
general hint) are available on requested trials; no-request trials are forced
to wait before inference. Specific cards become eligible only through committed
synthetic human-role, session-scoped confirmation linked to a known proposal
on a training task. Revoked or proposal-only cards remain unavailable. The
sandbox checks sequence, provenance and content, and fails closed if authorization
differs from the frozen case contract. It does not replace or extend the
production SQL policy. This is a deliberately isolated engineering experiment.

## Matched comparison

- **Direct:** model sees task, learner's request and allowed action definitions;
  returns one allowed action code under a strict enum.
- **Need-routed:** model sees only the learner's statement and fixed observable
  request taxonomy; returns one category under a strict enum. A deterministic
  authored router picks an allowed code. Neither arm sees answer labels or the
  owner annotation. Invalid outputs fail rather than silently route.

Both use fresh synthetic sessions, identical model configuration (temperature
0, 128 output tokens, 8192 context, non-streaming, thinking disabled), one
chat exchange budget per request, same timeout and corresponding committed card
eligibility. Eligibility is checked before either arm's wire request. Case blocks
and arm order are seeded and balanced across probe/control strata. One repetition
has 24 rows, 22 requested decisions and two no-request gates. The architecture
changes model-visible information, output schema and final routing together;
a result does not isolate any single causal component. Because the domain-general
taxonomy and map were developed for this benchmark, this tests architectural
portability after reconfiguration, not learned cross-domain transfer or a
strictly held-out fixed classifier taxonomy.

## Run

From the repository root with `data/` existing, first create your pre-inference
annotation. Do not open the source answer labels or the plan before annotating.

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m praxis.cross_domain_benchmark review --output data/xdom-review-42.json
```

After reviewing the general taxonomy and policy above, and only if you confirm
the trusted local-only daemon and installed model license:

```powershell
python -m praxis.cross_domain_benchmark run --mode ollama --model "qwen3:4b" --confirm-cloud-disabled --confirm-local-model-license --confirm-taxonomy-reviewed --review-file data/xdom-review-42.json --seed 42 --repetitions 1 --timeout 180 --output data/xdom-local-42
Get-Content data/xdom-local-42/summary.json
```

Optional dependency-free smoke run, no model requests or owner annotation:

```powershell
python -m praxis.cross_domain_benchmark run --output data/xdom-fake-42
```

Use a new output directory for each run; preserve incomplete runs. Review file
can be reused with exactly the same definition if it was captured before initial
inference; repetitions of the same cases are not independent. Set `PYTHONPATH=src`
on Linux/macOS. No model downloads or paid APIs. The existing adapter uses the
trusted loopback daemon; timeout is a client/socket budget, not proof of
cancellation. The daemon's identity and model inventory digest are self-reported.

## Artifacts and interpretation

Output plan includes frozen definitions, schedule, reference sets, hashes and
parameters. SQLite contains synthetic session start, training task, proposal,
confirmation/revocation, probe task, assistance with provenance and end events.
The trial rows distinguish direct choice from classification + deterministic
route, policy gate, permitted codes and confirmation IDs, model request hash,
observed prediction, route outcome, reference matches and missingness. No raw model
responses or hidden reasoning stored. Summary reports:

- Primary descriptive contrast: preferred action against the separately recorded
  owner acceptable sets on matched observed probes, plus counts improved,
  worsened, unchanged and missing. The author reference is a parallel secondary
  contrast, not substituted for owner choices.
- Both contrasting obstacles correct, requested control matches and no-request
  gates reported independently by arm/reference; classifier match against author
  need categories (not a separate operator classification annotation).
- Owner-author exact-set and nonempty-overlap agreements across eleven requested
  cases; a single operator's preferences are not validated psychological ground truth.
- Technical failure, route fallback and chat exchange attempts. Suppress paired
  differences if model inventory digest, response model, or server version
  provenance is missing/inconsistent; no failure scored as a wrong action.
  Manifest tracks completion and SHA-256 of output artifacts.

A positive result with both references and no control regression supports
later, genuinely externally reviewed cases with a frozen taxonomy; a negative
or mixed result is useful evidence about where the architecture fails. Compare
with a licensed second local model only after preserving the initial result.
Do not tune using owner labels and call reruns independent validation. Neither
result constitutes evidence of actual human learning, generalization, a
population-level effect, or model weight adaptation. Human pilot approval stays
separate. Fake/mocked outputs validate software only; live execution pending
owner review and local run.
