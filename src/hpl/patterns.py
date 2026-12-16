"""Regex rules.

The rules themselves are data, in data/patterns.yaml: its header documents the
fields, scopes and actions. This module runs them: one sentence at a time,
case-insensitive, with plain apostrophes widened to match ' and ’.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from . import ruledata
from .findings import Finding


@dataclass
class Pattern:
    rule: str
    rx: str
    msg: str
    scope: str = "sentence"
    action: str = "flag"
    severity: str = "warn"
    conf: float = 1.0
    genres: tuple = ()  # empty = all genres
    skip_genres: tuple = ()
    unless_ents: tuple = ()  # skip if the sentence has one of these entity labels
    unless: str | None = None  # skip if this regex matches the sentence
    suggest: str | None = None

    def compiled(self):
        if not hasattr(self, "_c"):
            src = ruledata.widen(self.rx)
            if self.scope in ("start", "first"):
                src = r"^\s*(?:" + src + ")"
            self._c = re.compile(src, re.I)
            self._u = re.compile(ruledata.widen(self.unless), re.I) if self.unless else None
        return self._c


def load() -> list[Pattern]:
    """The rules in data/patterns.yaml, validated by ruledata.PatternSpec."""
    return [Pattern(**spec.model_dump()) for spec in ruledata.patterns()]


PATTERNS: list[Pattern] = load()


def bare_headings(doc) -> list:
    """One-line paragraphs that read as headings: plain-text input has no # to mark them.

    A short line of at most eight words with no closing punctuation, between other blocks.
    """
    out = []
    for b in doc.blocks:
        if b.kind != "para" or b.doc is None:
            continue
        text = doc.text[b.start : b.end]
        if "\n" in text or text.rstrip()[-1:] in ".!?:;,\"'”’)":
            continue
        if 1 <= sum(1 for t in b.doc if t.is_alpha) <= 8:
            out.append(b)
    return out


def _mk(p: Pattern, start: int, end: int, msg: str | None = None, fix=None, conf=None, **data):
    return Finding(p.rule, start, end, msg or p.msg, p.severity, fix, p.conf if conf is None else conf, p.suggest, data)


def run(doc) -> list[Finding]:
    out: list[Finding] = []
    prose = doc.prose
    last_para = prose[-1].block.para if prose else None
    counters: dict[str, list[Finding]] = {}

    for p in PATTERNS:
        if p.genres and doc.genre not in p.genres:
            continue
        if p.skip_genres and doc.genre in p.skip_genres:
            continue
        rx = p.compiled()
        if p.scope in ("heading", "heading_like"):
            blocks = doc.headings + (bare_headings(doc) if p.scope == "heading_like" else [])
            targets = [(b.start, doc.text[b.start : b.end], None) for b in blocks]
        elif p.scope == "first":
            targets = [(x.start, x.text, x) for x in prose[:2]]
        elif p.scope == "last_para":
            targets = [(s.start, s.text, s) for s in prose if s.block.para == last_para]
        else:
            targets = [(s.start, s.text, s) for s in prose]

        for base, text, sent in targets:
            if sent is not None and p.unless_ents and any(e.label_ in p.unless_ents for e in sent.span.ents):
                continue
            if p._u is not None and p._u.search(text):
                continue
            for m in rx.finditer(text):
                s, e = base + m.start(), base + m.end()
                # leading whitespace from the ^\s* anchor is not part of the finding
                while s < e and doc.text[s].isspace():
                    s += 1
                if p.action == "flag":
                    out.append(_mk(p, s, e))
                elif p.action == "count":
                    counters.setdefault(p.rule, []).append(_mk(p, s, e))
                elif p.action == "delete":
                    out.append(_delete(doc, p, s, e, base, sent))
                elif p.action == "delete_sentence":
                    out.append(_delete_sentence(doc, p, sent))
                elif p.action == "graded":
                    # "less about X and more about Y" -> "about Y"
                    out.append(_mk(p, s, e, fix=m.group(1), conf=0.85))
                else:
                    out.append(_mk(p, s, e, fix=m.expand(p.action)))
                if p.scope in ("start", "first"):
                    break

    # budget-based rules
    c10 = counters.get("C10", [])
    if len(c10) >= 3:
        out += [
            replace(
                f, message=f"rather-than contrast ({len(c10)} in this text; Opus 5.5 over-uses 'as a X rather than')"
            )
            for f in c10
        ]
    d20 = counters.get("D20", [])
    out += [
        replace(
            f,
            severity="warn" if len(d20) >= 2 else "info",
            message=f.message + f" ({len(d20)} in this text; one may be deliberate)",
        )
        for f in d20
    ]
    d9 = counters.get("D9", [])
    out += [
        replace(
            f,
            severity="error" if len(d9) >= 2 else "info",
            message=f.message + f" ({len(d9)} in this text; one may be deliberate)",
        )
        for f in d9
    ]
    return out


def _cap_next(doc, end: int) -> tuple[int, str]:
    """Return (new_end, replacement_tail) that capitalises the next word, when that is safe."""
    j = end
    while j < len(doc.text) and doc.text[j] in " \t*_\"'“‘(":
        j += 1
    if doc.capitalisable(j):
        return j + 1, doc.text[end:j] + doc.text[j].upper()
    return end, ""


def _delete(doc, p, s, e, base, sent):
    at_start = sent is not None and s <= sent.start + 2
    fix = ""
    if at_start:
        if e >= sent.end - 1:  # the match is the whole sentence ("Honestly?")
            while e < len(doc.text) and doc.text[e] in " \t":
                e += 1
        e, fix = _cap_next(doc, e)
    return _mk(p, s, e, fix=fix)


def _delete_sentence(doc, p, sent):
    s, e = sent.start, sent.end
    # swallow following whitespace inside the block
    while e < sent.block.end and doc.text[e] in " \t":
        e += 1
    if s <= sent.block.start and e >= sent.block.end:
        # the sentence is the whole block: remove the block and its blank line
        while e < len(doc.text) and doc.text[e] in " \t\n":
            e += 1
        if e >= len(doc.text):  # last block: eat the blank line before it instead
            while s > 0 and doc.text[s - 1] in " \t\n":
                s -= 1
    elif e >= len(doc.text) or doc.text[e] == "\n" or e >= sent.block.end:
        # the sentence ends its line: take the space before it, or the line keeps a trailing space
        while s > sent.block.start and doc.text[s - 1] in " \t":
            s -= 1
    return _mk(p, s, e, fix="")
