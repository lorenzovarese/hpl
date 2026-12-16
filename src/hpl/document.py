"""Markdown-aware document model.

The text is split into blocks (headings, paragraphs, list items, quotes, code).
Each lintable block is parsed with spaCy on a *masked* copy of its text: inline
markdown is blanked out character for character, so every offset in the parse
is also an offset in the original text.
"""
from __future__ import annotations

import bisect
import functools
import os
import re
from dataclasses import dataclass, field

PROTECTED_ENTS = {
    "PERSON", "ORG", "GPE", "LOC", "FAC", "NORP", "PRODUCT", "EVENT",
    "WORK_OF_ART", "LAW", "DATE", "TIME", "MONEY", "PERCENT", "QUANTITY",
    "CARDINAL", "ORDINAL", "LANGUAGE",
}

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+")
_QUOTE = re.compile(r"^\s*>")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TABLE = re.compile(r"^\s*\|")
_HR = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_DIV = re.compile(r"^\s*:{3,}")             # Pandoc/Quarto fenced div: ::: notes, ::::
_FRONT_END = re.compile(r"^(?:---|\.\.\.)\s*$")

_INLINE_CODE = re.compile(r"`[^`\n]+`")
# inline TeX: $...$ with no space inside the delimiters, so "$5 and $10" stays text
_MATH = re.compile(r"(?<![\\$])\$(?![\s$])[^$\n]+?(?<![\s\\])\$(?![\d$])")
_DISPLAY_MATH = re.compile(r"^\s*(?:\$\$|\\\[)")
_URL = re.compile(r"https?://\S+")
_LINK = re.compile(r"\[([^\]\n]+)\]\(([^)\n]+)\)")
# inline HTML: a tag needs a letter right after "<" and well-formed attributes, so "a < b > c" stays text
_HTML = re.compile(r"<!--.*?-->|</?[A-Za-z][A-Za-z0-9-]*"
                   r"(?:\s+[A-Za-z_:][\w:.-]*(?:\s*=\s*(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"'=<>`]+))?)*\s*/?>")
_EMPH = re.compile(r"(\*\*|__|(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*]))")
_WORD_AT = re.compile(r"[^\W\d_][\w'’-]*")
_QUOTED = re.compile(r"\"[^\"\n]{1,400}\"|“[^”\n]{1,400}”")


@functools.lru_cache(maxsize=1)
def nlp():
    # imported here so that `hpl rules`, `--help` and option checks never load spaCy
    import spacy
    # HPL_SPACY_MODEL=en_core_web_trf for better parses, at roughly 20x the time
    return spacy.load(os.environ.get("HPL_SPACY_MODEL", "en_core_web_sm"))


@dataclass
class Block:
    kind: str          # heading | para | item | quote | code | table
    start: int         # absolute offset of the content (markup prefix excluded)
    end: int
    level: int = 0     # heading level
    section: int = 0   # index of the heading-delimited section
    para: int = -1     # running index over para/item blocks
    doc: object = None  # spaCy Doc of the masked block text

    @property
    def lintable(self) -> bool:
        return self.kind in ("heading", "para", "item")


@dataclass
class Sentence:
    span: object       # spaCy Span
    block: Block
    index: int         # running index over all prose sentences

    @property
    def start(self) -> int:
        return self.block.start + self.span.start_char

    @property
    def end(self) -> int:
        return self.block.start + self.span.end_char

    @property
    def text(self) -> str:
        return self.span.text

    def abs(self, tok) -> tuple[int, int]:
        s = self.block.start + tok.idx
        return s, s + len(tok.text)

    def abs_span(self, span) -> tuple[int, int]:
        return self.block.start + span.start_char, self.block.start + span.end_char


def mask_inline(text: str) -> str:
    """Blank out inline markdown without changing the length of the text."""
    chars = list(text)

    def blank(a, b, keep=None):
        for i in range(a, b):
            if keep is None or not (keep[0] <= i < keep[1]):
                chars[i] = " "

    for m in _LINK.finditer(text):
        # keep the link text, blank brackets and target
        blank(m.start(), m.end(), keep=(m.start(1), m.end(1)))
    for m in _INLINE_CODE.finditer(text):
        # replace code with a neutral noun-like placeholder of the same length
        n = m.end() - m.start()
        word = ("code" + "x" * n)[:n]
        chars[m.start():m.end()] = list(word)
    for m in _MATH.finditer(text):
        # a formula reads as a noun phrase: "so $m=1.2$" -> "so mathx"
        n = m.end() - m.start()
        chars[m.start():m.end()] = list(("math" + "x" * n)[:n])
    for m in _HTML.finditer(text):
        blank(m.start(), m.end())
    for m in _EMPH.finditer(text):
        blank(m.start(), m.end())
    for m in _URL.finditer(text):
        n = m.end() - m.start()
        chars[m.start():m.end()] = list(("url" + "x" * n)[:n])
    return "".join(chars).replace("\n", " ")


@dataclass
class Document:
    text: str
    genre: str = "general"
    blocks: list[Block] = field(default_factory=list)
    sentences: list[Sentence] = field(default_factory=list)
    protected: list[tuple[int, int]] = field(default_factory=list)
    quoted: list[tuple[int, int]] = field(default_factory=list)
    html: list[tuple[int, int]] = field(default_factory=list)      # inline HTML tags and comments
    cache: dict = field(default_factory=dict, repr=False, compare=False)   # per-document results (tell matches)
    _line_starts: list[int] = field(default_factory=list)

    # ------------------------------------------------------------------ build
    @classmethod
    def from_text(cls, text: str, genre: str = "general") -> "Document":
        d = cls(text=text, genre=genre)
        d._line_starts = [0] + [m.end() for m in re.finditer(r"\n", text)]
        d._split_blocks()
        d._parse()
        d._protect()
        return d

    def _split_blocks(self):
        lines = self.text.split("\n")
        pos = 0
        i = 0
        section = 0
        para = 0
        in_code = False
        code_start = 0
        cur: Block | None = None

        def close():
            nonlocal cur, para
            if cur is not None:
                # trim trailing whitespace
                while cur.end > cur.start and self.text[cur.end - 1].isspace():
                    cur.end -= 1
                if cur.end > cur.start:
                    if cur.kind in ("para", "item"):
                        cur.para = para
                        para += 1
                    self.blocks.append(cur)
            cur = None

        offsets = []
        for ln in lines:
            offsets.append(pos)
            pos += len(ln) + 1

        # YAML front matter (Quarto, Jekyll, Hugo) is metadata, never prose
        if lines and lines[0].strip() == "---":
            close_at = next((k for k in range(1, len(lines)) if _FRONT_END.match(lines[k])), None)
            if close_at is not None:
                self.blocks.append(Block("code", 0, offsets[close_at] + len(lines[close_at])))
                i = close_at + 1

        while i < len(lines):
            ln, off = lines[i], offsets[i]
            end = off + len(ln)
            if in_code:
                if _FENCE.match(ln):
                    in_code = False
                    self.blocks.append(Block("code", code_start, end, section=section))
                i += 1
                continue
            if _DISPLAY_MATH.match(ln):
                # $$ ... $$ (or \[ ... \]) on one line or several: formula, never prose
                close()
                closer = "$$" if ln.lstrip().startswith("$$") else "\\]"
                rest = ln.lstrip()[2:]
                j = i
                if closer not in rest:
                    j = next((k for k in range(i + 1, len(lines)) if closer in lines[k]), len(lines) - 1)
                self.blocks.append(Block("code", off, offsets[j] + len(lines[j]), section=section))
                i = j + 1
                continue
            if _FENCE.match(ln):
                close()
                in_code = True
                code_start = off
                i += 1
                continue
            if not ln.strip() or _HR.match(ln) or _DIV.match(ln):
                close()
                i += 1
                continue
            m = _HEADING.match(ln)
            if m:
                close()
                section += 1
                hs = off + m.start(2)
                self.blocks.append(Block("heading", hs, hs + len(m.group(2)),
                                         level=len(m.group(1)), section=section))
                i += 1
                continue
            if _TABLE.match(ln):
                if not (cur and cur.kind == "table"):
                    close()
                    cur = Block("table", off, end, section=section)
                else:
                    cur.end = end
                i += 1
                continue
            if _QUOTE.match(ln):
                if not (cur and cur.kind == "quote"):
                    close()
                    cur = Block("quote", off, end, section=section)
                else:
                    cur.end = end
                i += 1
                continue
            m = _ITEM.match(ln)
            if m:
                close()
                cur = Block("item", off + m.end(), end, section=section)
                i += 1
                continue
            # continuation of an item or a paragraph
            if cur and cur.kind in ("item", "para"):
                cur.end = end
            else:
                close()
                cur = Block("para", off + len(ln) - len(ln.lstrip()), end, section=section)
            i += 1
        close()
        if in_code:
            self.blocks.append(Block("code", code_start, len(self.text), section=section))
        self.blocks.sort(key=lambda b: b.start)

    def _parse(self):
        lintable = [b for b in self.blocks if b.lintable]
        masked = [mask_inline(self.text[b.start:b.end]) for b in lintable]
        for b, doc in zip(lintable, nlp().pipe(masked)):
            b.doc = doc
        idx = 0
        for b in lintable:
            if b.kind == "heading":
                self.sentences.append(Sentence(b.doc[:], b, idx))
                idx += 1
                continue
            for s in b.doc.sents:
                if not s.text.strip():
                    continue
                self.sentences.append(Sentence(s, b, idx))
                idx += 1

    def _protect(self):
        spans = []
        for b in self.blocks:
            if b.kind in ("code", "quote", "table"):
                spans.append((b.start, b.end))
            if b.doc is not None:
                for e in b.doc.ents:
                    if e.label_ in PROTECTED_ENTS:
                        spans.append((b.start + e.start_char, b.start + e.end_char))
        self.quoted = [(m.start(), m.end()) for m in _QUOTED.finditer(self.text)]
        self.html = [(m.start(), m.end()) for m in _HTML.finditer(self.text)]
        for rx in (_INLINE_CODE, _MATH, _URL, _QUOTED, _HTML):
            spans.extend((m.start(), m.end()) for m in rx.finditer(self.text))
        for m in _LINK.finditer(self.text):
            spans.append((m.start(2) - 1, m.end()))
        spans.sort()
        merged = []
        for s, e in spans:
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
            else:
                merged.append((s, e))
        self.protected = merged

    # ---------------------------------------------------------------- helpers
    def cuts_protected(self, start: int, end: int) -> bool:
        """True if [start, end) covers part of a protected span without covering all of it."""
        i = bisect.bisect_left(self.protected, (start, -1))
        for s, e in self.protected[max(0, i - 1):]:
            if s >= end:
                break
            if s < end and start < e and not (start <= s and e <= end):
                return True
        return False

    def touches_html(self, start: int, end: int) -> bool:
        """True if [start, end) overlaps an inline HTML tag: removing one tag of a pair breaks the markup."""
        i = bisect.bisect_left(self.html, (start, -1))
        if i > 0 and self.html[i - 1][1] > start:
            return True
        return i < len(self.html) and self.html[i][0] < end

    def is_protected(self, start: int, end: int) -> bool:
        i = bisect.bisect_right(self.protected, (end, float("inf")))
        for s, e in self.protected[max(0, i - 3):i + 1]:
            if s < end and start < e:
                return True
        return False

    def capitalisable(self, i: int) -> bool:
        """True if the word at offset i is ordinary lowercase English that may get a capital.

        Mixed-case names (iPhone, macOS, eBay), URLs, e-mail addresses and file names
        (config.yaml) keep their spelling when a fix moves them to the start of a sentence.
        """
        m = _WORD_AT.match(self.text, i)
        if not m or not m.group().islower():
            return False
        return not re.match(r"[.:/@]\w|://", self.text[m.end():m.end() + 3])

    def in_quote(self, start: int, end: int) -> bool:
        """True if the span sits inside quoted speech or a quote block."""
        for s, e in self.quoted:
            if s <= start and end <= e:
                return True
        return any(b.kind == "quote" and b.start <= start and end <= b.end for b in self.blocks)

    def linecol(self, offset: int) -> tuple[int, int]:
        i = bisect.bisect_right(self._line_starts, offset) - 1
        return i + 1, offset - self._line_starts[i] + 1

    @property
    def prose(self) -> list[Sentence]:
        """Sentences from paragraphs and list items (headings excluded)."""
        return [s for s in self.sentences if s.block.kind != "heading"]

    @property
    def headings(self) -> list[Block]:
        return [b for b in self.blocks if b.kind == "heading"]

    def paragraphs(self) -> list[list[Sentence]]:
        out: dict[int, list[Sentence]] = {}
        for s in self.prose:
            out.setdefault(s.block.para, []).append(s)
        return [out[k] for k in sorted(out)]

    def sections(self) -> list[list[Sentence]]:
        out: dict[int, list[Sentence]] = {}
        for s in self.prose:
            out.setdefault(s.block.section, []).append(s)
        return [out[k] for k in sorted(out)]

    @property
    def n_words(self) -> int:
        return sum(1 for s in self.prose for t in s.span if t.is_alpha)
