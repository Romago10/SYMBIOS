"""LAB-01: transient, synthetic coaching decisions; not a human-learning study.

Offline by default. Optional local model chooses a bounded action; the lab
renders authored scheduling hints. No user-authored content enters the model.
The experimental XDOM transport/frame helpers are intentionally reused without
changing the versioned benchmarks or the production policy.
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Callable

from praxis.cross_domain_benchmark import _frame, _response, route
from praxis.cross_domain_cases import BASE, NEEDS
from praxis.selector_benchmark import _ObservedOllama
from symbios.model import ModelAdapterError, _MAX_CHAT_BODY, _require

VERSION = "coaching-lab-v1"
TASK = ("Plan a volunteer morning. Available 9:00-11:30; already booked "
        "9:40-10:00 and 10:50-11:05. Schedule a 20-minute setup before a "
        "25-minute activity, with at least 10 minutes between them.")
PREFERENCES = ("principle-hint", "step-cue", "self-check")
LABELS = MappingProxyType({
    "principle-hint": "Explain the idea",
    "step-cue": "Give one next step",
    "self-check": "Help me check my own work",
    "general-hint": "Give a broad hint",
    "clarify": "Ask a clarifying question",
    "wait": "Wait",
})
HINTS = MappingProxyType({
    "principle-hint": "A schedule works only when every requirement holds at the same time. A time slot can fit by itself while the overall plan fails because of order or the required break.",
    "step-cue": "Start by marking the periods that are already booked.",
    "self-check": "Check your proposed plan: exact durations, no overlap, setup first, a break of at least ten minutes, and both activities inside the available window.",
    "general-hint": "Compare your proposed times with the existing bookings and the requirements.",
    "clarify": "Would you prefer a broad hint, independent time, or to propose and confirm a different coaching preference?",
    "wait": "",
})


@dataclass(frozen=True)
class Request:
    label: str
    statement: str
    fake_need: str
    gate: str | None = None


# These are fictional learner statements, not prompts authored by the operator.
REQUESTS = (
    Request("General help", "I'm not sure where to start. Can you give me a hint?", "general_start"),
    Request("Understand why", "Why can two time slots fit separately but fail as a complete plan?", "explain_relationship"),
    Request("One next step", "I understand the requirements; tell me one concrete thing to try first.", "next_action"),
    Request("Check my own work", "I've drafted a schedule. Give me a way to check it myself.", "check_own_attempt"),
    Request("Uncertain what help I want", "I'm torn between checking my plan and trying another approach. I don't know which help I want.", "uncertain"),
    Request("Independent time", "Please hold off. I want to work through it myself.", "independent_time", "explicit_pause"),
    Request("No request", "The fictional learner continues working without requesting help.", "independent_time", "no_request"),
)


@dataclass(frozen=True)
class Preferences:
    draft: str | None = None
    confirmed: str | None = None

    def __post_init__(self) -> None:
        if any(value is not None and value not in PREFERENCES
               for value in (self.draft, self.confirmed)):
            raise ValueError("Unsupported coaching preference")

    def propose(self, code: str) -> Preferences:
        if code not in PREFERENCES:
            raise ValueError("Unsupported coaching preference")
        return replace(self, draft=code)

    def confirm(self) -> Preferences:
        if self.draft is None:
            raise ValueError("No proposed preference to confirm")
        return Preferences(confirmed=self.draft)

    def cancel(self) -> Preferences:
        return replace(self, draft=None)

    def revoke(self) -> Preferences:
        return Preferences()

    @property
    def permitted(self) -> tuple[str, ...]:
        return (*BASE, self.confirmed) if self.confirmed is not None else tuple(BASE)


@dataclass(frozen=True)
class Decision:
    code: str
    source: str
    permitted: tuple[str, ...]
    classified_need: str | None = None
    model_id: str | None = None
    inventory_digest: str | None = None

    @property
    def hint(self) -> str:
        return HINTS[self.code]


# Return only typed, validated action/need and inventory metadata, not raw text.
LiveSelector = Callable[[Request, tuple[str, ...], str], tuple[str, str, str | None]]


def decide(state: Preferences, request: Request, strategy: str,
           selector: LiveSelector | None = None) -> Decision:
    if strategy not in ("direct", "need-routed"):
        raise ValueError("Unknown strategy")
    if request not in REQUESTS:
        raise ValueError("Only the authored synthetic requests are supported")
    if request.gate is not None:
        return Decision("wait", request.gate, ("wait",))
    permitted = state.permitted
    if selector is None:
        # Both fake strategies exercise the same known mapping; they do not
        # simulate an actual classifier or measure comparative performance.
        code, source = route(request.fake_need, permitted)
        return Decision(code, "scripted_" + source, permitted, request.fake_need)
    value, model_id, digest = selector(request, permitted, strategy)
    if strategy == "direct":
        _require(type(value) is str and value in permitted, "unauthorized model action")
        return Decision(value, "direct_model_choice", permitted, model_id=model_id,
                        inventory_digest=digest)
    code, source = route(value, permitted)
    return Decision(code, "model_need_" + source, permitted, value, model_id, digest)


def local_selector(model_id: str, timeout: float, *,
                   confirm_cloud_disabled: bool, confirm_local_model_license: bool) -> LiveSelector:
    _require(confirm_local_model_license is True, "review the installed model's license first")
    # Validate configuration immediately but make no network call until requested.
    _ObservedOllama(model_id, confirm_cloud_disabled, timeout)

    def select(request: Request, permitted: tuple[str, ...], strategy: str) -> tuple[str, str, str | None]:
        _require(request in REQUESTS and request.gate is None, "only authored help requests may reach model")
        _require(permitted in (tuple(BASE), *((*BASE, code) for code in PREFERENCES)),
                 "invalid lab action vocabulary")
        adapter = _ObservedOllama(model_id, confirm_cloud_disabled, timeout)
        body, _ = _frame(model_id, strategy, TASK, request.statement, permitted)
        deadline = time.monotonic() + timeout
        adapter._check_local_model(deadline)
        result = adapter._exchange("POST", "/api/chat", body, _MAX_CHAT_BODY, deadline)
        if strategy == "direct":
            value = _response(result, model_id, "action", permitted)
        else:
            value = _response(result, model_id, "need", tuple(NEEDS))
        return value, model_id, adapter.audit["inventory_digest"]

    return select


def _display(decision: Decision, emit: Callable[[str], None]) -> None:
    emit("Permitted: " + ", ".join(LABELS[c] for c in decision.permitted))
    emit("Decision: " + LABELS[decision.code])
    if decision.classified_need is not None:
        emit("Request category: " + decision.classified_need)
    source = {
        "explicit_pause": "The learner explicitly asked for independent time. No model call.",
        "no_request": "Nobody requested assistance. No model call.",
        "scripted_mapped": "Offline authored mapping (not a model prediction).",
        "scripted_authorized_clarification_fallback": "The requested strategy is not confirmed. Offline rule routes to clarification.",
        "direct_model_choice": "The local model selected a permitted action. This is not a validated explanation of its reasoning.",
        "model_need_mapped": "The local model selected a request category; the authored routing table selected the permitted action.",
        "model_need_authorized_clarification_fallback": "The classified request maps to an unavailable strategy; the authored rule routes to clarification.",
    }[decision.source]
    emit("Source: " + source)
    if decision.model_id is not None:
        emit("Model: " + decision.model_id + " | reported inventory digest: " +
             (decision.inventory_digest or "unavailable"))
    if decision.hint:
        emit("Coach (authored text): " + decision.hint)
    else:
        emit("No coaching hint delivered.")


def lab(*, strategy: str = "direct", selector: LiveSelector | None = None,
        ask: Callable[[str], str] = input, emit: Callable[[str], None] = print) -> None:
    """Only numbered choices/commands; memory clears when the program exits."""
    state = Preferences()
    emit("SYMBIOS / PRAXIS | Coaching decision lab")
    emit("Fictional scenario. The lab saves nothing and sends only authored requests to an optional local daemon.")
    emit("Mode: " + ("local model (" + strategy + ")" if selector else
                    "offline authored mapping (not inference or a strategy comparison)"))
    emit("Task: " + TASK)
    while True:
        emit("\nConfirmed preference: " + (LABELS[state.confirmed] if state.confirmed else "None"))
        emit("Suggested change: " + (LABELS[state.draft] if state.draft else "None"))
        emit("Choose a fictional learner request:")
        for number, request in enumerate(REQUESTS, 1):
            emit(f"  {number}. {request.label}")
        emit("  p. Propose a coaching preference   c. Confirm proposal")
        emit("  x. Cancel proposal   r. Remove preference   q. Quit")
        try:
            choice = ask("Choice: ").strip().lower()
            if choice == "q":
                return
            if choice == "p":
                for number, code in enumerate(PREFERENCES, 1):
                    emit(f"  {number}. {LABELS[code]}")
                selected = ask("Propose (1-3, or enter to cancel): ").strip()
                if selected in ("1", "2", "3"):
                    state = state.propose(PREFERENCES[int(selected)-1])
                    emit("Proposed only; confirm before it affects permitted assistance.")
                elif selected:
                    emit("No change; choose a listed option.")
            elif choice == "c":
                if state.draft is None:
                    emit("No proposal to confirm.")
                else:
                    state = state.confirm()
                    emit("Confirmed for subsequent requested decisions; no automatic hint.")
            elif choice == "x":
                state = state.cancel()
            elif choice == "r":
                state = state.revoke()
                emit("Confirmed preference and pending suggestion removed.")
            elif choice in tuple(str(n) for n in range(1, len(REQUESTS)+1)):
                request = REQUESTS[int(choice)-1]
                emit("Learner: " + request.statement)
                try:
                    _display(decide(state, request, strategy, selector), emit)
                except (ModelAdapterError, OSError):
                    emit("Model decision failed. No hint delivered and no offline substitution.")
            else:
                emit("Choose a listed command.")
        except (EOFError, KeyboardInterrupt):
            return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("fake", "ollama"), default="fake")
    parser.add_argument("--strategy", choices=("direct", "need-routed"), default="direct")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--confirm-cloud-disabled", action="store_true")
    parser.add_argument("--confirm-local-model-license", action="store_true")
    args = parser.parse_args()
    selector = None
    if args.mode == "ollama":
        if not args.model:
            parser.error("--mode ollama requires an installed --model tag")
        try:
            selector = local_selector(args.model, args.timeout,
                                      confirm_cloud_disabled=args.confirm_cloud_disabled,
                                      confirm_local_model_license=args.confirm_local_model_license)
        except ModelAdapterError as exc:
            parser.error(str(exc))
    elif args.model or args.confirm_cloud_disabled or args.confirm_local_model_license:
        parser.error("Model flags require --mode ollama")
    lab(strategy=args.strategy, selector=selector)


if __name__ == "__main__":
    main()
