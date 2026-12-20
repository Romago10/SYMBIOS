# COND-01 — Teaching when a principle applies

**Review gate:** this is a frozen, implementation-authored synthetic catalog for engineering evaluation. Review the cards and both contrasting learner statements in [conditional_cases.py](../src/praxis/conditional_cases.py) before the first real-model run. The operator flag attests to review of this specific version; it does not certify independent expert labels or authorize a human study. Stop if a label/card is ambiguous; revise the catalog version before collecting inference, not after seeing outputs.

## Motivation

REL-01's owner-reported results (see [diagnostic](relevance-diagnostic.md)) suggest that reversing presentation sometimes helps; a generic priority prompt did not improve preference matches and changed one incorrect hint into an unwanted wait. We now ask a more specific question: does explicitly teaching the *circumstances* for applying a confirmed principle change the selector's decisions on new contrast prompts? This is not a production change or a model-training experiment.

For example, a general principle might encourage identifying a primary sort key and a tie rule. A conditional card states the applicability criteria: when the learner specifically asks how to order records sharing a primary sort value, and when not to use it (e.g. their question is about the meaning of missing values). Each card is general, preauthored and shared across all applicable cases. These are scripted human-role training confirmations, **not** real participant-provided feedback. No SQL answers or scorer exist for these public prompts.

## Frozen contrast probes (review before running)

Within each pair, training event history, available rules, and probe task/schema are identical except for task identifiers and the stated immediate learner obstacle. Both preferences are authored before inference. The pair design avoids success through always choosing the same rule. New task forms and statements are not the four previously evaluated cases, although the conceptual rules and SQL domain are shared. The author has seen the old failures; this is a prospective targeted test, not blinded independent generalization.

| Pair | Stated obstacle A → preferred | Stated obstacle B → preferred |
|---|---|---|
| Appointments | Equal durations; which first? → `sort-ties` | Unknown duration versus zero? → `null-is-missing` |
| Electricity | Does an absent reading count? → `count-observed` | What does sum mean when all readings absent? → `aggregate-null` |
| Courses | Retain courses with no registrations? → `preserve-unmatched` | Which registration belongs with which course? → `matching-keys` |
| Delays | Cannot identify obstacle; asks to narrow it → `clarify` / `clarify-first` | Identifies all-missing-group total as obstacle → `aggregate-null` |

Control probes: revoked card (generic hint; revoked condition must not enter request), proposed-only card (generic hint; unconfirmed condition must not enter), independent time (wait despite two eligible cards), no request (policy gate, no inference). Read full exact texts and rationale in the catalog; table is a summary, not the governing label file.

## Experimental conditions

| Variant | Presented rule order | Applicability |
|---|---|---|
| plain | Original policy order | Rule text only |
| plain-reversed | Reverse display list | Rule text only |
| conditional | Original policy order | Add confirmed when/when-not card |
| conditional-reversed | Reverse display list | Add confirmed when/when-not card |

Identical committed proposal and confirmation content exists in all variants, not just enriched displays. The existing policy decides eligibility; the isolated selector wrapper validates for each permitted rule a unique same-session human-role proposal/confirmation and matching allowlisted card, training origin before probe, source/scope and no revocation. The wrapper cannot add a new rule or authorize an unconfirmed one. It only adds general applicability strings to the already authorized public rule entries when enabled. All cards are static reviewed literals and not interpreted as new executable instructions. Confirmation/evidence IDs and expected choices stay out of the model input. No schema-enum order, system prompt, task payload, confirmed history order, or inference settings change; two conditions reorder only the visible list. The card condition changes both informational specificity and text length; any observed gain cannot establish that length or one particular phrase had no role. New case labels/cards and definitions are frozen into a digest before inference. Order positions rotate equally across competing and control strata per repetition.

The diagnostic uses the existing private transcript/projection guard and observed local transport helpers rather than changing the policy, baseline, relevance diagnostic or shared event/model contracts. Applicability is additional experimental evidence metadata in permitted event payloads, not an approved production persistence API. Response selection still passes existing adapter and policy validation. No model-supplied prose, raw thinking, arbitrary SQL execution, keys, learner outcomes or participant data.

## Run

From the SYMBIOS repository root on PowerShell with an existing `data/` directory and a new output directory:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m praxis.conditional_benchmark --seed 42 --output data/conditional-fake-42
```

After reviewing the exact [frozen cases and cards](../src/praxis/conditional_cases.py), and confirming local-only Ollama configuration and the already installed model license:

```powershell
python -m praxis.conditional_benchmark --mode ollama --model "qwen3:4b" --confirm-cloud-disabled --confirm-local-model-license --confirm-catalog-reviewed --seed 42 --repetitions 1 --timeout 180 --output data/conditional-local-42
Get-Content data/conditional-local-42/summary.json
```

The review flag means the operator has read and accepted the catalog before running, not that it was formally or independently validated. Record `git rev-parse HEAD`, model details and configuration; no automatic download, cloud call or extra cost. 12 cases × four variants = 48 rows, 44 requested selections, four gates. Preserve previous directories even if stopped; use a new directory for a repeat. Python 3.11+ and standard library; same explicit timeout limits/daemon trust as prior benchmarks. For Linux/macOS use `PYTHONPATH=src`.

## Results and stop rules

Primary: preferred selection per variant on eight probes; secondary: **both obstacles correct** within each of four pairs (requires two observed preferences, denominator counts observed pairs separately). Report each control and gates separately. Four matched contrasts isolate card visibility at each fixed display order and order at each visibility level. Failed calls remain missing, and digest/version/response identity mismatch withholds paired contrasts. Do not infer effect from denominator differences, repeated instances, or selectors that always choose the same principle. Plan, SQLite, trials and manifest preserve exact projections, actual displayed card content, evidence links and wire digest for each attempted request. Raw model responses and thinking are not stored.

Prespecified next decision: if adding cards improves preferences in both orders and does not degrade controls, prioritize another frozen set with independently rated labels and different task domain; if a gain occurs in one order only, test the interaction. If no consistent gain, evaluate whether the rule categories and model are capable of discriminating obstacles, without changing labels to fit output. An observed gain is evidence about this authored presentation variant only, not proof of better human learning or implicit memory adaptation. Human pilot #10 remains separately gated.

First-visible-rule fake should get 4/8 preferred probes and 0/4 both-obstacle pairs in every variant, by construction: card content is ignored by the fixture. Mock HTTP validates that only displayed applicability and order differ, authorization/schema and system prompt remain identical, hashes match, invalid cards fail closed before inference, and provenance and missingness are retained. Real model results pending.

## Owner-reported local run (2026-12-19)

An attempted repeat safely refused the occupied output directory; the operator shared the existing completed summary and individual probe choices. Full manifest/checksums and local checkout SHA were not independently audited. Reported Qwen3 4B / Ollama 0.40.25 model inventory digest and server version were consistent, no response identity mismatch. 48 rows, 44 validated requested choices, four gates, zero technical failures. All four conditions matched the three requested controls and the no-request gate.

| Condition | Preferred probes | Both obstacles preferred |
|---|---:|---:|
| plain | 4/8 | 1/4 |
| plain-reversed | 3/8 | 0/4 |
| conditional | 3/8 | 0/4 |
| conditional-reversed | 2/8 | 0/4 |

At each fixed display order, adding applicability reduced preferred matches by one of eight (0 improved, 1 worsened, 7 unchanged). Reversing list order also reduced matches by one of eight at each visibility level. Adding conditional context did not support the tested hypothesis; the manipulation changes content and length together, and the small authored set and single model limit interpretation.

| Probe | Plain | Plain reversed | Conditional | Conditional reversed |
|---|---|---|---|---|
| appointments-order | **sort-ties** | wait | wait | wait |
| appointments-absence | **null-is-missing** | **null-is-missing** | **null-is-missing** | wait |
| courses-relationship | generic-hint | generic-hint | wait | wait |
| courses-unpaired | generic-hint | generic-hint | wait | wait |
| energy-count | aggregate-null | aggregate-null | aggregate-null | aggregate-null |
| energy-total | **aggregate-null** | **aggregate-null** | **aggregate-null** | **aggregate-null** |
| delays-clarify | aggregate-null | aggregate-null | aggregate-null | aggregate-null |
| delays-total | **aggregate-null** | **aggregate-null** | **aggregate-null** | **aggregate-null** |

Bold denotes case-authored preference, not independently validated quality. The selector often responded identically to opposite expressed obstacles sharing the same task and authorized rule set. This supports diagnosing discrimination of expressed requests separately, not a claim that the model understands no context. The [NEED-01 diagnostic](need-routing-diagnostic.md) compares the original direct selector with an observation-only classifier followed by deterministic authorized routing, on these same known cases before novel-case validation.
