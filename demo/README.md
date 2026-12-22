# Try SYMBIOS / PRAXIS

Open [index.html](index.html) in a modern browser. This is a hands-on, standalone
introduction to reciprocal coaching for visitors who do not know Python, SQL,
AI engineering or behavioral science.

After cloning the repository, from the project root:

```powershell
Invoke-Item .\demo\index.html
```

On macOS/Linux, double-click the file or open it from your file manager. You can
also download the single HTML file from the repository and open it locally.
JavaScript must be enabled. No Python, Node, server, AI model, internet
connection, account or installed package is required to use the walkthrough.

## What a visitor experiences

Choose **Quick walkthrough**, which keeps the original single-slot exercises, or **Try a challenge** for four candidate plans per task. The challenge route uses two activities with exact durations, existing bookings, a required order and a minimum gap. Each incorrect plan violates a different constraint; the goal is to make the optional coaching useful without changing the simple controls. Difficulty and help-seeking are not yet validated or measured.

1. Try a fictional scheduling task. Request a standard hint if desired.
2. After seeing a hint, open **Was that helpful? Give the coach feedback** and
   select a response. The page proposes a prewritten coaching rule (one next
   step, underlying idea, or self-check). Confirm it explicitly or cancel the
   suggestion. Positive feedback alone grants no new rule. The first task stays
   standard; the confirmed rule is for the next coached task. If no rule is
   confirmed, the separate optional preference screen is still available.
3. Try a different scheduling task. Your confirmed preference affects a hint
   only upon request. The hint explains why it was chosen and displays the
   standard alternative for comparison. Give feedback again to propose a
   revision. Confirm it, then request another hint to see the new approach.
   Remove the preference to return to standard coaching. Prior hints cannot
   be undone; unconfirmed suggestions never change the coach.
4. Try a new task independently: there is no help button or automatic coaching.
5. See correct, incorrect, or skipped feedback for each exercise and whether
   a hint was displayed. Start over to clear the page's transient state.

Every task imposes exact durations, an allowed time window, and a
no-overlap rule; back-to-back bookings are permitted. Challenge tasks additionally
check the order and required gap between the two activities. The single-slot and
challenge routes have three distinct tasks each. The deterministic scorer
checks those constraints rather than trusting the coach. The coach choices
illustrate different forms of assistance; the exact suggested wording is
prewritten, not model-generated. The feedback-to-rule mapping is authored and
deterministic; it is not an inference about a person or a validated behavioral
classification. The initial exercise is **not** a validated
pretest, and the final exercise is **not** a validated transfer probe.

## Important boundaries

This is an educational product concept, not a replacement for the research
pipeline or a deployment of the real SYMBIOS policy/PRAXIS scorer. It has a
separate small state machine and deterministic scheduling checker. There are
no calls to Ollama, the Python event store, analytics, or any external service.
No participant records, identifiers, free-text input, timers, browser storage,
exports or telemetry are created. Choices exist solely in page memory for the
duration of the interaction; the page does not save or send them. Reloading or
starting over clears the walkthrough. The file contains answer-checking logic,
which is inspectable in the browser. It is not appropriate for blinded testing
or human data collection.

This fixed sequence and differing tasks cannot establish acquisition, retention,
causal effects, comparative model accuracy or generalization. Do not report
individual walkthrough outcomes as scientific results. Existing synthetic and
real-model benchmarks remain separate and unchanged; an actual human study
requires the protocol's separate review and consent gates.

## Developer verification (optional)

Node.js 18+ is only required for the tests, not the walkthrough:

```sh
node --test demo/test_walkthrough.js
```

Tests cover valid and invalid slots and multi-activity plans, order, gap,
no-overlap boundaries, authorization and
revocation, feedback gating, explicit confirmation and cancellation, revising
a confirmed rule, requested-only assistance, independent-task gating, missing scores,
reset behavior, script hashes, and event wiring through a small DOM contract
harness. The latter does not substitute for a real-browser visual, keyboard or
screen-reader review. The single HTML file includes a restrictive content
security policy; if you edit either inline script, recompute its SHA-256
base64 CSP hash before committing.

Suggested owner review: at desktop and mobile widths, try each route and complete the three tasks
with keyboard navigation only; give feedback after a hint, cancel one proposed
change, confirm another, and revise or revoke it on the second task. Verify
the coach's hint changes only after explicit confirmation and request,
the independent task gives no hints, and restart clears all results. Make sure
a first-time visitor understands the central question before viewing the
research reports.
