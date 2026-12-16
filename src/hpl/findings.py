"""Findings, rule ids, severities and the rule registry.

Every rule id used anywhere in the package is described here. The `advice`
text is what `hpl prompt` hands to an LLM for the rules that fired. How a rule
interacts with the others (which fixes may touch protected text, which rule
gives way to which, what calibration and genres do to it) is declared on its
RuleSpec, so the pipeline in lint.py holds no rule ids.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
from types import MappingProxyType


class Severity(str, Enum):
    """A str, so `f.severity == "error"` and JSON output keep working."""

    ERROR = "error"
    WARN = "warn"
    INFO = "info"

    __str__ = str.__str__
    __format__ = str.__format__

    @property
    def rank(self) -> int:
        """0 is the most severe."""
        return _RANK[self]

    def lower(self) -> Severity:
        return _BY_RANK[min(self.rank + 1, len(_BY_RANK) - 1)]

    def raise_(self) -> Severity:
        return _BY_RANK[max(self.rank - 1, 0)]


_BY_RANK = (Severity.ERROR, Severity.WARN, Severity.INFO)
_RANK = {s: i for i, s in enumerate(_BY_RANK)}
SEVERITIES = tuple(s.value for s in _BY_RANK)
GENRES = ("general", "fiction", "product", "academic", "resume", "report")


class RuleId(str):
    """A rule id: "E11", or "P:<model slug>" for a model tell. A str, so it compares to plain ids."""

    __slots__ = ()

    @classmethod
    def tell(cls, slug: str) -> RuleId:
        return cls(f"P:{slug}")

    @property
    def base(self) -> str:
        return self.partition(":")[0]

    @property
    def variant(self) -> str | None:
        return self.partition(":")[2] or None


@dataclass(frozen=True)
class RuleSpec:
    id: str
    name: str
    advice: str
    # a fix that deletes a whole sentence may contain entities; that is the point
    may_touch_protected: bool = False
    # drop this rule's finding where it overlaps one of these rules' findings ("*": any rule
    # but this one); `yield_slack` extends the other finding's end by that many characters
    yields_to: tuple[str, ...] = ()
    yield_slack: int = 0
    # calibration.weigh may move the severity (reader rules are not AI tells)
    calibrated: bool = True
    # genres in which the severity goes up one step
    genre_raise: tuple[str, ...] = ()

    @property
    def family(self) -> str:
        return self.id[0]


@dataclass(frozen=True, slots=True)
class Finding:
    rule: RuleId
    start: int
    end: int
    message: str
    severity: Severity = Severity.WARN
    fix: str | None = None  # replacement text for [start, end)
    confidence: float = 1.0  # fixes below the safe threshold are only suggested
    suggestion: str | None = None
    data: Mapping = field(default_factory=dict)

    def __post_init__(self):
        rule = RuleId(self.rule)
        if rule.base not in REGISTRY:
            raise KeyError(f"rule {rule!r} is not in findings.REGISTRY")
        object.__setattr__(self, "rule", rule)
        object.__setattr__(self, "severity", Severity(self.severity))
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))

    @property
    def spec(self) -> RuleSpec:
        return REGISTRY[self.rule.base]

    @property
    def fixable(self) -> bool:
        return self.fix is not None

    def with_data(self, **kw) -> Finding:
        return replace(self, data={**self.data, **kw})


# id: (name, advice)
_CATALOGUE: dict[str, tuple[str, str]] = {
    # ---------------------------------------------------------------- vocabulary
    "B1": (
        "flagged verb",
        "Replace AI-correlated verbs (delve, leverage, utilize, foster...) with plain ones, keeping inflection.",
    ),
    "B2": (
        "flagged adjective",
        "Replace AI-correlated adjectives (robust, seamless, pivotal, crucial...) or cut them. Keep terms of art (robust estimator).",
    ),
    "B3": (
        "flagged noun",
        "Replace AI-correlated nouns (tapestry, realm, testament, landscape...) with the plain or specific noun.",
    ),
    "B4": (
        "flagged phrase",
        'Cut stock phrases ("That being said", "At its core", "It is important to note that") and state the point.',
    ),
    "B5": (
        "quiet collocation",
        "Cut 'quiet/quietly' attached to an abstract quality or a transformation verb; say what happened.",
    ),
    "B6": (
        "credibility insistence",
        "Keep at most one of real/actual/genuine/truly; replace the rest with the specific the source gives.",
    ),
    "B7": ("nominalization", "Unpack 'the X-tion of Y' chains into verbs with a known agent."),
    "B8": ("abstract container noun", "Name the concrete thing instead of framework/ecosystem/stakeholders/landscape."),
    "B9": ("empty intensifier", "Cut 'significantly', 'effectively' and similar unless the source gives a figure."),
    "B10": (
        "uniform hedging",
        "Keep the source's hedges, but swap stock hedges for plain ones and drop those that mark no limit.",
    ),
    "B11": ("elegant variation", "Use the same word for the same thing instead of rotating synonyms."),
    # ---------------------------------------------------------------- contrast
    "C1": (
        "copula flip",
        "Rewrite 'It's not X. It's Y.' as the positive claim alone. More than one per piece is the reflex.",
    ),
    "C2": ("hedged aphorism", "Rewrite 'The hard part is rarely X. It's Y.' as a direct statement of Y."),
    "C3": ("disclaimer reversal", "Cut 'I won't pretend this is easy. But...' and state the claim."),
    "C4": ("verb mirror", "Rewrite 'A carries X. It never carries Y.' as one positive claim."),
    "C5": ("staccato negation", "Cut stacked 'Not a X. Not a Y.' fragments and state what it is."),
    "C6": (
        "inline contrast pair",
        "Drop the rejected twin in 'is X, not Y' unless it corrects a fact or fixes a scope.",
    ),
    "C7": ("graded contrast", "Rewrite 'less about X, more about Y' as 'about Y'. Twice in a piece is the tic."),
    "C8": ("not-because fragment", "Rewrite 'Not because X, but because Y' as the positive reason."),
    "C9": ("not just X but Y", "Rewrite 'not just X, but also Y' as a plain conjunction."),
    "C10": (
        "rather-than reflex",
        "Too many 'rather than' contrasts; state what is done and drop the rejected alternative.",
    ),
    "C11": ("more-than-a frame", "Rewrite 'X is more than a Y; it's Z' as the claim about Z."),
    # ---------------------------------------------------------------- frames and beats
    "D1": (
        "pronouncement frame",
        "Lead with the concrete claim instead of 'What matters here is...' or 'The point of X is...'.",
    ),
    "D2": ("maxim closer", "End the section on its last concrete point instead of a short abstract aphorism."),
    "D3": (
        "importance flag",
        "Show the consequence instead of announcing that something matters ('this matters because').",
    ),
    "D4": (
        "frame opener",
        "Cut 'When it comes to', 'In a world where', 'That's where X comes in' and open on the specific.",
    ),
    "D5": ("announced procedure", "Delete 'Let's break this down' style announcements and start."),
    "D6": (
        "instructed analogy",
        "Make the analogy's mapping explicit or describe the thing plainly instead of 'Think of it as...'.",
    ),
    "D7": ("withheld insight", "Lead with the insight instead of 'Here's the kicker' or 'What nobody tells you'."),
    "D8": (
        "meta label",
        "Replace labels that name the text's own format ('In brief', 'This guide walks you through') with content.",
    ),
    "D9": (
        "appended significance label",
        "Cut the part of a heading that only promises importance ('Method, and why this one').",
    ),
    "D10": ("question-fragment beat", "State 'The best part? It's free.' as a declarative."),
    "D11": ("pivotal-role padding", "Replace 'plays a key role in X' with the verb: 'catches X'."),
    "D12": ("false candour", "Delete 'Honestly?' openers and appended 'and I won't pretend otherwise'."),
    "D13": (
        "upbeat forecast ending",
        "End on the last concrete fact instead of 'Looking ahead' or 'As the field continues to evolve'.",
    ),
    "D14": ("signposted conclusion", "Cut 'In conclusion', 'To sum up' and state the last point."),
    "D15": ("backward self-reference", "Cut 'As mentioned above' and restate the point in a few words."),
    "D16": (
        "unsolicited reassurance",
        "Cut 'You're not alone', 'If you've ever struggled', 'Let that sink in'; give the concrete fact.",
    ),
    "D17": (
        "clipped verdict / caption",
        "Replace 'Tutoring stays.' or 'One app, every chat.' with who decided or what the thing shows.",
    ),
    "D18": (
        "stock heading",
        "Replace headings like 'Closing Thoughts', 'The Road Ahead' or 'The Secret Sauce' with what the section says.",
    ),
    "D19": (
        "one-line dramatic paragraph",
        "Fold a lone short line such as 'Enter quantum computing.' into the paragraph before or after it.",
    ),
    "D20": (
        "rhetorical reader question",
        "Drop 'You might wonder why...' and 'If X is so good, why...?' and state the answer the next sentence gives.",
    ),
    # ---------------------------------------------------------------- syntax
    "E1": ("that-clause subject", "Restructure 'That X is noteworthy' so the fact comes first."),
    "E2": ("trailing participle", "Delete a trailing ', underscoring/highlighting...' clause that adds no fact."),
    "E3": ("noun-participle fragment", "Give 'The homepage, reimagined.' a subject and a real verb."),
    "E4": ("cause-to-benefit 'so'", "Keep one half of 'mechanism, so benefit' unless the causal link is needed."),
    "E5": ("periphrastic verb", "Use the direct verb: 'is able to process' -> 'processes'."),
    "E6": (
        "copula dodge",
        "Use 'is' instead of 'serves as/stands as'; replace 'represents a shift' with what changed.",
    ),
    "E7": ("copula run", "Three 'is/are/was' sentences in a row; give one a stronger verb if the source supports it."),
    "E8": ("enumeration stacking", "Break runs of three-item lists; list as many items as there are, in prose."),
    "E9": ("distant subject and verb", "Move heavy modifiers so subject and verb sit close together."),
    "E10": ("em-dash", "Replace em-dashes with commas, parentheses or a full stop."),
    "E11": ("staged colon", "Put the point first instead of staging it behind a colon."),
    "E12": ("anaphora run", "Three or more sentences open on the same word; keep it only if it builds."),
    "E13": (
        "stock transition",
        "Drop Furthermore/Moreover/Additionally; use And/Also/So/But where a bridge is needed.",
    ),
    "E14": ("chained cohesion", "Break 'This enables... This means... This in turn...' chains."),
    # ---------------------------------------------------------------- tone
    "F1": (
        "balancing hedge",
        "Replace 'While X has benefits, it also carries risks' with the specific cost and who bears it.",
    ),
    "F2": ("vague authority", "Name the study, person or body, or state the claim as the writer's own view."),
    "F3": ("emotion inventory", "Show the feelings through action instead of 'a mix of pride and sadness'."),
    "F4": ("stock fiction phrase", "Replace stock fiction phrases with what this character would do or notice."),
    "F5": ("default character name", "Rename model-default character names unless the source gave them."),
    "F6": ("metaphorical carry", "Name the actor and the effect instead of 'the layout carries the argument'."),
    "F7": (
        "time noun as agent",
        "Name the person: 'Busy season eats the Fridays' -> 'No billiards from January to April'.",
    ),
    "F8": (
        "chatbot residue",
        "Delete text addressed to the requester ('Certainly! Here is...', 'Would you like me to...').",
    ),
    "F9": ("brochure puffery", "State geography and facts instead of nestled/vibrant/bustling/hidden gem."),
    "F10": (
        "despite-challenges formula",
        "Replace the despite-challenges formula with specific problems and responses.",
    ),
    "F11": (
        "didactic disclaimer",
        "Cut 'it's worth noting', 'not widely documented', 'based on the available information'.",
    ),
    "F12": ("formatting habit", "Drop bold-label-colon bullets and emoji headings unless the house style wants them."),
    "F13": ("said-verb rotation", "Use 'says' consistently instead of rotating notes/explains/emphasizes."),
    "F14": (
        "grand historical claim",
        "Cut 'one of the most significant shifts in human history' and say what changes, for whom and when.",
    ),
    # ---------------------------------------------------------------- document
    "G1": ("repeated closer shape", "Sections end on the same shape; end each on its own last fact."),
    "G2": ("repeated section opener", "Sections open with the same transition; start each on its subject."),
    "G3": (
        "uniform sentence length",
        "Sentence lengths sit in a narrow band. Let length follow content; do not add fragments for rhythm.",
    ),
    # ---------------------------------------------------------------- reader (someone who was not there)
    "R1": (
        "private date label",
        "Replace a date used as a name (the 03-14 build, since 2026-05-02) with what it refers to: the build that added the cache, the meeting on 2 May.",
    ),
    "R2": (
        "code name in prose",
        "Replace identifiers used as words (snake_case, camelCase, names with digits, project code names) with what the thing is in plain English.",
    ),
    "R3": (
        "term used before it is defined",
        "Define each term, unit and symbol in a few plain words at its first use. Spell out an acronym the first time, with the short form in parentheses.",
    ),
    "R4": ("project notation", "Write symbols the way the project does. Keep reserved symbols for their one meaning."),
    "R5": (
        "bold lead-in",
        "Open the paragraph with its subject in plain text. Use a heading when the bold phrase names a section. "
        "In a list item, drop the bold and start with the subject, or fold the label into the sentence.",
    ),
    "R6": ("dense caption", "Say what each box or mark in the figure is, in words, and which way the arrows run."),
    "R7": ("templated evenness", "Let each paragraph take the length and shape its content needs."),
    "P": (
        "model tell",
        "This n-gram is strongly over-used by the detected model relative to human writing; rephrase it plainly.",
    ),
}


# how rules interact; everything not listed takes the RuleSpec defaults
_INTERACTIONS: dict[str, dict] = {
    **{r: dict(may_touch_protected=True) for r in ("C1", "C5", "D5", "F8")},
    # R5 owns bold lead-ins: the colon of "**The loop:** ..." is not a staged reveal
    "E11": dict(yields_to=("R5",), yield_slack=2),
    # a tell inside a span a rule already reports ("rather than" under C10) says nothing new
    "P": dict(yields_to=("*",)),
    # R7 is a document-shape hint and stays info in reports
    **{f"R{i}": dict(calibrated=False, genre_raise=("report",)) for i in range(1, 7)},
    "R7": dict(calibrated=False),
}

REGISTRY: dict[str, RuleSpec] = {
    rid: RuleSpec(rid, name, advice, **_INTERACTIONS.get(rid, {})) for rid, (name, advice) in _CATALOGUE.items()
}
# read-only view for older callers: id -> (name, advice)
RULES: dict[str, tuple[str, str]] = {rid: (s.name, s.advice) for rid, s in REGISTRY.items()}


def rule_name(rule: str) -> str:
    spec = REGISTRY.get(RuleId(rule).base)
    return spec.name if spec else rule


def rule_advice(rule: str) -> str:
    spec = REGISTRY.get(RuleId(rule).base)
    return spec.advice if spec else ""
