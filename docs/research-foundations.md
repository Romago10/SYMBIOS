# From behavioral and psychological research to practical design

This is an initial reading guide and design log, not an exhaustive literature review. It uses selected primary passages and available paper abstracts. Sources are linked rather than copied into the repository. No model training occurred. Treat a proposed mechanism as a hypothesis until a suitable comparison supports it.

The owner's question is not simply whether an AI can respond well to a request. It is how coaching could adapt when a learner cannot yet articulate what they do not understand, while increasing independent capability rather than dependency.

## Reading map

| Author and source | Idea worth testing here | Concrete design implication | Limit |
|---|---|---|---|
| B. F. Skinner, [*Science and Human Behavior* (1953), ch. III, pp. 23–42, esp. p. 35](https://www.bfskinner.org/wp-content/uploads/2014/02/ScienceHumanBehavior.pdf#page=40); [*Teaching Machines* (1958)](https://www.bfskinner.org/wp-content/uploads/2014/02/teaching-machines-1958.pdf) | Examine relations between behavior and its conditions; arrange active practice and manageable steps. | Log task, attempt, observable result and help separately; ask a brief check; measure later unassisted performance. | Historical functional analysis and programmed instruction do not establish this system's effectiveness. A correct answer or approval is not itself proof of reinforcement. |
| Baer, Wolf & Risley, [*Some current dimensions of applied behavior analysis* (1968)](https://pmc.ncbi.nlm.nih.gov/articles/PMC1310980/) | Behavioral, analytic, technological, conceptually systematic and generalizable procedures (alongside applied and effective dimensions). | Define reproducible event/response measures; specify intervention exactly; evaluate on new tasks and later opportunities. | A small synthetic diagnostic is not demonstration of all seven dimensions or an ABA intervention. |
| Iwata et al., [*Toward a functional analysis of self-injury* (1982; reprinted 1994)](https://pubmed.ncbi.nlm.nih.gov/8063622/) | Systematically varying conditions can help distinguish relations that mere descriptive observations cannot establish. | Hold the initial error constant in hypothetical cases and examine competing observable skill explanations; later test candidate coaching strategies against a baseline. | Clinical study; only the logic of distinguishing alternatives informs the project. Do not import clinical procedures, infer behavior function, or classify learners from educational errors. |
| Carl Jung, [*Psychological Types* (1921; English 1923), ch. X](https://psychclassics.yorku.ca/Jung/types) | Intuition in Jung's theory involves perception of possibilities, not just known facts; he explicitly discusses its potential to project into the object. | Generate several possible explanations, including an alternative to the first impression; check them against independent observations. | Historical conceptual lens, not a validated model of learning needs, personality typing, or evidence that AI has intuition or inner experience. |
| Sigmund Freud, [*A General Introduction to Psychoanalysis* (lectures 1915–17, English translation)](https://www.gutenberg.org/ebooks/38219) | Freud's writings raise the question of whether conscious reports exhaust what shapes behavior. | Don't require the learner to name the missing skill; enable a brief observable check when they request investigation. | Historical and contested theories, not permission to infer hidden memories, unconscious motives, resistance, or diagnoses. Self-report limits also have modern metacognition research independent of Freud. |
| John Dewey, [*How We Think* (1910)](https://www.gutenberg.org/files/37423/37423-h/37423-h.htm) | Reflective inquiry moves from a felt difficulty through problem definition and possible explanations to testing. | Make the hypothesis/check/revision loop visible, and let the owner challenge what evidence would change a decision. | Philosophical and educational foundation, not a validation study of this prototype. |
| Wood, Bruner & Ross, [*The role of tutoring in problem solving* (1976)](https://doi.org/10.1111/j.1469-7610.1976.tb00381.x) | Scaffolding a task by helping with parts outside the learner's current ability. | Offer narrowly scoped assistance; stop short of the answer and check what the person can do alone. | Study of children in a particular tutoring task; broader transfer is an open question. |
| John Flavell, [*Metacognition and cognitive monitoring* (1979)](https://eric.ed.gov/?id=EJ217109) | Monitoring cognition is itself a process with limitations. | When the learner cannot identify the obstacle, offer a tiny test of a prerequisite (with permission); separately compare self-assessment against independent performance in future studies. | Conceptual model of metacognition; neither a diagnostic nor proof that a learner has poor awareness. |
| Chi et al., [*Self-explanations: How students study and use examples in learning to solve problems* (1989)](https://doi.org/10.1207/s15516709cog1302_1) | Learners differ in self-explanation and monitoring while studying worked examples. | A future probe could ask for an explanation or prediction before supplying the answer; compare later transfer. | Findings in particular example-learning settings, not a universal rule or a validated rubric for AI interpretation. |

Skinner and Freud/Jung represent distinct and often conflicting explanatory traditions. We are not claiming a synthesis of their theories is empirically established. The historical depth-psychology ideas suggest questions; the observable learning and behavioral literature informs how to test them. Keep reports of subjective experience distinct from task evidence; neither dismiss the former nor infer it from the latter.

## Describe, predict, control

- **Describe:** separate the observable task conditions, response, result and coaching history. Distinguish from inferred cause.
- **Predict:** identify a limited forecast that could be wrong (e.g., if missing the rule is the main obstacle, the rule-access check may fail). State alternatives and missing observations; validate on new examples.
- **Control:** in the research sense, evaluate whether deliberately varying an agreed coaching condition reliably changes a relevant measured outcome. In this project the learner controls the goal and permissions. Never equate compliance with learning, or use covert reinforcement, withholding necessary help or diagnosis. No such causal experiment is implemented in HYP-01.

## Working together as owner and AI collaborator

The project should develop the owner's skills as well as its code. Proposed default for future project sessions (owner can change or decline it):

1. **Orient.** State the behavioral question, current system boundary, and what evidence would change our minds before coding. Surface a relevant technique the owner may not know, if it is genuinely useful.
2. **Hypothesize separately.** Before observing benchmark results, ask the owner for their prediction, rationale, and an alternative explanation. Don't present the model's answer first when doing blinded review.
3. **Build small.** Work on an isolated branch; use tests, exact frozen artefacts, and local inference if authorized. Explain the purpose of unfamiliar commands, files, and error messages. Preserve the owner's unrelated work.
4. **Teach back.** For important architectural decisions, ask the owner to explain the intended behavior in ordinary language, or predict what a small code change does. Offer a short exercise, not a quiz on every command. The owner decides whether to attempt it or receive an explanation.
5. **Challenge.** Look for counterexamples, confounding, alternative designs, and ambiguous labels. Agree on measurable acceptance criteria. Keep contrary results as well as successes.
6. **Review.** Show what changed, test evidence, remaining uncertainties, and a choice of next steps. The owner approves scope changes and merges. The assistant should not imply it has learned new model weights or acquired personal intuition.

A reusable research-to-design decision card:
- Question and primary source (edition, passage or DOI).
- What the source actually supports (historical concept, observational study, experimental finding, etc.).
- Separate proposed implementation or design hypothesis.
- Observable outcome / counterexample; baseline and held-out check where appropriate.
- Decision, limitations, and owner confirmation; link to issue or commit.

One small exercise: choose two lab cases before revealing their replies. Predict what evidence would make you choose a different coaching action from the one suggested. After testing, propose exactly one change to the check or the policy, explain why, and name a counterexample. This uses your ABA experience in the project's engineering rather than only running commands.

Next readings to review selectively: Skinner's *Verbal Behavior* and *The Technology of Teaching*, Bandura's work on observational learning, Vygotsky's writings on development and instruction, and Rogers' person-centered approach as a lens on learner agency. Review primary sources and subsequent empirical/review literature before turning those ideas into features.
