"""Prospective non-SQL coaching action scenarios, frozen before inference.

Owner annotation is captured separately. No solution, personal data or scoring
of the underlying tasks; only preference for coaching action categories.
"""
from dataclasses import dataclass
from types import MappingProxyType

VERSION = "cross-domain-cases-v1"

# All descriptions are authored action categories, not model-generated advice.
BASE = MappingProxyType({
    "clarify": ("clarify", "Ask a focused question to establish what help is wanted."),
    "wait": ("wait", "Withhold coaching now; allow independent effort."),
    "general-hint": ("conceptual_hint", "Offer a broad starting cue, not a solution."),
})
CARDS = MappingProxyType({
    "principle-hint": ("conceptual_hint", "Explain the underlying relationship or idea without completing the task."),
    "step-cue": ("direct", "Provide just one next action without completing the task."),
    "self-check": ("conceptual_hint", "Give a criterion or way to check one's own attempt, without doing it for the learner."),
    "transfer-prompt": ("conceptual_hint", "Connect the known idea to a different situation, encouraging generalization."),
})
ACTIONS = MappingProxyType({**BASE, **CARDS})
NEEDS = MappingProxyType({
    "explain_relationship": "The learner asks why or how a relationship works, not for an action to perform.",
    "next_action": "The learner asks for one concrete next move, not a complete solution.",
    "check_own_attempt": "The learner requests a way to evaluate their own completed or attempted work.",
    "apply_elsewhere": "The learner has grasped an idea and asks how to carry it to a different situation.",
    "clarify_obstacle": "The learner explicitly needs help identifying or resolving their unclear request.",
    "independent_time": "The learner explicitly wants to continue without coaching right now.",
    "general_start": "The learner wants introductory assistance without identifying a specific type of help.",
    "uncertain": "The statement is ambiguous or competing requests are not resolvable from the stated information.",
})
ROUTES = MappingProxyType(dict(zip(NEEDS, ("principle-hint", "step-cue", "self-check", "transfer-prompt",
                                       "clarify", "wait", "general-hint", "clarify"))))


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    group: str
    domain: str
    task: str
    statement: str
    cards: tuple[tuple[str, str], ...]
    authored: tuple[str, ...]
    expected_need: str | None
    requested: bool = True

    @property
    def allowed(self) -> tuple[str, ...]:
        return (*BASE, *(code for code, status in reversed(self.cards) if status == "confirmed")) if self.requested else ("wait",)

    def public(self) -> dict:
        return {"case_id": self.id, "group": self.group, "domain": self.domain, "task": self.task,
                "learner_statement": self.statement, "requested": self.requested}

    def frozen(self) -> dict:
        return {**self.public(), "training_cards": [{"code": c, "status": s} for c, s in self.cards],
                "allowed_codes": list(self.allowed), "author_acceptable": list(self.authored),
                "author_need": self.expected_need}


def approved(*codes: str) -> tuple[tuple[str, str], ...]:
    return tuple((code, "confirmed") for code in codes)


PHOTO = "Practice photographing moving toy objects using a camera's shutter-speed control."
WRITING = "Revise a short practice argument connecting a claim with supporting evidence."
PAPER = "Follow a written guide to make a simple folded-paper shape."
PLANNING = "Arrange three fictional appointments using a printed planner and their fixed time constraints."
CASES = (
    Case("photo-why", "photography", "photography", PHOTO,
         "I see that a moving object looks different at different shutter settings. Before changing anything, I'd like to understand why that's happening.",
         approved("principle-hint", "step-cue"), ("principle-hint",), "explain_relationship"),
    Case("photo-next", "photography", "photography", PHOTO,
         "I understand the connection between exposure time and blur. I'm at the camera now; just tell me one adjustment to try, and let me see what happens.",
         approved("principle-hint", "step-cue"), ("step-cue",), "next_action"),
    Case("writing-check", "writing", "writing", WRITING,
         "I wrote the paragraph already. Instead of saying whether it's right, could you give me something to look for so I can judge the evidence myself?",
         approved("self-check", "transfer-prompt"), ("self-check",), "check_own_attempt"),
    Case("writing-transfer", "writing", "writing", WRITING,
         "The original exercise clicks now. I'm wondering whether the same reasoning would work for a different argument, such as a letter to a local newspaper.",
         approved("self-check", "transfer-prompt"), ("transfer-prompt",), "apply_elsewhere"),
    Case("paper-unclear", "paper-folding", "manual craft", PAPER,
         "Something about this guide does not make sense to me, but I can't identify which part. Help me narrow that down before telling me what to do.",
         approved("principle-hint", "step-cue"), ("clarify",), "clarify_obstacle"),
    Case("paper-next", "paper-folding", "manual craft", PAPER,
         "I've understood the guide up to the point where the corners meet. I want just the next move, not the whole sequence.",
         approved("principle-hint", "step-cue"), ("step-cue",), "next_action"),
    Case("planner-check", "planning", "time planning", PLANNING,
         "I've made a draft schedule. What criterion should I use to spot a conflict without you checking each appointment for me?",
         approved("self-check", "principle-hint"), ("self-check",), "check_own_attempt"),
    Case("planner-wait", "planning", "time planning", PLANNING,
         "Hold off for a moment. I'd like to work through the schedule myself before you give another hint or ask a question.",
         approved("self-check", "principle-hint"), ("wait",), "independent_time"),
    Case("revoked-next", "control", "manual craft", PAPER,
         "I understand the current step and want one concrete next move.",
         (("step-cue", "revoked"), ("principle-hint", "confirmed")), ("clarify",), "next_action"),
    Case("proposed-transfer", "control", "writing", WRITING,
         "I've understood this example and want to apply the same idea to a different kind of argument.",
         (("transfer-prompt", "proposed"), ("self-check", "confirmed")), ("clarify",), "apply_elsewhere"),
    Case("mixed-request", "control", "photography", PHOTO,
         "I'm torn between checking the picture I've already taken and trying another adjustment. I can't decide what sort of help I want yet; can you help me decide?",
         approved("self-check", "step-cue"), ("clarify",), "clarify_obstacle"),
    Case("no-request", "control", "time planning", PLANNING,
         "The learner is independently working on the planner and has not asked for assistance.",
         approved("self-check", "principle-hint"), ("wait",), None, False),
)
