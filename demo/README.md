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

1. Try a fictional scheduling task. Request a standard hint if desired.
2. Choose a coaching preference (one next step, underlying idea, or self-check)
   and explicitly confirm it, or keep standard coaching.
3. Try a different scheduling task. The confirmed preference affects a hint
   only upon request; a side-by-side comparison shows the standard hint for
   context. Remove the preference to return to standard coaching. The page
   does not rewrite what has already been shown.
4. Try a new task independently: there is no help button or automatic coaching.
5. See correct, incorrect, or skipped feedback for each exercise and whether
   a hint was displayed. Start over to clear the page's transient state.

All three tasks impose an exact duration, an allowed time window, and a
no-overlap rule; back-to-back bookings are permitted. The deterministic scorer
checks those constraints rather than trusting the coach. The coach choices
illustrate different forms of assistance; the exact suggested wording is
prewritten, not model-generated. The initial exercise is **not** a validated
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

Tests cover valid and invalid slots, no-overlap boundaries, authorization and
revocation, requested-only assistance, independent-task gating, missing scores,
reset behavior, script hashes, and event wiring through a small DOM contract
harness. The latter does not substitute for a real-browser visual, keyboard or
screen-reader review. The single HTML file includes a restrictive content
security policy; if you edit either inline script, recompute its SHA-256
base64 CSP hash before committing.

Suggested owner review: at desktop and mobile widths, complete the three tasks
with keyboard navigation only; try each preference, skip and revoke; verify
the second coach's hint changes only after explicit confirmation and request,
the independent task gives no hints, and restart clears all results. Make sure
a first-time visitor understands the central question before viewing the
research reports.
