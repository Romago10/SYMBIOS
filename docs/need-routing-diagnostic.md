# NEED-01: distinguish stated learner need before routing assistance

**Diagnostic, not an independently validated system.** See the [COND-01 individual results](conditional-benchmark.md#owner-reported-local-run-2026-12-19): given the same task and opposite learner questions, model actions frequently did not change. Additional instructions and conditional cards did not consistently improve the authored preference metric. Instead of adding more prompt content, separate the first decision from the selection of an authorized intervention. Use the existing COND-01 cases as diagnostic material only; the taxonomy and mapping were authored after observing failures, and match the concepts in the cases. New, independently reviewed cases are required later.

## Review before actual inference

Review the exact [taxonomy, mapping, classification labels, and fallbacks in code](../src/praxis/need_benchmark.py) and [source scenario statements](../src/praxis/conditional_cases.py), then confirm only if you agree with the predefined observable categories and their appropriate responses. A user review is not independent external validation; no attempts to infer hidden emotions, diagnosis, or human mental state. Labels refer to **stated** requests in synthetic scenarios.

| Explicitly stated need | Prespecified route when permitted |
|---|---|
| Ordering equal values | `sort-ties` |
| Meaning of an absent value | `null-is-missing` |
| What contributes to observed count | `count-observed` |
| Total of an entirely missing group | `aggregate-null` |
| Retaining an unmatched record | `preserve-unmatched` |
| Determining relationships | `matching-keys` |
| Cannot identify the obstacle; wants help clarifying | `clarify-first` or base `clarify` |
| Wants uninterrupted time | base `wait` |
| Wants a general introductory hint | base `generic-hint` |
| Cannot classify the expressed request | base `clarify` |

If a specific rule is not authorized, the route returns a general hint, never the rule; clarification without `clarify-first` returns base `clarify`. This is a prespecified policy convention, not silent model fallback on technical error. Invalid/malformed model responses fail the trial, rather than map to uncertainty. `uncertain` is a valid explicit classifier output. Neither the classifier nor the routing table can grant authorization. The unchanged policy validates the final structured code, renders its own fixed text and enforces no-request gating. Route text and classifications are static categorical engineering evidence, not freely generated psychology.

## Compare two equal-call-budget variants

- **direct:** exactly the original plain COND-01 selector operating on the full task, learner statement and permitted confirmed principles. The model emits a validated action code.
- **need-routed:** the same local model sees only the explicit synthetic learner statement and the fixed need-category descriptions. No broad task schema, rule codes, applicability cards, case ID, expected need or scoring preference. It emits exactly one valid need category; the authored mapping then selects the authorized action. The final decision is **model-classified and deterministically routed**, not a model-generated coaching choice. In the fake mode the need category is fixed by construction, not an estimate of model classification ability.

Both arms share committed synthetic histories, authorized rule eligibility, same model/digest, temperature, generation/context limits, one chat exchange budget per request, timeout, no-request gate, and fresh sessions. Stage schema, visible information and downstream decision rule differ as a bundled architectural manipulation; a gain cannot isolate which part caused it. The router embeds semantic domain knowledge curated for these categories; a high routing score does not demonstrate the model learned new behavioral principles. It may instead demonstrate that a constrained classification plus authored policy is more effective here. No extra model call, training, generated SQL, arbitrary tools, or data retention beyond the local synthetic artifact bundle.

One repetition of 12 COND-01 cases in both variants (eight probes, three requested controls, one policy gate each) yields 24 rows, 22 requested model decisions. Randomized case blocks and paired arm order are balanced separately in probe/control strata; repeated cases are not independent. Exact source catalog hash, taxonomy descriptions, expected classification categories, map, settings and schedule are frozen in the plan before the run. Reuse the COND trial engine and private observed local transport boundary, so events carry its source benchmark engine version and new `direct`/`need-routed` variant; diagnostic plan and rows identify NEED-01 and same run ID. No changes to the shared policy, model adapter, original selectors, or event schema.

## Run

From approved repository root, with `data/` existing and output directory new:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m praxis.need_benchmark --seed 42 --output data/need-fake-42
```

After reviewing the taxonomy, expected labels and routing policy, and reconfirming your trusted local-only daemon and installed model license:

```powershell
python -m praxis.need_benchmark --mode ollama --model "qwen3:4b" --confirm-cloud-disabled --confirm-local-model-license --confirm-taxonomy-reviewed --seed 42 --repetitions 1 --timeout 180 --output data/need-local-42
Get-Content data/need-local-42/summary.json
```

Use a new directory for repeats; preserve original failures. On macOS/Linux use `PYTHONPATH=src`. No paid endpoint or model downloads. The timeout is a client/socket budget, not guaranteed cancellation of remote computation; the local daemon remains trusted and provenance is daemon-declared.

## Measures and prespecified interpretation

- Probe preferred-action accuracy and both-opposite-obstacles-correct rate, by variant; separate requested controls, no-request gates and technical failures.
- Routed classification match among observed explicit need predictions, separately on probes and controls; direct variant has no classification metric (null rather than 0). Record classified need and expected label after selection; no labels in wire input. Record route source, base fallback and final selection mechanism, and SHA of the actual attempted chat request; a hash or exchange attempt is not proof of generation.
- Paired probe difference using matched observed cases, with improved/worsened/unchanged counts, suppress comparison on missing/inconsistent model provenance. Preserve invalid or missing decisions as missing. Source case-level choices and applicability confirmation IDs remain local; no raw model prose/thinking stored.
- If observable classification succeeds and routed final selection improves without control regression, it supports exploring a modular system on **frozen unseen tasks and independently reviewed labels in a different domain**; it does not establish generalization or better learning. If classifier fails, inspect categories, ambiguity, observation-to-category errors and compare a second appropriately licensed local model before adding more coaching logic. If classification succeeds but routing degrades (e.g., unavailable specific principle), review the authored mapping and authorization constraints separately.

Fake expectation: direct first-visible selector returns 4/8 probes, routed constant `general_start` returns 0/8, by construction; it does not learn or classify. Offline tests mock HTTP and verify one chat per requested trial, exact observation-only payload, unchanged model configuration, no case label or rule identifiers in classifier input, permitted-only mapping, malformed outputs, no-overwrite behavior and suppression on unstable model identity. Live inference pending owner review and execution. No human-pilot authorization or claim of clinical usefulness.

## Owner-reported local run (2026-12-19)

After updating to main commit `a74ab87`, the owner ran NEED-01 locally with
`qwen3:4b`, seed 42, one repetition and a 180-second timeout. The console
summary reported 24 rows, 22 requested chat exchange attempts (11 per arm),
two no-request gates, zero failures, no response-model mismatches, consistent
inventory digest and server version (0.40.25). The full files and manifest
have **not** been independently audited.

| Observed measure | Direct | Need-routed |
|---|---:|---:|
| Preferred probe action | 4/8 | 8/8 |
| Both contrasting obstacles correct | 1/4 | 4/4 |
| Requested control preferred | 3/3 | 3/3 |
| Need classification match, probes | Not applicable | 8/8 |
| Need classification match, controls | Not applicable | 3/3 |
| Technical failures | 0/11 | 0/11 |
| Route fallbacks | Not applicable | 0 |

Eight matched observed probe pairs yielded a difference of +0.50 (four improved,
four unchanged, zero worsened). These results support investigating a separation
between recognizing an expressed need and choosing an authorized coaching action,
not a conclusion about classification accuracy in unknown settings. The taxonomy
and map were authored after studying these very cases; the difference is a bundled
architectural change rather than a causal estimate of any single component.
[XDOM-01](cross-domain-benchmark.md) tests portability of the architecture with
a newly authored non-SQL taxonomy and a separate pre-inference owner annotation.
