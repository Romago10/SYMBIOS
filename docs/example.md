# Inspect an actual synthetic coaching trace

Seed 42, main commit `f4e1ab5317fd739faeca87822be14499f8d78d9a`, rerun locally with the documented demo command. The completed output consisted of 148 committed events across two synthetic sessions. Both used `fake-rule-selector-v1` with `model_backed=false`. No human or local LLM participated.

The fixture presents a SQL filtering task where the learner must distinguish missing values. The scripted learner's first submission is incorrect. Each condition observes the same proposed coaching rule, followed by a separate simulated human-role confirmation. The fixed policy does not retrieve confirmed context, whereas the adaptive policy can.

## Same task, two policies

These sequence numbers are within each corresponding session (not across sessions). The example is a summary of the actual records, not raw data or a screenshot.

| Seq | Committed event | Fixed condition | Adaptive condition |
|---:|---|---|---|
| 11 | Task presented | filter-null-training | filter-null-training |
| 13 | Attempt 1 | Scripted SQL | Scripted SQL |
| 14 | Independently scored outcome | Incorrect | Incorrect |
| 15 | Correction proposed (task scope) | null-is-missing | null-is-missing |
| 16 | Correction explicitly confirmed | References #15 | References #15 |
| 17 | Requested conceptual hint | generic-hint | null-is-missing |
| 17 | Prior evidence references | #13 | #13, #16 |
| 19 | Scored retry | Incorrect | Correct |

The proposal itself is not authorization. In the adaptive condition, recorded evidence traces the coaching choice to the confirmed rule. The model boundary receives public task information and the minimal attempt summary, not the score or private scoring key.

## Whole-run results

| Metric | Fixed | Adaptive |
|---|---:|---:|
| Observed training accuracy (attempts) | 4/12 | 6/12 |
| Observed unaided transfer accuracy (tasks) | 4/5 | 4/5 |
| Eligible transfer tasks | 6 | 6 |
| Unobserved transfer correctness | 1 | 1 |
| Acquisition / retention | Not collected | Not collected |

The transfer denominator contains five observed completed tasks. The sixth is explicitly missing due to the scripted row limit, not considered incorrect. Retention and acquisition remain unavailable.

The training improvement is programmed into the fixture, and its transfer scripts are identical. These results show that the correction-to-policy-to-outcome pipeline can be inspected and reproduced. They do not show real model judgment, human learning, clinical improvement or generalization. On the next stage, competing and irrelevant confirmed rules will matter: making a rule available is different from selecting it appropriately.

Reproduce from the repository root:

```sh
PYTHONPATH=src python -m symbios.cli demo --seed 42 --output data/demo-42
```

On Windows use the [README's PowerShell instructions](../README.md). Open the resulting HTML report and find `filter-null-training`, then follow its prior evidence links. The seed governs logical tasks and cases, not byte-identical timestamps or random session IDs. Verify the fresh manifest's hashes before inspection; read-only SQLite or a copy is recommended.
