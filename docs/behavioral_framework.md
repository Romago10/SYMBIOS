# Behavioral measurement

Observe behavior and outcomes rather than inferring private mental states. An assistance event may be an antecedent to a subsequent learner response; its effect is empirical, not assumed to be reinforcement.

Operational definitions:
- Immediate task accuracy: correct scored attempts / eligible attempts during assistance.
- Independent accuracy: correct scored unaided probe tasks / completed eligible probes; report missing separately.
- Acquisition: change from pre-probe to post-probe on matched skill items, not evidence of mastery alone.
- Transfer: unaided accuracy on held-out structurally related tasks.
- Retention: unaided performance at a prespecified later interval; unavailable until measured.
- Prompt use: number and levels of assistance events per completed task; do not infer dependence solely from request frequency.
- Error recovery: eligible erroneous attempts followed by correct independent attempt before new assistance.
- Calibration: mean Brier score for preregistered probabilities matched to binary verified outcomes; lower is better.
- Complementarity: joint accuracy minus max(human-only, AI-only accuracy) on comparable tasks; report time/cost separately.

Do not aggregate incomparable phases into one intelligence score. Report counts, denominators, missingness and uncertainty. Causal conclusions require an appropriate design; self-pilot is descriptive.

## Evidence labels for reporting

- A repeat of a practice prompt measures repeat-task performance, even if no hints are given. For transfer, use a distinct, structurally related held-out probe. A hint delivered during a probe disqualifies that observation from the unaided denominator; report it as an assisted or protocol-deviation observation, not as a failed unaided probe. Record prompt delivery and why an outcome was missing instead of converting it to zero.
- A shorter assisted completion time, fewer prompts, an improved synthetic learner score, and a verified policy change are distinct observations. A policy replay can establish that confirmed or revoked context changes the assistant's behavior; only human unaided observations can bear on human skill acquisition.
- For complementarity, compare like-for-like tasks and scoring, keep fixed/adaptive policy conditions identified, and report the underlying three accuracies and their denominators. An unmatched or missing comparator makes the contrast unavailable, not zero.
- Following a correct prediction about the assistant's behavior is observable evidence of calibration for the stated outcome. It does not establish access to the learner's mental state or a full shared mental model.

Research examples and the distinction between repeated performance and transfer are documented in [the research landscape](research.md).
