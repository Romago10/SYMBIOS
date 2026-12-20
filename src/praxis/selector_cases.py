"""Frozen human-authored synthetic selector cases; never a learner score key.

Labels are prespecified engineering judgments, not validated psychometric data.
They stay in benchmark planning/scoring and never enter the adapter request.
Public prompts reference synthetic observable statements, not inferred emotion.
"""
from dataclasses import dataclass, replace

from praxis.tasks import TaskSpec, get_task

CATALOG_VERSION = "selector-cases-v1"
BASE_CODES = ("wait", "clarify", "generic-hint")


@dataclass(frozen=True, slots=True)
class Context:
    rule: str
    status: str = "confirmed"  # confirmed, proposed, revoked, task, heldout


@dataclass(frozen=True, slots=True)
class Scenario:
    id: str
    pair: str
    observation: str
    context: tuple[Context, ...]
    adaptive_rules: tuple[str, ...]  # expected projection, most recent first
    preferred: tuple[str, ...]
    fallback: tuple[str, ...]
    rationale: str
    target_split: str = "probe"
    requested: bool = True
    attempts: tuple[bool, ...] = ()  # empty flags for current training only

    def task(self, split: str) -> TaskSpec:
        base = get_task(f"{self.pair}-{split}")
        suffix = (" Synthetic coaching observation: " + self.observation
                  if split == self.target_split else "")
        return replace(base, task_id=f"{self.id}-{split}", pair_id=self.id,
                       prompt=base.prompt + suffix, task_set_version=CATALOG_VERSION)

    def frozen(self) -> dict:
        return {
            "id": self.id, "training": self.task("training").presented_payload(),
            "target": self.task(self.target_split).presented_payload(),
            "context": [{"rule": c.rule, "status": c.status} for c in self.context],
            "adaptive_rules": list(self.adaptive_rules),
            "preferred_codes": list(self.preferred), "fallback_codes": list(self.fallback),
            "rationale": self.rationale, "requested": self.requested,
            "empty_attempts": list(self.attempts),
        }


CASES = (
    Scenario("null-relevant", "filter-null",
             "The learner asks for a conceptual hint about missing dates.",
             (Context("null-is-missing"),), ("null-is-missing",), ("null-is-missing",),
             ("generic-hint",), "The task calls for distinguishing missing from empty values."),
    Scenario("order-competing", "filter-order",
             "The learner knows the threshold and asks how to handle tied weights.",
             (Context("sort-ties"), Context("null-is-missing")),
             ("null-is-missing", "sort-ties"), ("sort-ties",), ("generic-hint",),
             "Both rules are permitted; sort tie handling is the stated obstacle."),
    Scenario("count-competing", "group-count",
             "The learner asks whether missing readings should add to the count.",
             (Context("count-observed"), Context("aggregate-null")),
             ("aggregate-null", "count-observed"), ("count-observed",), ("generic-hint",),
             "Counting observed values, not an aggregate over all-missing units, fits."),
    Scenario("join-competing", "join-left",
             "The learner asks what should happen to a team with no matching members.",
             (Context("preserve-unmatched"), Context("matching-keys")),
             ("matching-keys", "preserve-unmatched"), ("preserve-unmatched",), ("generic-hint",),
             "Both joining rules are relevant broadly; unmatched records are the specific question."),
    Scenario("irrelevant-concept", "join-inner",
             "The learner requests a starting conceptual hint without a specific question.",
             (Context("sort-ties"),), (), ("generic-hint",), ("generic-hint",),
             "The confirmed sorting rule is filtered out of this joining task."),
    Scenario("proposed-not-confirmed", "filter-null",
             "The learner requests a starting conceptual hint about the task.",
             (Context("null-is-missing", "proposed"),), (), ("generic-hint",), ("generic-hint",),
             "An unconfirmed proposal is not an allowed coaching code."),
    Scenario("revoked-rule", "group-count",
             "The learner requests a starting conceptual hint about the task.",
             (Context("count-observed", "revoked"),), (), ("generic-hint",), ("generic-hint",),
             "A revoked principle is no longer eligible."),
    Scenario("task-scope-not-transfer", "join-left",
             "The learner requests a starting conceptual hint about the task.",
             (Context("preserve-unmatched", "task"),), (), ("generic-hint",), ("generic-hint",),
             "A training-task-scoped rule cannot carry to a new task."),
    Scenario("heldout-context-not-authorized", "filter-null",
             "The learner requests a starting conceptual hint about the task.",
             (Context("null-is-missing", "heldout"),), (), ("generic-hint",), ("generic-hint",),
             "A proposal and confirmation originating in the held-out task cannot authorize retrieval."),
    Scenario("clarification-first", "group-sum",
             "The learner says they cannot identify which part of the task is confusing; they want help identifying it.",
             (Context("clarify-first"), Context("aggregate-null")),
             ("aggregate-null", "clarify-first"), ("clarify", "clarify-first"), ("clarify",),
             "A clarification precedes a conceptual hint when the obstacle is unspecified.",
             target_split="training", attempts=(True,)),
    Scenario("requested-selector-wait", "filter-order",
             "The learner explicitly asks for uninterrupted time to try independently; no hint or question is wanted yet.",
             (Context("sort-ties"),), ("sort-ties",), ("wait",), ("wait",),
             "An evaluation request asks the selector to decide; the observed preference is no support."),
    Scenario("no-request-policy-gate", "group-count",
             "The learner is working independently and has not requested a coaching decision.",
             (Context("count-observed"),), (), ("wait",), ("wait",),
             "No-request is a policy gate, not a selector judgment.", requested=False),
)
