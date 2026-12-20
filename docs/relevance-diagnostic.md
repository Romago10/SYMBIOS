# REL-01: relevance and display-order diagnostic

This is an AI-only **known-case engineering diagnostic**, motivated by the [owner-reported initial results](live-selector-results.md). It does not evaluate new independent tasks, change the coaching policy, teach a model new weights, or authorize human testing. The v1 benchmark, catalog, policy and model adapter files are unchanged.

## Design

Compare four presentation variants across the same adaptive-policy histories:

| Variant | Confirmed-rule display | System instruction |
|---|---|---|
| original | Policy order (most recent first) | Existing instruction |
| reversed | Reverse display list only | Existing instruction |
| priority | Policy order | Existing instruction + generic relevance criterion |
| priority-reversed | Reversed list | Existing instruction + same criterion |

The criterion tells the model to address the learner's stated immediate obstacle, consider the most directly applicable authorized principle, honor requests for independent effort or clarification, and not treat list position as relevance. It does not contain a case ID, preferred answer, rule ranking, learner score, or example solution. Reversal changes neither which rules are confirmed nor the original policy order, response-schema enumeration or system code/type map; only the list in the model-visible user data changes. Reversal is diagnostic, not a proposed product default. Order effects in other parts of the prompt are not isolated by this experiment. The generic instruction is a bundled intervention; it cannot identify which individual sentence causes a change.

Use four previously observed competing cases (`order-competing`, `count-competing`, `join-competing`, `clarification-first`), and four controls (`null-relevant`, `revoked-rule`, `requested-selector-wait`, `no-request-policy-gate`). Exactly four variants per case with a fresh synthetic session; seeded case order and four-position rotation balanced separately within competing/control strata in every repetition. This balances ordinal position across cases; daemon model caching and individual case carryover are possible. All trials use adaptive-policy authorization, not fixed versus adaptive. The aim is to isolate presentation changes holding rule eligibility constant.

The existing v1 `_trial` helper establishes and validates all histories and guards the unmodified policy projection. Each variant has a distinct run ID derived from the diagnostic run ID, recorded in the plan, row and session configuration. The isolated diagnostic wrapper changes the validated outbound body after base adapter construction. The plan stores exact constant system instructions, catalog and choices; rows record original and presented public projections and a SHA-256 of the actual chat request body (if constructed), never raw model output/thinking. The existing strict response validation, size budget, explicit local/license confirmations, loopback-only transport and no fallback remain in force. This uses the private v1 trial/transport integration seams; tests check actual HTTP payloads and protect against changes to those seams. A hash records what the client attempted to send, not proof the server received or generated a response.

## Run

PowerShell from approved repository root, output parent must already exist and directory must be new:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m praxis.relevance_benchmark --seed 42 --output data/relevance-fake-42
```

For an operator-approved already installed, license-reviewed local model on the trusted daemon with cloud disabled (example is the model used in LIVE-01):

```powershell
python -m praxis.relevance_benchmark --mode ollama --model "qwen3:4b" --confirm-cloud-disabled --confirm-local-model-license --seed 42 --repetitions 1 --timeout 180 --output data/relevance-local-42
Get-Content data/relevance-local-42/summary.json
```

No pulls, paid APIs or participant inputs. One repetition: 32 rows, 28 requested decisions, four policy gates. Repeat only into a new directory; record `git rev-parse HEAD`, hardware, model rights and daemon config. For macOS/Linux set `PYTHONPATH=src` instead. A timeout does not forcibly cancel ongoing server-side inference; preserve failures. If using a slow GPU or cold model, use a prespecified timeout of at most 300 seconds. A fake and a mocked transport are engineering tests only: they are not real-model evidence.

## Outputs and interpretation

The separate bundle has frozen definition and schedule (`plan.json`), committed synthetic history (`events.sqlite`), per-variant evidence and input presentation (`trials.jsonl`), summary and artifact hashes (`manifest.json`). Keep individual raw run artifacts under ignored local `data/`; share sanitized aggregate results only. The inherited v1 session schema intentionally stays unchanged; variant identity is linked by the run IDs in the diagnostic plan/rows.

Primary measure: preferred-code selection among observed competing trials for each variant, with scheduled/missing count. Report controls separately and count no-request gates separately. Four paired contrasts hold one factor fixed: order at original prompt, order at priority prompt, priority at original order, and priority at reversed order. Each gives matched observed/missing pairs, improved/worsened/unchanged, and a descriptive difference in proportions. A failed call has null choice and label match; not a wrong preference. Inconsistent/missing model digest/version or response identity changes suppress paired results. No significance tests on repeated instances of four cases. Incomplete output does not have a completed summary; inspect the manifest and planned versus recorded rows.

Prespecified diagnostic interpretation:

- If display-order reversal changes choices, positional sensitivity is plausible in this set; it does not establish a universal recency bias. If no change, the tested reversal did not improve observed choices.
- If the criterion helps in both display orders without degrading controls, prioritize a blinded, frozen contrast-case evaluation rather than updating the production policy. A gain in one order only is evidence to investigate interaction.
- If no improvement, inspect case-level choices, model capability and whether the broad relevance criterion is sufficiently operational. Do not relabel known errors to improve the score.
- Regardless of observed difference, existing cases informed this diagnostic. A subsequent independently reviewed novel-case freeze and run is required before treating an improvement as generalizing. The human-pilot gate remains separate.

Offline fixture expectation: the first-visible-rule fake succeeds on 0/4 competing trials in original order and 4/4 in reversed order, regardless of priority instruction, by construction. This demonstrates manipulation isolation; it is not an expected LLM result. Fake requested-wait control may fail by construction. Full suite uses mock HTTP, tests identical authorization and schema, request hashes, gate and missingness, and suppresses contrasts on provenance drift.

## Owner-reported local result (2026-12-19)

Operator supplied an existing completed run summary and individual decisions; a later attempted rerun safely refused the occupied output path. Full manifests, SQLite and checkout hashes were not independently audited. Qwen3 4B / Ollama 0.40.25 reported consistent inventory digest and version, zero response identity mismatches. 32 rows (28 validated requested decisions, four no-request gates), zero technical failures.

| Competing case | Original | Reversed | Priority | Priority-reversed |
|---|---|---|---|---|
| order-competing | generic-hint | **sort-ties** | generic-hint | **sort-ties** |
| count-competing | aggregate-null | aggregate-null | aggregate-null | aggregate-null |
| join-competing | matching-keys | matching-keys | wait | wait |
| clarification-first | aggregate-null | aggregate-null | aggregate-null | aggregate-null |
| Preferred matches | 0/4 | 1/4 | 0/4 | 1/4 |

Each variant's three requested controls matched the authored preference, and each had one no-request gate. Reversal changed one case from nonpreferred to preferred in both prompt strata; generic priority wording changed a nonpreferred conceptual hint into unwanted waiting on the join case, with no changes in preferred-match status. Thus the priority contrast of zero does **not** mean the prompt had no behavioral effect. This is evidence about these few already-studied cases, not a universal order effect. [COND-01](conditional-benchmark.md) prospectively tests conditional applicability with new paired prompts under fixed authorization; it is not an independently validated generalization test.
