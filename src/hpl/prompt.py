"""Build a trimmed LLM editing prompt that covers only the rules that fired."""
from __future__ import annotations

from collections import OrderedDict

from .findings import rule_advice, rule_name
from .lint import Result

HEADER = """Edit the text below "=====" so it reads as if a specific, opinionated person wrote it.

Hard constraints:
- Change how the text is written, never what it says. Keep every claim, name, number, date, quotation and hedge. Add no fact; use a marked placeholder such as [number] if one is missing.
- Edit only the flagged passages listed below. Leave every other sentence exactly as it is. Some passages need a heavy rewrite, others a one-word change: do not apply edits uniformly.
- Do not add fragments, asides, idioms or informal words to make the text look human.
- No em-dashes.
- Return only the edited text, with no preface and no closing remarks.
"""


READER_BLOCK = """Write for a reader who was not there:
- Define every term, unit, symbol and acronym from scratch before its first use, in plain words.
- Give each design or architecture a letter (A, B, C...) and a small diagram: input -> trained part -> output.
- Draw each experiment as a pipeline that ends in the same common test.
- Use the same letters in the results, so each number points back to a diagram.
- Keep every fact, number and hedge of the original."""


def build(res: Result, max_items: int = 80) -> str:
    doc = res.doc
    fs = [f for f in res.findings if f.severity in ("error", "warn")]
    rules = OrderedDict()
    for f in fs:
        key = f.rule.split(":")[0]
        rules.setdefault(key, 0)
        rules[key] += 1

    lines = [HEADER, "Rules that apply to this text:"]
    for r, n in rules.items():
        lines.append(f"- {rule_name(r)} ({n}x): {rule_advice(r)}")
    lines.append("")
    lines.append("Flagged passages (line: excerpt -> problem):")
    for f in fs[:max_items]:
        ln, _ = doc.linecol(f.start)
        excerpt = doc.text[f.start:f.end].replace("\n", " ")
        if len(excerpt) > 160:
            excerpt = excerpt[:157] + "..."
        hint = f" Suggestion: {f.suggestion}." if f.suggestion else ""
        lines.append(f"- L{ln}: \"{excerpt}\" -> {f.message}.{hint}")
    if len(fs) > max_items:
        lines.append(f"- ... and {len(fs) - max_items} more of the same kinds.")
    if any(f.rule.startswith("R") for f in res.findings):
        lines += ["", READER_BLOCK]
    lines += ["", "=====", "", doc.text]
    return "\n".join(lines)
