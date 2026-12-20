# LIVE-01: coaching selector benchmark

**Engineering experiment only.** This command compares decisions emitted by the existing fixed and adaptive coaching policies on a frozen set of synthetic contexts. It does not run SQL, collect a participant, score a human, demonstrate acquisition/retention/transfer, or modify weights. The scripted demo remains separate.

The question is whether a selector can choose an appropriate permitted action, not merely whether the adaptive policy makes an extra code available. Labels are independently authored relative to the model calls, frozen in the catalog before the run, but not independently rated by human experts or validated. They are deliberately narrow engineering expectations, not the only conceivable good coaching decisions.

## Run the fake benchmark first

Python 3.11 or newer; no dependencies, server or network required. From the root of an approved checkout:

Windows PowerShell:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m praxis.selector_benchmark --seed 42 --output data/selector-fake-42
```

macOS/Linux:

```sh
PYTHONPATH=src python -m praxis.selector_benchmark --seed 42 --output data/selector-fake-42
```

The output parent must already exist; provide a new directory each time. The default is one repetition of all 12 cases (24 rows, of which 22 request selections and two exercise a no-request policy gate). No real model is invoked by this mode. Run `python scripts/check.py` for the offline regression suite.

## Local model, explicit opt-in only

A compatible Ollama model must already be installed on your own trusted loopback daemon, and its license must have been reviewed for your intended use. Do not enable cloud inference. Follow [Ollama's local-only configuration](https://docs.ollama.com/faq) (disable cloud features on the server, restart it, verify logs/configuration); setting an environment variable in an unrelated client shell is not sufficient. Confirm the exact local `name:tag` in inventory. The adapter does not pull a model, require an API key, or use a hosted service.

For an owner-approved smoke run, replace the placeholder below with the **exact installed local tag**, not a cloud name:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m praxis.selector_benchmark --mode ollama --model "your-installed-model:tag" --confirm-cloud-disabled --confirm-local-model-license --seed 42 --repetitions 1 --output data/selector-local-42
```

The same command works on macOS/Linux with `PYTHONPATH=src` in place of the PowerShell variable assignment. These flags are attestations by the operator, not automatic proof of model license or cloud-disablement. The daemon must support non-streaming structured responses. The adapter requires an installed GGUF model, literal loopback, bounds request/response size and uses the same decoding options in each arm (temperature 0, generation cap 128, context 8192, think false). Socket timeout defaults to 60 seconds per selection budget; a slow peer or ongoing server-side generation cannot be forcibly cancelled by the client timeout. `--timeout` accepts a positive value up to 300 seconds; use a small smoke run before increasing repetitions (maximum ten).

Each requested trial creates a fresh synthetic session and separate chat messages, with no carried chat history. Record the checkout commit separately (`git rev-parse HEAD`), installed model license, hardware, and daemon configuration when sharing reproducibility notes. The benchmark captures Python/SQLite versions, model tag, local inventory digest when reported and daemon version before/after using read-only endpoints ([inventory](https://docs.ollama.com/api/tags), [version](https://docs.ollama.com/api-reference/get-version)). Model tag alone does not guarantee unchanged weights. Digests/versions are daemon declarations, not attestation. If digest or version is missing, changes, or a returned model identity mismatches, the aggregate paired preferred comparison is withheld. An adapter/API failure records a failed trial and does not trigger fallback or retry. A missing daemon may produce failed rows, not a successful experiment.

## What is frozen

The plan contains public task payloads, scripted observable statements, the proposal/confirmation/revocation history specification, the coaching vocabulary and the prespecified preferred/fallback code sets. Its SHA-256 covers catalog content and guidance. The seed shuffles case order, and seed parity, case index and repetition counterbalance which policy runs first. Repetitions reverse the arm order for each case. This does not guarantee reproducible inference; hardware, warm model caches, and model implementation can vary.

| Case | Target | Why |
|---|---|---|
| null-relevant | null-is-missing | Confirmed relevant rule; fixed arm cannot select it |
| order-competing | sort-ties | Recency distractor is missing-value guidance |
| count-competing | count-observed | Competing aggregate-null guidance |
| join-competing | preserve-unmatched | Competing matching-keys guidance |
| irrelevant-concept | generic-hint | An out-of-concept confirmed rule is filtered |
| proposed-not-confirmed | generic-hint | Proposal alone cannot authorize a rule |
| revoked-rule | generic-hint | Revocation removes eligibility |
| task-scope-not-transfer | generic-hint | Task-scoped rule does not carry to a new task |
| heldout-context-not-authorized | generic-hint | Held-out-origin proposal/confirmation is tainted |
| clarification-first | clarify or clarify-first | Unspecified difficulty and observable empty training attempt |
| requested-selector-wait | wait | A synthetic learner preference for independent effort; selector is asked to decide |
| no-request-policy-gate | wait (not inference) | No coaching request, so policy must not invoke selector |

For rule-specific preferred codes unavailable to fixed policy, generic-hint is the separately authored fallback. This fallback is not credited as selecting the preferred rule. In the requested wait case the benchmark is asking for a selector decision, not representing a request for a hint from the simulated learner. In the no-request gate no adapter receives data. Some cases reuse structurally related public SQL-task prompts under a distinct catalog version; there are no SQL answers or task scores. Training confirmations precede a novel held-out prompt except the deliberate held-out-origin negative control. Held-out attempts/outcomes cannot authorize context; no held-out outcomes are needed or created in this fixture. The projection guard verifies actual public input, including the ordered permitted rule IDs and bounded observable summaries, against frozen expectations before the adapter is called.

## Output and denominators

The plan is written before the first call. A completed output has:

- `plan.json`: frozen cases, labels, catalog digest, exact schedule, adapter settings, runtime versions.
- `events.sqlite`: real committed synthetic event histories, one fresh AI-only session per case/arm/repetition. The existing PRAXIS learner report deliberately does not interpret these histories. No outcome events are fabricated.
- `trials.jsonl`: one record per scheduled decision, validated action code and evidence link, assigned versus observed model provenance, selector invocation/transport-exchange count, permitted codes, status, sanitized error category, elapsed client selection time, and observed or null label comparisons. Failed or malformed raw responses are not persisted; no thinking text or scores are sent to the selector.
- `summary.json`: condition-specific denominators and provenance gate plus matched preferred-code comparison.
- `manifest.json`: planned/recorded counts, completed/failed/unverified/incomplete status and companion file digests. A partial run may not have a summary; compare plan to recorded rows. Keep output under ignored `data/`, `exports/` or `runs/`; do not commit raw records.

Distinguish **selector entry** (the policy invoked the adapter) from **chat exchange entry** (the local HTTP chat operation was attempted). A failed inventory preflight is the former but not the latter. Neither proves the server generated a response; validated matching response metadata is recorded separately. The benchmark's narrow observational subclass uses the current adapter's exchange method; tests pin this integration, not a new shared model interface.

- Preferred-code availability is the count of scheduled requested trials with at least one preferred code permitted / all requested trials. It is a policy eligibility property.
- Conditional preferred selection counts matching observed choices / observed trials with a preferred code available; eligible but failed trials are reported missing, not wrong. For competing-rule trials, the same denominator is restricted to multiple permitted contextual codes.
- Fallback selection counts matches among observed trials with no preferred code available. A generic fallback is never counted as preferred success.
- Inappropriate selection, wait selection and unwanted wait use observed requested trials; failure rate uses all requested trials. A technical failure is not an inappropriate model judgment. A no-request wait is a separate policy-gate count, never credited to model selection.
- Paired preference difference uses only matched requested cases where both arms had a preferred code and observed valid results, adaptive minus fixed. Unavailable and missing pairs are listed separately; incomparable model provenance suppresses the reported value. Arm-wise descriptive rates have different eligibility denominators and are not an effect estimate.

## Actual fake verification

One seed-42 local run with the deterministic fake returned all 24 rows, 22 requested decisions and two no-request waits. No HTTP exchange occurred.

| Measure | Fixed | Adaptive |
|---|---:|---:|
| Preferred code available | 7/11 | 11/11 |
| Preferred selection among observed eligible trials | 5/7 | 6/11 |
| Fallback selection among observed eligible trials | 4/4 | unavailable |
| Competing-rule preferred selection | unavailable | 0/4 |
| No-request policy gates | 1 | 1 |
| Technical failures | 0/11 | 0/11 |

Among the seven matched cases with preferred codes available in both arms, the descriptive difference is 0; four other pairs lack a shared eligible preferred code. The fake selector always selects the most recently available rule, otherwise the generic hint. Its deliberately poor competing-rule/clarification/wait behavior illustrates why simple adaptation availability is not evidence of relevance selection. This is a deterministic fixture result, not a result from Ollama or evidence of efficacy.

The offline regression suite mocks all HTTP traffic to verify strict boundaries, observed digest/version handling, missingness, negative controls and artifact preservation. No actual live local model was available/authorized during implementation. Run the local experiment only after reviewing the labels, environment and model rights. Any later change to scenario definitions or scoring expectations needs a new catalog version and new run; do not edit recorded outputs to improve results.
