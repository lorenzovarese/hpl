"""Document-level rules: densities, runs, budgets and section shape."""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import replace

from .findings import Finding

REALITY = {"real", "really", "actual", "actually", "genuine", "genuinely", "truly", "authentic", "authentically"}
KIND_ADJ = {"synthetic", "simulated", "sampled", "toy", "artificial", "fake", "generated", "hypothetical", "mock"}
REALITY_OK = re.compile(
    r"\breal[- ](?:time|estate|world|life|number|numbers|value|values|part|line|analysis|wage|wages|gdp)\b", re.I
)
CONTAINERS = {
    "framework",
    "methodology",
    "ecosystem",
    "landscape",
    "stakeholder",
    "paradigm",
    "synergy",
    "leverage",
    "solution",
    "journey",
    "space",
    "resource",
    "factor",
    "challenge",
    "dynamic",
}
# "outer space", "disk space", "the space between": the literal sense, not "the AI space"
SPACE_LITERAL = {
    "outer",
    "deep",
    "disk",
    "storage",
    "parking",
    "office",
    "living",
    "white",
    "open",
    "free",
    "empty",
    "physical",
    "latent",
    "vector",
    "feature",
    "search",
    "state",
    "parameter",
    "sample",
    "metric",
    "hilbert",
    "euclidean",
    "address",
    "memory",
    "swap",
    "blank",
    "negative",
    "green",
    "public",
    "crawl",
    "floor",
    "shelf",
}
# "a solution to the problem", "a salt solution": the concrete senses
SOLVED_THINGS = {"problem", "equation", "puzzle", "system", "riddle", "inequality", "question", "crossword", "case"}
SOLUTION_LITERAL = {"aqueous", "saline", "salt", "buffer", "sugar", "stock", "cleaning", "alkaline", "acidic", "dilute"}
_SOLVED_AFTER = re.compile(
    r"\s+(?:to|of|for)\s+(?:(?:a|an|the|this|that|these|those|any|each|every|its|their|our|your|such)\s+)?"
    r"(?:\w+\s+){0,2}?(?:" + "|".join(SOLVED_THINGS) + r")s?\b",
    re.I,
)
DOC_ELEMENTS = {"chart", "figure", "table", "slide", "plot", "graph", "image", "diagram", "example", "number", "map"}
HEDGES = re.compile(
    r"\b(?:generally speaking|typically|tends? to|broadly speaking|to some extent|arguably|"
    r"in many cases|more often than not|in general|for the most part|it could be argued)\b",
    re.I,
)
SYNONYM_SETS = [
    {"company", "firm", "organization", "organisation", "business", "enterprise"},
    {"tool", "platform", "solution", "system", "product"},
    {"user", "customer", "client", "consumer"},
    {"study", "paper", "research", "work", "analysis", "investigation"},
    {"issue", "problem", "challenge", "difficulty"},
    {"approach", "method", "strategy", "technique", "methodology"},
]
SAY_VERBS = {
    "note",
    "explain",
    "emphasize",
    "emphasise",
    "highlight",
    "stress",
    "observe",
    "point",
    "add",
    "remark",
    "argue",
    "contend",
    "assert",
    "underscore",
    "acknowledge",
    "state",
    "claim",
}
EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿⭐✅]")
TRANSITION_OPEN = re.compile(
    r"^(?:Furthermore|Moreover|Additionally|However|In addition|Importantly|Finally|First|Next|Then|Ultimately|Overall|Notably|Crucially|So|And|But)\b",
    re.I,
)


def _F(rule, s, e, msg, sev="warn", **data):
    return Finding(rule, s, e, msg, sev, None, 1.0, None, data)


def run(doc, findings: list[Finding]) -> tuple[list[Finding], dict]:
    """Return `findings` with the budgets applied, plus the document-level findings, and metrics.

    The input findings are not changed: budgeted ones are replaced by new Finding objects.
    """
    out: list[Finding] = []
    prose = doc.prose
    metrics: dict = {}
    if not prose:
        return list(findings), metrics

    # ---------------------------------------------------------------- B6 reality words
    # "real images" against "synthetic images" is a defined term: the adjective
    # names a kind, and the text uses it for the same noun again and again
    real_heads = Counter(
        t.head.lemma_.lower() for s in prose for t in s.span if t.lower_ in ("real", "actual") and t.dep_ == "amod"
    )
    contrasted = {t.head.lemma_.lower() for s in prose for t in s.span if t.lower_ in KIND_ADJ and t.dep_ == "amod"}
    hits = []
    for s in prose:
        for t in s.span:
            if t.lower_ in REALITY and t.pos_ in ("ADJ", "ADV"):
                a, b = s.abs(t)
                if REALITY_OK.match(doc.text, a):
                    continue
                head = t.head.lemma_.lower()
                if (
                    t.dep_ == "amod"
                    and t.lower_ in ("real", "actual")
                    and (real_heads[head] >= 2 or head in contrasted)
                ):
                    continue
                hits.append((a, b, t.text))
    if len(hits) >= 3:
        for a, b, w in hits:
            out.append(_F("B6", a, b, f"credibility word '{w}' ({len(hits)} in this text; keep at most one)", "error"))

    # ---------------------------------------------------------------- B8 container nouns
    cont = [
        (s, t)
        for s in prose
        for t in s.span
        if t.pos_ == "NOUN" and t.lemma_.lower() in CONTAINERS and not _literal_container(t)
    ]
    # a container noun the text keeps using is one of its defined terms ("the pricing engine")
    uses = Counter(t.lemma_.lower() for _, t in cont)
    cont = [(s, t) for s, t in cont if uses[t.lemma_.lower()] < 3]
    if len(cont) >= 3 and len(cont) * 1000 / max(doc.n_words, 1) >= 4:
        for s, t in cont:
            out.append(_F("B8", *s.abs(t), f"abstract container noun '{t.text}'", "info"))

    # ---------------------------------------------------------------- B10 uniform hedging
    paras = doc.paragraphs()
    hedged = [p for p in paras if any(HEDGES.search(s.text) for s in p)]
    if len(paras) >= 3 and len(hedged) / len(paras) >= 0.6:
        for p in hedged:
            for s in p:
                m = HEDGES.search(s.text)
                if m:
                    out.append(
                        _F(
                            "B10",
                            s.start + m.start(),
                            s.start + m.end(),
                            f"stock hedge in {len(hedged)}/{len(paras)} paragraphs",
                            "warn",
                        )
                    )
                    break

    # ---------------------------------------------------------------- B11 elegant variation
    lemmas = Counter(t.lemma_.lower() for s in prose for t in s.span if t.pos_ == "NOUN")
    for group in SYNONYM_SETS:
        # each synonym must recur: one-off mentions are ordinary usage (2x human rate
        # vs 1.5x for the looser "3 synonyms, 5 mentions" test on Graphite)
        used = [w for w in group if lemmas[w] >= 2]
        if len(used) >= 3:
            first = next(s for s in prose if any(t.lemma_.lower() in used for t in s.span))
            out.append(_F("B11", first.start, first.end, f"synonyms rotated: {', '.join(sorted(used))}", "info"))

    # ---------------------------------------------------------------- E7 copula run, E12 anaphora, E14 chained cohesion
    runs_e12 = []
    for p in paras:
        cop = 0
        for i, s in enumerate(p):
            cop = cop + 1 if s.span.root.lemma_ == "be" else 0
            if cop == 3:
                out.append(_F("E7", p[i - 2].start, s.end, "three copula sentences in a row", "info"))
    for i in range(len(prose) - 2):
        trio = prose[i : i + 3]
        keys = [_opener(x) for x in trio]
        if keys[0] and keys[0] == keys[1] == keys[2]:
            if runs_e12 and runs_e12[-1][1] >= i:
                runs_e12[-1][1] = i + 2
            else:
                runs_e12.append([i, i + 2])
        if all(
            re.match(
                r"^(?:This|That|These)\b(?: \w+)? (?:in turn )?(?:enables?|allows?|means?|ensures?|helps?|makes?|creates?|leads?|lets?|gives?)\b",
                x.text,
            )
            for x in trio
        ):
            out.append(
                _F("E14", trio[0].start, trio[2].end, "chained 'This enables... This means...' cohesion", "warn")
            )
    for a, b in runs_e12:
        # list items legitimately share openers
        if all(prose[k].block.kind == "item" for k in range(a, b + 1)):
            continue
        sev = "error" if len(runs_e12) > 1 else "warn"
        out.append(
            _F(
                "E12",
                prose[a].start,
                prose[b].end,
                f"{b - a + 1} sentences open with '{_opener(prose[a])}' ({len(runs_e12)} run(s); keep at most one, and only if it builds)",
                sev,
            )
        )

    # ---------------------------------------------------------------- E8 enumeration stacking
    trip = [i for i, s in enumerate(prose) if _has_triplet(s)]
    if len(trip) >= 3:
        for a, _, c in zip(trip, trip[1:], trip[2:], strict=False):
            if c - a <= 5:
                out.append(
                    _F("E8", prose[a].start, prose[c].end, "three three-item lists within a few sentences", "warn")
                )
                break

    # ---------------------------------------------------------------- F12 markdown habits
    # bold labels at the start of a paragraph or item are R5 (reader.py)
    for b in doc.blocks:
        if b.kind in ("heading", "item") and EMOJI.match(doc.text[b.start : b.end].lstrip()):
            out.append(_F("F12", b.start, b.end, "emoji at the start of a heading or list item", "warn"))

    # ---------------------------------------------------------------- F13 said-verb rotation
    said = Counter()
    first_said = None
    for s in prose:
        for t in s.span:
            if (
                t.lemma_ in SAY_VERBS
                and t.pos_ == "VERB"
                and any(
                    c.dep_ == "nsubj" and (c.ent_type_ in ("PERSON", "ORG") or c.pos_ == "PROPN") for c in t.children
                )
            ):
                said[t.lemma_] += 1
                first_said = first_said or s
    if len(said) >= 3:
        out.append(
            _F(
                "F13",
                first_said.start,
                first_said.end,
                f"reporting verbs rotated: {', '.join(said)}; use 'says'",
                "warn",
            )
        )

    # ---------------------------------------------------------------- D2 maxim closers, G1 closer shape, G2 openers
    sections = [sec for sec in doc.sections() if sec]
    closers = []
    for sec in sections:
        last = sec[-1]
        closers.append(last)
        if _maxim(last):
            out.append(_F("D2", last.start, last.end, "abstract maxim closing the section", "warn"))
    para_closers = [p[-1] for p in paras if len(p) >= 2]
    maxims = [c for c in para_closers if _maxim(c) and c not in closers]
    if len(maxims) >= 2:
        for c in maxims:
            out.append(
                _F("D2", c.start, c.end, f"abstract maxim closing a paragraph ({len(maxims)} in this text)", "warn")
            )
    out += _closing_couplet(doc, prose)
    if len(sections) >= 3:
        shapes = Counter(_shape(c) for c in closers)
        shape, n = shapes.most_common(1)[0]
        if n >= 3 and n / len(sections) >= 0.5:
            for c in closers:
                if _shape(c) == shape:
                    out.append(_F("G1", c.start, c.end, f"same closer shape in {n}/{len(sections)} sections", "warn"))
        opens = Counter()
        for sec in sections:
            m = TRANSITION_OPEN.match(sec[0].text)
            if m:
                opens[m.group(0).lower()] += 1
        for w, n in opens.items():
            if n >= 3:
                f = next(sec[0] for sec in sections if sec[0].text.lower().startswith(w))
                out.append(_F("G2", f.start, f.end, f"{n} sections open with '{w}'", "warn"))

    # ---------------------------------------------------------------- D19 one-line dramatic paragraph
    out += _lone_lines(doc)

    # ---------------------------------------------------------------- G3 sentence-length spread
    lens = [sum(1 for t in s.span if t.is_alpha or t.like_num) for s in prose if s.block.kind == "para"]
    lens = [x for x in lens if x > 0]
    if len(lens) >= 2:
        metrics["sent_len_mean"] = round(statistics.mean(lens), 1)
        metrics["sent_len_std"] = round(statistics.pstdev(lens), 1)
    if len(lens) >= 15 and metrics["sent_len_std"] < 7.5:
        out.append(
            _F(
                "G3",
                prose[0].start,
                prose[0].end,
                f"sentence-length SD {metrics['sent_len_std']} (Graphite: human 16.9, Opus 5.5 7.2). "
                "Informational: let length follow content",
                "info",
            )
        )

    # ---------------------------------------------------------------- budgets: one is fine, two is the reflex
    budgeted, metrics["contrast_family"] = _budgets(findings)
    metrics["words"] = doc.n_words
    metrics["sentences"] = len(prose)
    return budgeted + out, metrics


CONTRAST_FAMILY = ("C1", "C2", "C4", "C5", "C6", "C7", "C8", "C9", "C11")
BUDGETS = (
    ("C1", "copula flips"),
    ("C6", "inline contrast pairs"),
    ("C7", "graded contrasts"),
    ("C11", "more-than-a frames"),
    ("D1", "pronouncement frames"),
    ("C9", "not-just-X-but-Y constructions"),
    ("D10", "question-fragment beats"),
)
SINGLE_OK = ("C1", "C6", "C7", "C9")  # one of these alone may be a legitimate correction


def _budgets(findings: list[Finding]) -> tuple[list[Finding], int]:
    """Budget-based severities: one is fine, two is the reflex. Returns new findings."""
    family = sum(1 for f in findings if f.rule in CONTRAST_FAMILY)
    by_rule = Counter(f.rule for f in findings)
    labels = dict(BUDGETS)
    out = []
    for f in findings:
        n = by_rule[f.rule] if f.rule in labels else 0
        if n >= 2:
            f = replace(f, severity="error", message=f.message + f" ({n} {labels[f.rule]} in this text)")
        elif n == 1 and f.rule in SINGLE_OK:
            if family >= 3:
                f = replace(
                    f,
                    severity="warn",
                    message=f.message + f" ({family} contrast constructions of all kinds in this text)",
                )
            else:
                f = replace(
                    f, severity="info", message=f.message + " (only one in this text; may be a legitimate correction)"
                )
        out.append(f)
    return out, family


LONE_STAGE = re.compile(r"^(?:Enter|Meet|Cue)\b", re.I)


def _lone_lines(doc) -> list[Finding]:
    """A stage direction set alone as a paragraph after prose: "Enter quantum computing."

    Other short lone lines were measured too, on Graphite with every line break made a paragraph
    break: human articles have more of them ("Enjoy!", "Start with an agenda.") than model ones,
    so only the "Enter X." / "Meet X." form is reported.
    """
    out = []
    blocks = doc.blocks
    for i, b in enumerate(blocks):
        if b.kind != "para" or i == 0 or i == len(blocks) - 1 or b.doc is None:
            continue
        sents = [s for s in doc.prose if s.block is b]
        if len(sents) != 1:
            continue
        s = sents[0]
        text = s.text.rstrip()
        words = [t for t in s.span if t.is_alpha or t.like_num]
        if not (2 <= len(words) <= 4) or not text.endswith(".") or not LONE_STAGE.match(text):
            continue
        before = blocks[i - 1]
        if before.kind != "para" or len([x for x in doc.prose if x.block is before]) < 2:
            continue  # after a heading, a list or a one-line paragraph it is ordinary layout
        out.append(_F("D19", s.start, s.end, "one-line dramatic paragraph", "warn"))
    return out


def _closing_couplet(doc, prose) -> list[Finding]:
    """The last two sentences of the document, both short and with no fact in them.

    "The quantum leap is coming. We just have to keep the qubits cold." Pronouns are allowed here:
    the closer of a whole piece is a different habit from a maxim inside it.
    """
    if len(prose) < 6 or doc.n_words < 150:
        return []
    a, b = prose[-2], prose[-1]
    if a.block.kind != "para" or b.block.kind != "para" or a.block is not b.block:
        return []
    for s in (a, b):
        toks = [t for t in s.span if not t.is_punct and not t.is_space]
        if not (2 <= len(toks) <= 10) or s.text.rstrip().endswith("?"):
            return []
        if any(t.ent_type_ or t.like_num for t in toks):
            return []
    if len([s for s in prose if s.block is b.block]) > 3:
        return []  # the pair ends a long paragraph: the last lines of an argument, not a sign-off
    return [_F("D2", a.start, b.end, "short punchy pair closing the document", "warn")]


def _literal_container(t) -> bool:
    """True when a container noun is used in its concrete sense."""
    lemma = t.lemma_.lower()
    mods = {c.lower_ for c in t.children if c.dep_ in ("amod", "compound")}
    if lemma == "space":
        if mods & SPACE_LITERAL or t.dep_ == "compound":  # "space station", "space program"
            return True
        if t.head.lower_ in ("into", "in", "from", "through") and not any(
            c.dep_ == "det" or c.dep_ == "poss" for c in t.children
        ):
            return True  # "launched into space", but not "in this space"
        return any(c.lower_ == "between" for c in t.children)
    if lemma == "solution":
        if mods & SOLUTION_LITERAL:
            return True
        # read the words after the noun: the parser often hangs "to a problem" on the verb
        after = t.doc.text[t.idx + len(t.text) : t.idx + len(t.text) + 60]
        return bool(_SOLVED_AFTER.match(after))
    return False


def _opener(s) -> str:
    toks = [t for t in s.span if not t.is_punct and not t.is_space]
    if not toks:
        return ""
    w = toks[0].lower_
    if w in ("the", "a", "an") and len(toks) > 1:
        return w + " " + toks[1].lower_
    return w


def _has_triplet(s) -> bool:
    for t in s.span:
        if t.dep_ == "conj" and t.head.dep_ != "conj":
            chain, cur = 1, t
            while True:
                nxt = next((c for c in cur.children if c.dep_ == "conj"), None)
                if nxt is None:
                    break
                chain += 1
                cur = nxt
            sibs = [c for c in t.head.children if c.dep_ == "conj"]
            if chain >= 2 or len(sibs) >= 2:
                return True
    return False


def _maxim(s) -> bool:
    if s.text.rstrip().endswith("?"):
        return False  # an open question is not a pronouncement
    toks = [t for t in s.span if not t.is_punct]
    if not (3 <= len(toks) <= 10):
        return False
    if any(t.ent_type_ or t.like_num or t.pos_ == "PROPN" for t in toks):
        return False
    if any(t.lower_ in ("i", "we", "you", "my", "our", "your") for t in toks):
        return False
    root = s.span.root
    subj = next((c for c in root.children if c.dep_ in ("nsubj", "nsubjpass")), None)
    if subj is not None and subj.lemma_.lower() in DOC_ELEMENTS:
        return False  # "The chart is a toy simulation" describes, it does not pronounce
    nouns = [t for t in toks if t.pos_ == "NOUN"]
    abstract = sum(
        1 for t in nouns if re.search(r"(tion|ment|ness|ity|ance|ence|ship|ism|craft|work|restraint|judg)", t.lower_)
    )
    return root.lemma_ in ("be", "beat", "win", "matter", "outlast", "compound") and abstract >= 1


def _shape(s) -> str:
    toks = [t for t in s.span if not t.is_punct][:4]
    n = sum(1 for t in s.span if not t.is_punct)
    bucket = "short" if n <= 8 else "mid" if n <= 18 else "long"
    return " ".join(t.pos_ for t in toks) + "|" + bucket
