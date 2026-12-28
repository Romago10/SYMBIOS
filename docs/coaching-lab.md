# LAB-01 — Coaching decision lab

This is the first small engineering slice of the reciprocal learning laboratory.
It is a separate, interactive terminal sandbox, not a replacement for the
[browser walkthrough](../demo/README.md), the existing benchmark, or the
experimental protocol. One fictional scheduling task is used throughout.

The initial XDOM-01 owner-reported run on Qwen3 4B returned 24 rows without
technical failures. Direct selection versus need routing matched the authored
probe criteria on 8/8 versus 7/8 requests, and the authored control criteria on
1/3 versus 3/3. Those small synthetic counts are not estimates of human learning.
Here we explore what a proposed versus confirmed coaching preference permits in
practice, rather than further optimizing those already observed cases.

## Laptop: start with the offline lab

No model, package installation, network, GPU or new output files are needed.
From the repository root in PowerShell:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m praxis.coaching_lab
```

On Linux/macOS, use `PYTHONPATH=src python -m praxis.coaching_lab`.
Each numbered option represents an authored fictional learner request.
The lab displays permitted actions, the decision, its source, and a prewritten
hint (if one is delivered). It deliberately does not generate a solution.
All choices are transient; the lab is not measuring your behavior.

Try this design review:

| Enter | Observe |
|---|---|
| `2` | Learner asks why; no principle preference confirmed, so clarify. |
| `p`, then `1` | Propose "Explain the idea". |
| `2` | The proposal has no effect yet. |
| `c`, then `2` | Confirm it, then explicitly request guidance; the authored principle hint appears. |
| `3` | The learner asks for one next step, but that action is not confirmed. The offline rule clarifies instead. |
| `p`, then `2`, then `x` | Consider another preference and cancel it; old confirmation remains. |
| `p`, then `2`, then `c`, then `3` | Confirm a replacement and request the new guidance. |
| `6`, then `7` | Explicit pause and no-request both withhold help, before inference. |
| `r`, then `3` | Remove the confirmed preference; clarification is back. |
| `q` | Exit; no session is retained. |

The laptop mode uses an authored request-to-action mapping, not an AI predictor.
It intentionally exercises the same routing and authorization logic regardless of
the strategy flag. Its outputs are **not** an AI accuracy comparison.

Questions for shaping the next prototype (informal product feedback, not
research annotations):

- If the learner asks for a single next step but previously confirmed
  conceptual guidance, should we ask them to clarify, allow a one-time
  override, or propose a durable preference change?
- What should an assistant do when the learner requests no help, but their
  previous preference would suggest an intervention?
- Which parts of the decision explanation are useful to a nontechnical person?

## Desktop: same lab, real local model

After confirming the installed model's license and a trusted loopback-only
Ollama daemon with cloud functionality disabled, run:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m praxis.coaching_lab --mode ollama --model "qwen3:4b" --confirm-cloud-disabled --confirm-local-model-license --strategy direct
```

To compare the other decision mechanism, restart the lab with
`--strategy need-routed`. Reproduce the same menu sequence. This is an
interactive demonstration, **not** a matched, predeclared experiment.
`direct` chooses an authorized action; `need-routed` classifies the expressed
request and then applies the authored route/fallback. A model can select an
unhelpful permitted action, or misclassify a request. No-request and explicit
pause bypass both mechanisms. Proposed, cancelled, replaced and removed
preferences cannot add an unauthorized action. Confirming a preference never
causes unsolicited coaching. Only one session preference is active.

The live path reuses the experimental XDOM wire format and existing strict
local Ollama transport/response validation (one bounded chat exchange per
requested decision, no retries, model pull, cloud or tool execution).
Only the fixed fictional task/request and allowed actions (direct) or fixed
request/taxonomy (need-routed) enter the model; no arbitrary operator text,
answer key or reference label. Model prose is never rendered. The lab displays
the selected action, response model tag and daemon-reported inventory digest
if available; it does not claim the digest is an independent attestation.
Failures are visible and do not result in a fake substitute.

This sandbox does not call the normal event store or instantiate any participant
record; it writes no data files and has no telemetry or export function.
In live mode the trusted local daemon receives synthetic inputs and may keep
its own operational logs. Do not use this as a human-subject study, add private
inputs, or treat the displayed output as scientific evidence. Actual efficacy,
independent scoring of novel task performance, cross-session memory, and a
participant runner remain future work subject to the protocol's separate gates.

## Two computers, one codebase

GitHub is the handoff point for **publicly reviewable source code and docs**.
Keep a clone on each computer. Run `git status --short --branch` before
switching branches. If it shows uncommitted changes, review and handle them
before moving on; never reset or overwrite local work.

To preview this PR from either machine (clean checkout):

```powershell
git fetch origin
git switch --detach origin/feat/issue-40-coaching-lab
$env:PYTHONPATH = "$PWD\src"
python -m praxis.coaching_lab
```

If you want to make your own changes, create a separate branch from that preview
once, not on the assistant's PR branch:

```powershell
git switch -c work/coaching-lab-review
# Edit and test reviewed project source or documentation.
git status --short
# Stage named files only, after reviewing their contents. Example:
git add docs/coaching-lab.md
git diff --cached
git commit -m "Review coaching decision lab"
git push -u origin work/coaching-lab-review
```

On the other computer (first checkout of this branch, clean working tree):

```powershell
git fetch origin
git switch --track origin/work/coaching-lab-review
```

After the first checkout, start work on that branch with
`git pull --ff-only`; finish with a reviewed commit and `git push`.
If either command reports divergence, stop and reconcile the branches;
don't force push. Keep `main` for approved merges. When the PR merges, use
`git switch main` and `git pull --ff-only` for the latest approved version.

Git does not transfer the installed Ollama weights, environment variables or
ignored local `data/` artifacts. They stay on the machine that owns them.
Do not put review files, trial output, SQLite databases, personal notes,
credentials, model weights or private work in GitHub. If a static private
file genuinely needs handoff, transfer it through your existing private
channel or local network; do not sync a live database or the entire Git
working directory with a file sync tool. Keep source and local artifacts separate.

## Verification

```powershell
python -m unittest discover -s tests -p "test_coaching_lab.py" -v
```

Tests exercise the authorization gate, changes/cancellation/revocation,
pause/no request, fake routing, model configuration, synthetic wire projection,
strict transport response and routing, CLI flow, and visible failures.
The model exchanges are mocked for offline tests; a real owner-run desktop review
is still required.
