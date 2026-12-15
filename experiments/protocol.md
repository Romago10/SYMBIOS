# Pilot protocol (draft, not preregistered)

Primary engineering hypothesis: verified contextual corrections improve task accuracy on held-out tasks requiring the same contextual rule. Primary human research hypothesis (exploratory): reciprocal assistance improves unaided transfer compared with fixed assistance.

1. Create matched synthetic SQL task sets with explicit rules, frozen scoring keys, seeds, difficulty and disjoint training/probe tasks. Keep answer keys inaccessible to policies. Use different scenarios with matched concepts; avoid repeated answer memorization.
2. AI-only comparison: same fixed model, configuration, prompts and token budgets except confirmed context availability. Counterbalance order; reset context between conditions; repeat seeds; report matched per-task accuracy and failures.
3. Optional consenting adult self-pilot: pre-probe unaided; matched training blocks with fixed conceptual assistance vs adaptive assistance; post and transfer unaided; later retention if feasible. Randomize/counterbalance task sets and condition order; record prior SQL skill, carryover and deviations. Never claim that a person can be blinded to their assistance condition.
4. Store predictions before outcomes, interventions, correction evidence, task scores, elapsed time and missingness. No sensitive data or recordings required.
5. Report per-condition counts, effect estimates/descriptive differences, time and error rates; no population inference from one participant. Synthetic runs validate engineering only, not human learning.
6. Freeze protocol and task versions before collection. Larger human research requires appropriate consent, data protection and ethics review as applicable.

Stop if participant wishes to stop, system leaks answers, scores are invalid, or budget would be exceeded. Label failures and incomplete trials; do not silently exclude them.
