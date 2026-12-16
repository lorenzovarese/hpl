"""Build a trimmed LLM editing prompt that covers only the rules that fired."""

from __future__ import annotations

from collections import OrderedDict

from .findings import Severity, rule_advice, rule_name
from .fixer import SAFE_CONFIDENCE
from .lint import Result

INTRO = 'Edit the text below "=====" so it reads as if a specific, opinionated person wrote it.'

CONSTRAINTS = """- Change how the text is written, never what it says. Keep every claim, name, number, date, quotation and hedge. Add no fact; use a marked placeholder such as [number] if one is missing.
- Do not add fragments, asides, idioms or informal words to make the text look human.
- No em-dashes.
- Return only the edited text, with no preface and no closing remarks."""

SCOPE_STRICT = (
    "- Edit only the flagged passages listed below. Leave every other sentence exactly as it is. "
    "Some passages need a heavy rewrite, others a one-word change: do not apply edits uniformly."
)
SCOPE_TWO_PASS = (
    "- Start with the flagged passages listed below. Some need a heavy rewrite, others a one-word change: "
    "do not apply edits uniformly. Then make the paragraph pass described after them. "
    "Leave every other sentence exactly as it is."
)
SCOPE_DEFINITIONS = " A short definition at the first use of a term is allowed anywhere (see below)."

# the linter cannot see these habits reliably, so the LLM gets one bounded pass at them
PARAGRAPH_PASS = """Paragraph pass, after the flagged passages. Make one pass over whole paragraphs for these habits only:
- a one-line dramatic paragraph ("Enter X.")
- a stock heading ("Closing Thoughts", "The Road Ahead")
- a rhetorical question that the next sentence answers
- a trailing ", -ing" clause that adds no fact
- a short punchy closing line
Change at most one sentence per paragraph. Keep every fact."""

READER_TERMS = """Write for a reader who was not there:
- Define every term, unit, symbol and acronym in plain words at or before its first use.
- A short definition rewrites what the text already assumes, so it does not count as a new fact.
- Keep every fact, number and hedge of the original."""

READER_DESIGNS = """Designs and experiments:
- Give each design or architecture a letter (A, B, C...) and a small diagram: input -> trained part -> output.
- Draw each experiment as a pipeline that ends in the same common test.
- Use the same letters in the results, so each number points back to a diagram."""

# reader rules that call for definitions; R5 and R7 are fully covered by their own advice
TERM_RULES = ("R1", "R2", "R3", "R4")
DESIGN_GENRES = ("report", "academic")


def build(res: Result, max_items: int = 80, strict: bool = False) -> str:
    """The prompt for `res`. `strict` keeps the LLM to the flagged passages, with no paragraph pass."""
    doc = res.doc
    fs = [f for f in res.findings if f.severity is not Severity.INFO]
    fired = {f.rule.base for f in res.findings}
    terms = bool(fired & set(TERM_RULES))
    designs = "R6" in fired or (doc.genre in DESIGN_GENRES and bool(fired & {*TERM_RULES, "R6"}))

    scope = SCOPE_STRICT if strict else SCOPE_TWO_PASS
    if terms:
        scope += SCOPE_DEFINITIONS
    lines = [INTRO, "", "Hard constraints:", CONSTRAINTS.splitlines()[0], scope, *CONSTRAINTS.splitlines()[1:], ""]

    rules = OrderedDict()
    for f in fs:
        rules[f.rule.base] = rules.get(f.rule.base, 0) + 1
    lines.append("Rules that apply to this text:")
    for r, n in rules.items():
        lines.append(f"- {rule_name(r)} ({n}x): {rule_advice(r)}")
    lines.append("")
    lines.append("Flagged passages (line: excerpt -> problem):")
    for f in fs[:max_items]:
        ln, _ = doc.linecol(f.start)
        excerpt = doc.text[f.start : f.end].replace("\n", " ")
        if len(excerpt) > 160:
            excerpt = excerpt[:157] + "..."
        hint = f" Suggestion: {f.suggestion}." if f.suggestion else ""
        if f.fix is not None and f.confidence < SAFE_CONFIDENCE:
            # a low-confidence swap ("revolutionize" -> "change") can be wrong in context
            hint += " Check first: change it only if it is vague here."
        lines.append(f'- L{ln}: "{excerpt}" -> {f.message}.{hint}')
    if len(fs) > max_items:
        lines.append(f"- ... and {len(fs) - max_items} more of the same kinds.")
    if not strict:
        lines += ["", PARAGRAPH_PASS]
    if terms:
        lines += ["", READER_TERMS]
    if designs:
        lines += ["", READER_DESIGNS]
    lines += ["", "=====", "", doc.text]
    return "\n".join(lines)
