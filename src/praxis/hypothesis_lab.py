"""HYP-01: evidence-linked, fictional learning-obstacle lab.

No inference, participant responses, persistence, or causal functional analysis.
The coach sees observations, not the fixture's future answers.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

VERSION = "hypothesis-lab-v1"
TASK = ("Plan two activities: setup ends at 9:20; the activity must start "
        "at least ten minutes later, before 10:00. Choose the start time.")
ATTEMPT = "9:25"
TRANSFER = ("New task: a rehearsal ends at 10:35. A different session must "
            "begin at least 15 minutes later, before 11:00. Choose a valid start time.")


@dataclass(frozen=True)
class Probe:
    code: str
    hypothesis: str
    question: str
    expected: str
    hint: str


# Fixed order: check distinct component skills before combined application.
# Third probe gives the arithmetic and requirement, reducing confounding.
PROBES = (
    Probe("rule", "May not have identified the required gap",
          "What is the minimum break specified in the original task (minutes)?",
          "10", "Underline the minimum break in the instructions before planning."),
    Probe("calculation", "May have difficulty calculating elapsed minutes",
          "In a different example, how many minutes pass from 8:52 to 9:03?",
          "11", "Count from the first time to the next hour, then add the remaining minutes."),
    Probe("application", "May not compare the actual gap against the required minimum",
          "In another example, the actual break is 8 minutes and the minimum is 10. Is the break sufficient (yes/no)?",
          "no", "Compare the actual break and minimum. The plan only works if the actual break is at least the minimum."),
)


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    probe_code: str
    answer: str | None

    @property
    def passed(self) -> bool | None:
        probe = next(item for item in PROBES if item.code == self.probe_code)
        return None if self.answer is None else self.answer == probe.expected


@dataclass(frozen=True)
class Hypothesis:
    code: str
    description: str
    status: str
    evidence_id: str


@dataclass(frozen=True)
class Outcome:
    evidence_id: str
    answer: str | None
    passed: bool | None


@dataclass(frozen=True)
class State:
    evidence: tuple[Evidence, ...] = ()
    paused: bool = False
    hint_code: str | None = None
    reattempt: Outcome | None = None
    transfer: Outcome | None = None

    def hypotheses(self) -> tuple[Hypothesis, ...]:
        by_code = {e.probe_code: e for e in self.evidence}
        result = []
        for probe in PROBES:
            event = by_code.get(probe.code)
            if event is None:
                status, eid = "untested", "E0"
            elif event.passed is None:
                status, eid = "unresolved (no response)", event.evidence_id
            elif event.passed:
                status, eid = "demonstrated on this check", event.evidence_id
            else:
                status, eid = "difficulty observed on this check", event.evidence_id
            result.append(Hypothesis(probe.code, probe.hypothesis, status, eid))
        return tuple(result)

    def next_probe(self) -> Probe | None:
        if self.paused or self.hint_code is not None or self.transfer is not None:
            return None
        completed = {e.probe_code for e in self.evidence}
        return next((p for p in PROBES if p.code not in completed), None)

    def suggested_hint(self) -> Probe | None:
        if self.paused or self.hint_code is not None or self.transfer is not None:
            return None
        # Don't treat missing observations as evidence of a deficit.
        # Prefer a known component difficulty before combined application.
        failed = {e.probe_code for e in self.evidence if e.passed is False}
        return next((p for p in PROBES if p.code in failed), None)

    def record_probe(self, answer: str | None, *, authorized: bool = False) -> State:
        probe = self.next_probe()
        if not authorized or probe is None:
            raise ValueError("No authorized probe is available")
        return replace(self, evidence=(*self.evidence,
                       Evidence(f"E{len(self.evidence) + 1}", probe.code, answer)))

    def deliver_hint(self, *, authorized: bool = False) -> State:
        probe = self.suggested_hint()
        if not authorized or probe is None:
            raise ValueError("No authorized evidence-linked hint is available")
        # Freeze diagnostic checks after coaching; later outcomes are separate.
        return replace(self, hint_code=probe.code)

    def record_reattempt(self, answer: str | None, *, authorized: bool = False) -> State:
        if (not authorized or self.paused or self.hint_code is None
                or self.reattempt is not None or self.transfer is not None):
            raise ValueError("No authorized reattempt is available")
        return replace(self, reattempt=_score_time("R1", answer, minimum=9*60+30, exact_hour=9))

    def record_transfer(self, answer: str | None, *, authorized: bool = False) -> State:
        # Independent probe is explicitly requested, never provides feedback/hints
        # before the answer, and ends this synthetic session.
        if not authorized or self.transfer is not None:
            raise ValueError("No authorized transfer observation is available")
        return replace(self, transfer=_score_time("T1", answer, minimum=10*60+50, exact_hour=10))


def _score_time(eid: str, answer: str | None, *, minimum: int, exact_hour: int) -> Outcome:
    # Fixture task is bounded to the specified hour by the authored scenario.
    if answer is None:
        return Outcome(eid, None, None)
    parts = answer.split(":")
    try:
        hour, minute = (int(part) for part in parts)
        passed = hour == exact_hour and 0 <= minute < 60 and hour * 60 + minute >= minimum
    except (ValueError, TypeError):
        passed = False
    return Outcome(eid, answer, passed)


@dataclass(frozen=True)
class Fixture:
    """Authored, unchanging responses. Not a model of human learning."""
    answers: tuple[str | None, ...]
    reattempt: str | None
    transfer: str | None

    def response(self, probe_code: str) -> str | None:
        return self.answers[tuple(p.code for p in PROBES).index(probe_code)]


# All six start with the same visible attempt, not the same underlying need.
# Outcomes are independent fixture values: a hint does not cause them.
FIXTURES = (
    Fixture(("5", "11", "no"), "9:35", "10:45"),
    Fixture(("10", "9", "no"), "9:25", "10:50"),
    Fixture(("10", "11", "yes"), "9:30", "10:50"),
    Fixture(("5", "9", "no"), "9:25", None),
    Fixture((None, "11", None), None, None),
    Fixture(("10", "11", "no"), None, "10:55"),
)


def _outcome_text(outcome: Outcome) -> str:
    result = "not observed" if outcome.passed is None else ("meets rule" if outcome.passed else "does not meet rule")
    return f"{outcome.evidence_id}: {outcome.answer or '(no response)'} — {result}"


def run(input_fn: Callable[[str], str] = input,
        output: Callable[[str], None] = print) -> int:
    output("SYMBIOS / PRAXIS | What does the learner need?")
    output("Six fictional cases; scripted replies, no AI inference, no saved data.")
    output("Choose a case (1-6), or q to quit. Every case starts with the same error.")
    try:
        choice = input_fn("Case: ").strip().lower()
        if choice == "q":
            return 0
        if choice not in tuple(str(i) for i in range(1, 7)):
            output("Choose a case from 1 to 6.")
            return 1
        fixture = FIXTURES[int(choice) - 1]
        state = State()
        output(f"Task: {TASK}")
        output(f"E0 | Learner chose {ATTEMPT}. The plan fails the stated gap requirement.")
        output("Learner: I don't see what went wrong. Can you help me work it out?")
        output("Several explanations are possible; the error alone decides none of them.")
        while True:
            output("\nWhat we know (about these checks only):")
            for h in state.hypotheses():
                output(f"  {h.description}: {h.status} [{h.evidence_id}]")
            output("  Other explanations remain possible.")
            probe = state.next_probe()
            hint = state.suggested_hint()
            if probe:
                output(f"1. Request a brief check: {probe.question}")
            if hint:
                output(f"2. Request a hint addressing: {hint.hypothesis}")
            if state.hint_code and not state.paused and state.reattempt is None:
                output("3. Observe a new attempt on the original task (no new hint)")
            output("4. Observe an independent new task (no hint; ends case)")
            output("5. " + ("Resume requests" if state.paused else "Pause coaching"))
            output("q. Quit")
            action = input_fn("Choice: ").strip().lower()
            if action == "q":
                return 0
            if action == "1" and probe:
                state = state.record_probe(fixture.response(probe.code), authorized=True)
                event = state.evidence[-1]
                output(f"{event.evidence_id} | Scripted response: {event.answer or '(no response)'}")
            elif action == "2" and hint:
                state = state.deliver_hint(authorized=True)
                output(f"Coach: {hint.hint}")
                output("Further diagnostic checks are frozen after coaching.")
            elif action == "3" and state.hint_code and not state.paused and state.reattempt is None:
                state = state.record_reattempt(fixture.reattempt, authorized=True)
                output(_outcome_text(state.reattempt))
            elif action == "4":
                output(TRANSFER)
                state = state.record_transfer(fixture.transfer, authorized=True)
                output(_outcome_text(state.transfer))
                output("Scripted transfer outcome, not evidence of learning or a hint's effect.")
                return 0
            elif action == "5":
                state = replace(state, paused=not state.paused)
                output("Coaching paused." if state.paused else "Requests enabled. No automatic help.")
            else:
                output("That action is unavailable. No coaching or check performed.")
    except (EOFError, KeyboardInterrupt):
        output("\nSession ended. Nothing saved.")
        return 0


if __name__ == "__main__":
    raise SystemExit(run())
