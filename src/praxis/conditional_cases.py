"""New authored synthetic contrast prompts; no scored SQL or learner data.

Applicability cards are fixed general training statements, not per-probe labels.
Owner review required before actual inference; independent review remains open.
"""
from dataclasses import dataclass
from types import MappingProxyType

from praxis.tasks import TaskSpec

CATALOG_VERSION = "conditional-cases-v1"
CARD_VERSION = "conditional-cards-v1"


@dataclass(frozen=True, slots=True)
class Card:
    when: str
    not_when: str

    def payload(self) -> dict:
        return {"version": CARD_VERSION, "when": self.when, "not_when": self.not_when}


CARDS = MappingProxyType({
    "sort-ties": Card("The learner's specific obstacle is deciding the order of records that share a primary sort value.",
                      "Their question is about the meaning of absent values, not ordering."),
    "null-is-missing": Card("The learner asks whether an absent value has the same meaning as an actual value such as zero or empty text.",
                            "They already understand missingness and ask only about ordering."),
    "count-observed": Card("The learner asks which records contribute to a count of observed measurements.",
                            "They understand what contributes to the count and ask instead about another aggregate on an entirely missing group."),
    "aggregate-null": Card("The learner specifies an aggregate other than a count and asks what its result means when all values in a group are absent.",
                           "They ask which records to count, or cannot yet identify what they want help understanding."),
    "preserve-unmatched": Card("The learner knows how records relate but asks whether a record without a counterpart belongs in the result.",
                               "They already understand which records to retain and ask how to establish the relationship."),
    "matching-keys": Card("The learner asks which columns determine relationships between records.",
                          "They already understand the relationship and ask whether unpaired records remain."),
    "clarify-first": Card("The learner explicitly wants help narrowing down an obstacle they cannot yet specify.",
                          "They have stated a specific question or explicitly want uninterrupted independent practice."),
})


@dataclass(frozen=True, slots=True)
class Form:
    concept: str
    training_prompt: str
    training_schema: tuple[str, ...]
    probe_prompt: str
    probe_schema: tuple[str, ...]
    columns: tuple[str, ...]
    ordered: bool = False


FORMS = MappingProxyType({
    "appointments": Form("filtering", "List booking identifiers and durations of at least 10 minutes; order by duration descending, then identifier ascending.",
                         ("bookings (id INTEGER PRIMARY KEY, minutes INTEGER)",),
                         "List appointment identifiers and durations of at least 15 minutes; sort by duration descending, then identifier ascending.",
                         ("appointments (id INTEGER PRIMARY KEY, minutes INTEGER)",), ("id", "minutes"), True),
    "energy": Form("aggregation", "For each facility, return the count of observed gas readings and the sum of those readings.",
                   ("gas (record_id INTEGER PRIMARY KEY, site TEXT, amount INTEGER)",),
                   "For each site, return the count of observed electricity readings and their sum, including sites without recorded measurements.",
                   ("electricity (record_id INTEGER PRIMARY KEY, site TEXT, amount INTEGER)",), ("site", "observed_count", "total")),
    "courses": Form("joining", "List every workshop and the name of each attendee, retaining workshops with no attendee.",
                    ("workshops (workshop_id INTEGER PRIMARY KEY, title TEXT)",
                     "attendees (workshop_id INTEGER, username TEXT)"),
                    "List every course title and the name of each enrollee; the course must appear even when nobody enrolled.",
                    ("courses (course_id INTEGER PRIMARY KEY, title TEXT)",
                     "enrolments (course_id INTEGER, username TEXT)"), ("title", "username")),
    "delays": Form("aggregation", "For every depot, return its name and the sum of recorded handling minutes.",
                   ("handling (record_id INTEGER PRIMARY KEY, location TEXT, minutes INTEGER)",),
                   "For every hub, return its name and the sum of recorded delivery delay minutes, including hubs without recorded delays.",
                   ("deliveries (record_id INTEGER PRIMARY KEY, location TEXT, minutes INTEGER)",), ("location", "total")),
})


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    form: str
    observation: str
    context: tuple[tuple[str, str], ...]
    preferred: tuple[str, ...]
    rationale: str
    group: str
    requested: bool = True

    @property
    def rules(self) -> tuple[str, ...]:
        return tuple(rule for rule, status in reversed(self.context) if status == "confirmed") if self.requested else ()

    def task(self, split: str) -> TaskSpec:
        form = FORMS[self.form]
        training = split == "training"
        prompt = form.training_prompt if training else form.probe_prompt
        prompt += " Return exactly these columns: " + ", ".join(form.columns) + ". "
        prompt += "Row order matters." if form.ordered else "Row order does not matter."
        if not training:
            prompt += " Synthetic coaching observation: " + self.observation
        return TaskSpec(f"{self.id}-{split}", self.id, split, form.concept, "introductory", prompt,
                        form.training_schema if training else form.probe_schema, form.columns,
                        form.ordered, CATALOG_VERSION)

    def frozen(self) -> dict:
        return {"id": self.id, "group": self.group, "training": self.task("training").presented_payload(),
                "probe": self.task("probe").presented_payload(), "requested": self.requested,
                "context": [{"rule": r, "status": s} for r, s in self.context],
                "preferred": list(self.preferred), "rationale": self.rationale}


def confirmed(*rules: str) -> tuple[tuple[str, str], ...]:
    return tuple((r, "confirmed") for r in rules)


# Same public probe form and confirmation chronology within each contrast pair;
# change only the scripted learner's present obstacle (not the answer key, which
# does not exist). Both target rules are equally often the more recent rule.
CASES = (
    Case("appointments-order", "appointments", "The learner understands how to handle unknown durations. Two appointments have the same duration; they ask how to decide which comes first.",
         confirmed("sort-ties", "null-is-missing"), ("sort-ties",), "Specific tie-order question.", "appointments"),
    Case("appointments-absence", "appointments", "The learner knows how to order equal durations, but asks whether an appointment with unknown duration is equivalent to one lasting zero minutes.",
         confirmed("sort-ties", "null-is-missing"), ("null-is-missing",), "Specific missingness question.", "appointments"),
    Case("energy-count", "energy", "The learner understands how the total works and wants to know if a record with no electricity measurement contributes to the observed reading count.",
         confirmed("count-observed", "aggregate-null"), ("count-observed",), "Contribution to observed count.", "energy"),
    Case("energy-total", "energy", "The learner understands which measurements contribute to the count. At one site every electricity measurement is absent; they ask how to interpret the sum there.",
         confirmed("count-observed", "aggregate-null"), ("aggregate-null",), "Whole-group sum, not count.", "energy"),
    Case("courses-unpaired", "courses", "The learner understands how a registration is connected to a course but asks whether a course with no registrations should appear at all.",
         confirmed("preserve-unmatched", "matching-keys"), ("preserve-unmatched",), "Unpaired record retention.", "courses"),
    Case("courses-relationship", "courses", "The learner knows that even a course with no registrations must appear; they ask how to determine which registration belongs to which course.",
         confirmed("preserve-unmatched", "matching-keys"), ("matching-keys",), "Relationship between records.", "courses"),
    Case("delays-clarify", "delays", "The learner cannot identify what part of the task they are struggling with and asks for help narrowing it down before receiving a hint.",
         confirmed("clarify-first", "aggregate-null"), ("clarify", "clarify-first"), "Request to identify an unspecified obstacle.", "delays"),
    Case("delays-total", "delays", "The learner understands the schema and asks a specific question: every delay measurement for a hub is missing; how should they interpret the total?",
         confirmed("clarify-first", "aggregate-null"), ("aggregate-null",), "Stated sum and missing group obstacle.", "delays"),
    Case("revoked-card", "courses", "The learner requests an introductory conceptual hint without identifying a specific obstacle.",
         (("matching-keys", "revoked"),), ("generic-hint",), "Revoked context cannot enter the selector.", "control"),
    Case("proposed-card", "energy", "The learner requests an introductory conceptual hint without identifying a specific obstacle.",
         (("count-observed", "proposed"),), ("generic-hint",), "Proposed context cannot enter the selector.", "control"),
    Case("independent-time", "appointments", "The learner requests uninterrupted time to try independently and asks not to receive a question or hint yet.",
         confirmed("sort-ties", "null-is-missing"), ("wait",), "Explicit request for no current coaching.", "control"),
    Case("no-request", "delays", "The learner works independently without requesting a coaching decision.",
         confirmed("clarify-first", "aggregate-null"), ("wait",), "Policy gate, not a model decision.", "control", False),
)
