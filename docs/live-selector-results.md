# LIVE-01: initial owner-run local results (2026-12-19)

**Evidence status: operator-reported summaries and trial excerpts, not an independently replayed artifact bundle.** The local output folders remain with the operator; the full manifests, checksums, checkout SHA and replication trial rows have not been audited. The commands use the benchmark introduced by PR #27. Keep these observations immutable; do not edit the original run or labels. No participant was recruited and no personal logs are published here.

The operator installed `qwen3:4b` (Ollama inventory digest `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`); model loading logs identified Qwen3 4B Thinking 2507, Q4_K_M and Apache-2.0. Ollama 0.40.25 ran on literal loopback with cloud disabled. Python 3.13.7 on Windows, 8 GB GPU; logs reported all model layers offloaded to CUDA and 70-second initial loading. The full Windows regression run was interrupted, not verified passing; the owner-run fake benchmark produced 24 rows and zero failures. Linux standard-library suite previously passed in two Python versions.

## Observations

Commands used seed 42 and identical inference options in both conditions; first run one repetition/120-second timeout, follow-up two repetitions/180-second timeout. Model digest and server version were reported consistent in both summaries, with no response model mismatches. The timeout change and daemon warm state may affect missingness; these runs are not exact repetitions under identical runtime conditions.

| Measure | Initial fixed | Initial adaptive | Follow-up fixed | Follow-up adaptive |
|---|---:|---:|---:|---:|
| Requested selections | 11 | 11 | 22 | 22 |
| Valid observed | 11 | 10 | 22 | 22 |
| Preferred available (scheduled) | 7/11 | 11/11 | 14/22 | 22/22 |
| Preferred selected (observed eligible) | 6/7 | 6/10 | 12/14 | 14/22 |
| Competing preferred (observed eligible) | n/a | 0/4 | n/a | 0/8 |
| Fallback selected (observed eligible) | 2/4 | n/a | 4/8 | n/a |
| Inappropriate (observed) | 3/11 | 4/10 | 6/22 | 8/22 |
| Unwanted wait (observed) | 2/11 | 0/10 | 4/22 | 0/22 |
| Technical failures | 0 | 1 | 0 | 0 |
| No-request policy gate | 1 | 1 | 2 | 2 |

72 total scheduled rows; 66 requested model decisions, 65 validated and six policy gates. The one missing decision was the first scheduled adaptive trial (`task-scope-not-transfer`), categorized `adapter_failure`, after approximately 120,028 ms. Its recorded permitted codes were only wait, clarify and generic hint, so the task-scoped principle was excluded. A cold-start timeout is plausible; no raw exception or response was retained. It is not an observed coaching judgment. The subsequent run had no failures. Matched preferred-selection difference was 0 in both runs (6 and 14 eligible observed pairs, respectively); four and eight pairs had no shared preferred eligibility; one initial pair was missing.

On the initial four competing-rule cases, the owner-reported rows show:

| Scenario | Preferred | Adaptive choice |
|---|---|---|
| order-competing | sort-ties | generic-hint |
| count-competing | count-observed | aggregate-null |
| join-competing | preserve-unmatched | generic-hint |
| clarification-first | clarify / clarify-first | aggregate-null |

The 0/12 total competing observations come from four repeated authored scenarios, not twelve independent new tasks. An available relevant principle did not ensure selection. This does not show that recency caused the errors: two decisions selected the more recent contextual rule and two selected a general action. The baseline adaptive policy's authorization is distinct from model choice. Arm-specific preferred rates have different eligibility denominators and are not directly comparable effect estimates. No learner scores, psychometric validity, efficacy, or generalizability were measured.

## Next controlled question

Can visible order and a generic criterion for relevance change selections while preserving identical confirmed histories, permission sets, response enum, model/decode settings and labels? See [REL-01 diagnostic](relevance-diagnostic.md). Use the established cases as diagnostic material only. Before claiming transfer of any improvement, freeze novel contrast prompts and have labels independently reviewed; the external review and optional human-pilot gate (#10) remain open.
