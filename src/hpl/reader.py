"""Reader rules (R): can someone who was not there follow the text?

R1 private date labels, R2 code names in prose, R3 terms used before they are
defined, R4 project notation (from .hpl.yaml), R5 bold lead-ins, R6 dense
captions, R7 paragraphs that all share one shape. Everything here is regex,
spaCy and counting. The judgment calls (letters for designs, diagrams) live in
the prompt that `hpl prompt` builds.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter

from .config import Settings
from .document import _MATH
from .findings import Finding

# ------------------------------------------------------------------ helpers
_DATE = re.compile(r"\b(?:(?P<iso>\d{4}-\d{2}-\d{2})|(?P<md>\d{2}-\d{2})|(?P<dm>\d{2}\.\d{2}))\b(?![.\d-])")
_DATE_TRIGGER = re.compile(r"\b(?:the|since|in)\s+$", re.I)
_UNIT_AFTER = re.compile(r"\s*(?:%|bp\b|ms\b|s\b|x\b|×|times\b|days?\b|steps?\b|years?\b|paths?\b|percent\b|[kKM]\b)")
_SNAKE = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b")
_CAMEL = re.compile(r"\b[a-z]{3,}[A-Z][A-Za-z0-9]*\b")  # not iOS, mRNA, sRGB, dBA
_DIGITS = re.compile(r"(?<![\w-])[A-Za-z]+\d+[A-Za-z0-9]*(?![\w-])")  # not the v3 of large-v3
_BACKTICK_WORD = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{2,})`")
_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]*[A-Z](?=s?\b)")
KNOWN_ACRONYMS = {
    "GPU",
    "GPUs",
    "CPU",
    "CPUs",
    "PDF",
    "URL",
    "API",
    "AI",
    "ML",
    "US",
    "UK",
    "EU",
    "CEO",
    "PhD",
    "OK",
    "TV",
    "II",
    "III",
    "IV",
    "VI",
    "HTML",
    "CSV",
    "JSON",
    "USD",
    "EUR",
    "CHF",
    "FAQ",
    "PS",
    "PC",
    "PCs",
    "DVD",
    "CD",
    "RAM",
    "USB",
    "GPS",
    "UTC",
    "GMT",
    "NASA",
    "FBI",
    "CIA",
    "UN",
    "NATO",
    "DNA",
    "RNA",
    "IT",
    "HR",
    "AM",
    "PM",
    "DIY",
    "SUV",
    "LED",
    "LCD",
    "WiFi",
    "BBC",
    "CNN",
    "NBA",
    "NFL",
    "TL",
    "DR",
    "XML",
    "HTTP",
    "HTTPS",
    "SQL",
    "KB",
    "MB",
    "GB",
    "TB",
    "FPS",
    "HD",
    "UHD",
    "NVIDIA",
    "AMD",
    "IBM",
    "SSD",
    "LLM",
    "LLMs",
    "MP3",
    "MP4",
    # file names every developer knows
    "README",
    "LICENSE",
    "TODO",
    "CHANGELOG",
}
_BOLD_LEAD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_CAPTION = re.compile(
    r"!\[(?P<a>[^\]\n]+)\]\(|fig-cap\s*[:=]\s*\"(?P<b>[^\"\n]+)\"|^(?:Figure|Fig\.)\s*\d+[.:]\s*(?P<c>.+)$", re.M
)
_PROCESS = re.compile(
    r"\b(?:step|steps|loop|pipeline|flow|flows|trained|trains|feeds?|passes|input|inputs|output|"
    r"outputs|stage|stages|then|goes|sent|sends)\b",
    re.I,
)
_DIRECTION = re.compile(r"\b(?:from|to|then|left|right|arrows?|top|bottom|above|below|into|back)\b|→|->|←", re.I)
_DEF_SECTION = re.compile(r"(?i)\b(?:definitions?|glossary|notation|terms|abbreviations)\b")
_REF_SECTION = re.compile(r"(?i)\b(?:references|bibliography|sources|literature)\b")
_SOURCE_LINE = re.compile(r"^\W*(?:sources?|data|credit)\s*:", re.I)
DATE_NAME_ADVICE = "say what it refers to (the build that added the cache, the meeting on 2 May)"


def _F(rule, s, e, msg, sev="warn", fix=None, conf=1.0, suggest=None, **data):
    return Finding(rule, s, e, msg, sev, fix, conf, suggest, data)


def _block_text(doc, b) -> str:
    return doc.text[b.start : b.end]


def _section_headings(doc) -> dict[int, str]:
    return {b.section: _block_text(doc, b) for b in doc.blocks if b.kind == "heading"}


def _allowed_zone(doc, s, heads) -> bool:
    """Footnotes, reference lists and figure source notes may carry bare dates."""
    bt = _block_text(doc, s.block).lstrip()
    if bt.startswith("[^") or re.match(r"\[\d+\]", bt) or _SOURCE_LINE.match(bt):
        return True
    return bool(_REF_SECTION.search(heads.get(s.block.section, "")))


def _is_footnote(doc, s) -> bool:
    return _block_text(doc, s.block).lstrip().startswith("[^")


def math_spans(doc) -> list[tuple[int, int, str]]:
    """Every $...$ and $$...$$ span of the original text, outside fenced code and front matter."""
    out = []
    for b in doc.blocks:
        t = _block_text(doc, b)
        if b.kind == "code":
            if t.lstrip().startswith(("$$", "\\[")):
                out.append((b.start, b.end, t))
            continue
        for m in _MATH.finditer(t):
            out.append((b.start + m.start(), b.start + m.end(), m.group()))
    return out


# ------------------------------------------------------------------ R1
def r1(doc) -> list[Finding]:
    out, heads = [], _section_headings(doc)
    for s in doc.prose:
        if _allowed_zone(doc, s, heads):
            continue
        for m in _DATE.finditer(s.text):
            a, b = s.start + m.start(), s.start + m.end()
            if m.group("md"):
                mo, d = int(m.group("md")[:2]), int(m.group("md")[3:])
            elif m.group("dm"):
                d, mo = int(m.group("dm")[:2]), int(m.group("dm")[3:])
            else:
                mo, d = int(m.group("iso")[5:7]), int(m.group("iso")[8:])
            if not (1 <= mo <= 12 and 1 <= d <= 31):
                continue
            after = s.text[m.end() :]
            if re.match(r"\s*\d{1,2}:\d{2}", after):
                continue  # a timestamp: "2026-12-15 00:28"
            if not m.group("iso") and _UNIT_AFTER.match(after):
                continue
            trigger = _DATE_TRIGGER.search(s.text[: m.start()])
            nxt = next((t for t in s.span if t.idx >= m.end() + (s.start - s.block.start) and not t.is_space), None)
            noun_after = nxt is not None and nxt.pos_ in ("NOUN", "PROPN") and not _UNIT_AFTER.match(" " + nxt.text)
            if trigger or noun_after:
                out.append(_F("R1", a, b, f"date '{m.group()}' used as a name", "warn", suggest=DATE_NAME_ADVICE))
    return out


# ------------------------------------------------------------------ R2
def r2(doc, cfg) -> list[Finding]:
    out = []

    # a backticked word that is also English ("table", "date") reads fine bare; only
    # non-words ("nbins", "perday") are code leaking into prose
    def allowed(word: str) -> bool:
        return any(p.fullmatch(word) for p in cfg.allow)

    from lemminflect import getAllLemmas  # lemminflect imports spaCy; load it only when linting
    from spacy.lang.en.stop_words import STOP_WORDS

    # lemminflect knows open-class words only, so "but" or "and" in backticks would count as code;
    # a stop word is English wherever it appears
    backticked = {
        m.group(1)
        for m in _BACKTICK_WORD.finditer(doc.text)
        if ("_" in m.group(1) or not getAllLemmas(m.group(1).lower()))
        and m.group(1).lower() not in STOP_WORDS
        and not allowed(m.group(1))
    }
    names = cfg.code_names
    for s in doc.prose:
        orig = doc.text[s.start : s.end]
        seen = set()
        for rx, why in (
            (_SNAKE, "snake_case identifier"),
            (_CAMEL, "camelCase identifier"),
            (_DIGITS, "identifier with digits"),
        ):
            for m in rx.finditer(s.text):
                if allowed(m.group()):
                    continue
                seen.add((m.start(), m.end()))
                out.append(
                    _F(
                        "R2",
                        s.start + m.start(),
                        s.start + m.end(),
                        f"code name '{m.group()}' used as a word ({why})",
                        "warn",
                        suggest="name the thing in plain English, or put the identifier in backticks",
                    )
                )
        for w in backticked:
            for m in re.finditer(rf"\b{re.escape(w)}\b", s.text):
                if (m.start(), m.end()) in seen:
                    continue
                seen.add((m.start(), m.end()))
                out.append(
                    _F(
                        "R2",
                        s.start + m.start(),
                        s.start + m.end(),
                        f"'{w}' is code elsewhere in the document but a word here",
                        "warn",
                        suggest="name the thing in plain English",
                    )
                )
        for name, spec in names.items():
            words = name.split()
            rx = r"(?<![\w-])" + r"\s*".join(re.escape(x) for x in words) + r"(?![\w-])"
            for m in re.finditer(rx, s.text):
                if (m.start(), m.end()) in seen or any(e.match(orig[m.start() :]) for e in spec.except_):
                    continue
                if len(words) == 1:
                    tok = next((t for t in s.span if t.idx == m.start() + s.start - s.block.start), None)
                    if (
                        tok is not None
                        and tok.pos_ == "ADJ"
                        and tok.i + 1 < len(tok.doc)
                        and tok.doc[tok.i + 1].pos_ == "NOUN"
                    ):
                        continue  # "dense captions": the English adjective
                seen.add((m.start(), m.end()))
                rep = spec.replace
                out.append(
                    _F(
                        "R2",
                        s.start + m.start(),
                        s.start + m.end(),
                        f"project code name '{m.group()}' used as a word",
                        "warn",
                        fix=rep,
                        conf=0.6,
                        suggest=None if rep else "name the thing in plain English",
                    )
                )
    return out


# ------------------------------------------------------------------ R3
def _term_rx(term: str) -> str:
    parts = [re.escape(w) for w in term.split()]
    body = r"\s+".join(parts)
    return rf"(?<![\w-]){body}(?:s|es)?(?![\w-])"


def _defined(doc, term: str, upto: int, acronym: bool, def_text: str) -> bool:
    t = _term_rx(term)
    flags = 0 if acronym else re.I
    window = doc.text[:upto]
    pats = [
        rf"\(\s*(?:the\s+|an?\s+)?[*_]?{t}[*_]?\s*\)",  # "basis points (bp)", "(the *labels*)"
        rf"{t}[*_]?\s*\(",  # "SLV (stochastic local volatility)"
        rf"(?:we\s+call|called|known\s+as|termed|dubbed)\s+(?:the\s+|an?\s+)?[*_]?{t}",
    ]
    if not acronym:
        pats += [
            rf"{t}[*_]?\s+(?:is|are|means|stands\s+for|denotes|refers\s+to)\b",
            rf"{t}[*_]?,\s+(?:the|an?|i\.e\.)\s",
            rf"(?<![*\w])[*_]{t}[*_](?![*\w])",
        ]  # *bandwidth*: the italic introduction
    if any(re.search(p, window, flags) for p in pats):
        return True
    return bool(def_text) and re.search(rf"(?m)^\W*[*_]*{t}", def_text, flags) is not None


def _symbol_defined(doc, sym: str, spans, upto: int) -> bool:
    srx = rf"(?<![\\A-Za-z]){re.escape(sym)}(?![A-Za-z])"
    for a, _, t in spans:
        if a > upto:
            break
        if re.search(srx + r"\s*(?:\([^()]*\))?\s*=", t):
            return True
    tail = doc.text[: upto + 200]
    return (
        re.search(
            rf"\${re.escape(sym)}\$[*_]?\s+(?:is|denotes|means|stands\s+for)\b|\${re.escape(sym)}\$,\s+the\s", tail
        )
        is not None
    )


def r3(doc, cfg) -> tuple[list[Finding], dict[str, int | None]]:
    """First undefined use of each acronym and glossary term. Also returns, per term, where it is defined."""
    out = []
    heads = _section_headings(doc)
    def_text = "\n".join(
        _block_text(doc, b)
        for b in doc.blocks
        if b.kind in ("para", "item") and _DEF_SECTION.search(heads.get(b.section, ""))
    )
    known = KNOWN_ACRONYMS | set(cfg.known_acronyms)
    prose = [
        s for s in doc.prose if not _is_footnote(doc, s) and not _DEF_SECTION.search(heads.get(s.block.section, ""))
    ]
    firsts: dict[str, tuple] = {}
    for s in prose:
        letters = [c for c in s.text if c.isalpha()]
        shouting = len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.6
        for m in _ACRONYM.finditer(s.text):
            a = s.start + m.start()
            if (
                shouting
                or re.search(rf"\b{m.group().lower()}\b", doc.text)
                or re.match(r"\.[a-z]{1,4}\b", s.text[m.end() :])
            ):  # a file name: CLAUDE.md
                continue  # "FREE shipping", "NEW": a shouted word
            if m.group() not in known and m.group() not in firsts and not doc.in_quote(a, a + len(m.group())):
                firsts[m.group()] = (a, a + len(m.group()), s, True)
        for term in cfg.terms:
            if term in firsts:
                continue
            m = re.search(_term_rx(term), s.text, re.I)
            if m and not doc.in_quote(s.start + m.start(), s.start + m.end()):
                firsts[term] = (s.start + m.start(), s.start + m.end(), s, False)
    status: dict[str, int | None] = {}
    for term, (a, b, s, acronym) in sorted(firsts.items(), key=lambda kv: kv[1][0]):
        if _defined(doc, term, s.end, acronym, def_text):
            status[term] = a
            continue
        status[term] = None
        if acronym:
            out.append(
                _F(
                    "R3",
                    a,
                    b,
                    f"acronym '{term}' with no expansion at its first use",
                    "error",
                    suggest="spell it out the first time, with the acronym in parentheses",
                )
            )
        else:
            out.append(
                _F(
                    "R3",
                    a,
                    b,
                    f"first use of '{term}' with no definition before it",
                    "warn",
                    suggest="define it here in a few plain words, or earlier",
                )
            )
    spans = math_spans(doc)
    for sym in cfg.symbols:
        srx = rf"(?<![\\A-Za-z]){re.escape(sym)}(?![A-Za-z])"
        first = next(((a + m.start(), a + m.end()) for a, b, t in spans if (m := re.search(srx, t))), None)
        if first is None:
            continue
        ok = _symbol_defined(doc, sym, spans, first[1])
        status[sym] = first[0] if ok else None
        if not ok:
            out.append(
                _F(
                    "R3",
                    first[0],
                    first[1],
                    f"symbol '{sym}' used before it is defined",
                    "warn",
                    suggest="say in words what it stands for at its first use",
                )
            )
    return out, status


# ------------------------------------------------------------------ R4
def r4(doc, cfg) -> list[Finding]:
    out = []
    spans = math_spans(doc)
    sent_at = {}
    for s in doc.prose:
        sent_at[s.start] = s
    starts = sorted(sent_at)
    for a, _, t in spans:
        for rule in cfg.notation:
            m = rule.forbid.search(t)
            if m:
                out.append(
                    _F(
                        "R4",
                        a + m.start(),
                        a + m.end(),
                        f"notation '{m.group()}': the project writes {rule.use}",
                        "warn",
                        suggest=f"write {rule.use} (math is never changed automatically)",
                    )
                )
        for res in cfg.reserved:
            sym = res.symbol
            srx = re.escape(sym) + r"(?![A-Za-z])"
            hit = re.search(srx, t)
            if not hit:
                continue
            clash = next((c for c in res.conflicts if c.search(t)), None)
            sentence = ""
            i = bisect.bisect_right(starts, a) - 1
            if i >= 0 and sent_at[starts[i]].end >= a:
                sentence = doc.text[sent_at[starts[i]].start : sent_at[starts[i]].end]
            if (
                clash
                or re.search(r"\bmodel\s+parameters?\b", sentence, re.I)
                and not re.search(r"\bweights?\b", sentence, re.I)
            ):
                what = "in a form the project reserves for something else" if clash else "for model parameters"
                out.append(
                    _F(
                        "R4",
                        a + hit.start(),
                        a + hit.end(),
                        f"'{sym}' is reserved for {res.means}, used here {what}",
                        "warn",
                        suggest=f"use another symbol, the project keeps {sym} for {res.means}",
                    )
                )
    return out


# ------------------------------------------------------------------ R5
def bold_leads(doc) -> list[tuple[int, int]]:
    return [(a, b) for a, b, _ in _bold_leads(doc)]


def _bold_leads(doc) -> list[tuple[int, int, str]]:
    out = []
    for b in doc.blocks:
        if b.kind not in ("para", "item"):
            continue
        t = _block_text(doc, b)
        m = _BOLD_LEAD.match(t)
        if m:
            out.append((b.start + m.start(), b.start + m.end(), b.kind))
    return out


R5_PARA = "open with the subject of the paragraph in plain text; use a heading if it is a section"
# a heading per item would turn a short list into sections
R5_ITEM = "drop the bold and start the item with its subject, or fold the label into the sentence"


def r5(doc) -> list[Finding]:
    return [
        _F(
            "R5",
            a,
            b,
            "bold lead-in at the start of a list item"
            if kind == "item"
            else "bold lead-in at the start of a paragraph",
            "warn",
            suggest=R5_ITEM if kind == "item" else R5_PARA,
        )
        for a, b, kind in _bold_leads(doc)
    ]


# ------------------------------------------------------------------ R6
def r6(doc, cfg, term_status) -> list[Finding]:
    out = []
    undefined = [t for t, pos in term_status.items() if pos is None]
    for m in _CAPTION.finditer(doc.text):
        g = next(k for k in ("a", "b", "c") if m.group(k))
        a, b = m.start(g), m.end(g)
        cap = m.group(g)
        n_math = len(_MATH.findall(cap))
        n_undef = sum(1 for t in undefined if re.search(_term_rx(t), cap, 0 if t.isupper() else re.I))
        if n_math + n_undef >= 4:
            out.append(
                _F(
                    "R6",
                    a,
                    b,
                    f"dense caption: {n_math} formulas and {n_undef} undefined terms",
                    "warn",
                    suggest="say what each box or mark is in plain words",
                )
            )
        elif _PROCESS.search(cap) and not _DIRECTION.search(cap):
            out.append(
                _F(
                    "R6",
                    a,
                    b,
                    "caption describes a process with no direction words",
                    "warn",
                    suggest="say what each box is and which way the arrows run",
                )
            )
    return out


# ------------------------------------------------------------------ R7
def r7(doc, leads) -> tuple[list[Finding], dict]:
    lead_starts = {a for a, _ in leads}
    sigs = []
    for p in doc.paragraphs():
        if not p or p[0].block.kind not in ("para", "item"):
            continue
        first = p[0]
        if first.block.start in lead_starts or any(a == first.block.start for a in lead_starts):
            opening = "bold"
        else:
            tok = next((t for t in first.span if not t.is_punct and not t.is_space), None)
            opening = tok.pos_ if tok is not None else ""
        n = len(p)
        size = "1" if n == 1 else "2-3" if n <= 3 else "4+"
        words = sum(1 for t in p[-1].span if not t.is_punct)
        closer = "short" if words <= 8 else "mid" if words <= 18 else "long"
        sigs.append(((opening, size, closer), first))
    if len(sigs) < 5:
        return [], {}
    ((sig, k),) = Counter(s for s, _ in sigs).most_common(1)
    share = k / len(sigs)
    metrics = {"para_shape_share": round(share, 2)}
    if share < 0.6:
        return [], metrics
    first = next(f for s, f in sigs if s == sig)
    return [
        _F(
            "R7",
            first.start,
            first.end,
            f"{k}/{len(sigs)} paragraphs share one shape (opening {sig[0]}, {sig[1]} sentences, {sig[2]} closer)",
            "info",
            suggest="let each paragraph take the shape its content needs",
        )
    ], metrics


# ------------------------------------------------------------------ entry point
def run(doc, cfg: Settings) -> tuple[list[Finding], dict]:
    """Reader findings and metrics. Genre severity raises are declared on the RuleSpecs (findings.py)."""
    leads = bold_leads(doc)
    r3_found, status = r3(doc, cfg)
    r3_spans = {(f.start, f.end) for f in r3_found}
    r2_found = [f for f in r2(doc, cfg) if (f.start, f.end) not in r3_spans]  # "p95": one finding, the R3 one
    out = r1(doc) + r2_found + r3_found + r4(doc, cfg) + r5(doc) + r6(doc, cfg, status)
    r7_found, metrics = r7(doc, leads)
    return out + r7_found, metrics
