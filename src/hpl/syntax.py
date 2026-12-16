"""Rules that need POS tags, the dependency parse or named entities."""

from __future__ import annotations

import functools
import re
from importlib import resources

import yaml

from .document import _MATH
from .findings import Finding

ABSTRACT_SUFFIX = re.compile(r"(tion|sion|ment|ness|ity|ance|ence|ship|ism|hood|ure|acy|dom|ing)s?$")
CONCRETE_ENTS = {
    "PERSON",
    "ORG",
    "GPE",
    "LOC",
    "FAC",
    "PRODUCT",
    "DATE",
    "TIME",
    "MONEY",
    "PERCENT",
    "QUANTITY",
    "CARDINAL",
    "ORDINAL",
    "EVENT",
    "LAW",
}
PERSON_PRON = {"i", "we", "he", "she", "they", "you"}
OFFICES = {
    "chair",
    "chairman",
    "chairwoman",
    "chairperson",
    "president",
    "director",
    "ceo",
    "cfo",
    "cto",
    "secretary",
    "treasurer",
    "member",
    "head",
    "editor",
    "advisor",
    "adviser",
    "minister",
    "mayor",
    "governor",
    "judge",
    "dean",
    "provost",
    "rector",
    "trustee",
    "officer",
    "manager",
    "lead",
    "captain",
    "coach",
    "host",
    "ambassador",
    "liaison",
    "chancellor",
    "commissioner",
    "speaker",
    "representative",
    "delegate",
    "consultant",
}
QUIET_ABSTRACT = {
    "confidence",
    "rebellion",
    "truth",
    "revolution",
    "strength",
    "power",
    "determination",
    "dignity",
    "ambition",
    "resilience",
    "authority",
    "courage",
    "grace",
    "resolve",
    "defiance",
    "transformation",
    "shift",
    "force",
    "elegance",
    "luxury",
    "radicalism",
    "competence",
    "intensity",
    "pride",
    "revolt",
    "crisis",
    "war",
    "renaissance",
}
QUIET_VERBS = {
    "reshape",
    "transform",
    "revolutionize",
    "change",
    "redefine",
    "shape",
    "build",
    "become",
    "emerge",
    "rewrite",
    "power",
    "dominate",
    "disrupt",
    "reinvent",
    "lead",
    "influence",
    "underpin",
    "drive",
    "steal",
    "win",
    "overtake",
    "replace",
    "outperform",
}
CARRY_OK_OBJ = {
    "risk",
    "cost",
    "consequence",
    "penalty",
    "load",
    "passenger",
    "weight",
    "fine",
    "sentence",
    "charge",
    "interest",
    "premium",
    "warranty",
    "gene",
    "virus",
    "disease",
    "bag",
    "box",
    "child",
    "baby",
    "water",
    "cargo",
    "luggage",
    "gun",
    "weapon",
    "item",
    "product",
    "stock",
    "liability",
    "implication",
    "danger",
    "label",
    "name",
    "title",
    "message",
    "signal",
    "current",
    "data",
    "traffic",
    "vote",
    "motion",
    "day",
    "flag",
    "stigma",
    "tax",
    "fee",
    "mortgage",
    "debt",
    "insurance",
    "torch",
    "card",
    "phone",
}
CARRY_ABSTRACT_OBJ = {
    "weight",
    "burden",
    "argument",
    "meaning",
    "room",
    "story",
    "lesson",
    "tension",
    "emotion",
    "moment",
    "scene",
    "piece",
    "narrative",
    "mood",
    "energy",
    "momentum",
    "idea",
    "thesis",
    "point",
    "page",
    "design",
    "film",
}
TIME_NOUNS = {
    "season",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "weekend",
    "week",
    "month",
    "year",
    "schedule",
    "calendar",
    "semester",
    "term",
    "deadline",
    "quarter",
    "summer",
    "winter",
    "spring",
    "autumn",
    "fall",
    "evening",
    "morning",
    "night",
    "holiday",
}
TIME_VERBS = {"eat", "claim", "survive", "steal", "swallow", "devour", "rob", "consume", "demand", "die"}
# trailing participles that announce significance instead of adding a fact; broad verbs
# (make, provide, offer, set, leave, create) were dropped after labelling: they mostly add facts
EMPHATIC_PARTICIPLE = {
    "underscore",
    "highlight",
    "showcase",
    "reflect",
    "demonstrate",
    "contribute",
    "ensure",
    "emphasize",
    "emphasise",
    "illustrate",
    "reinforce",
    "solidify",
    "cement",
    "mark",
    "signal",
    "pave",
    "foster",
    "enhance",
    "allow",
    "enable",
    "position",
    "strengthen",
    "place",
    "deepen",
    "elevate",
    "affirm",
    "bolster",
    "empower",
    "unlock",
    "streamline",
    "transform",
    "redefine",
    "revolutionize",
    "shape",
}
# growth verbs whose trailing clause adds no fact when the object is vague:
# ", exponentially increasing the machine's processing power"
GROWTH_PARTICIPLE = {
    "increase",
    "improve",
    "boost",
    "amplify",
    "accelerate",
    "maximize",
    "maximise",
    "expand",
    "multiply",
    "broaden",
    "drive",
    "fuel",
    "power",
    "raise",
    "supercharge",
}
DEGREE_ADVERB = {
    "exponentially",
    "dramatically",
    "significantly",
    "greatly",
    "vastly",
    "massively",
    "substantially",
    "tremendously",
    "immensely",
    "radically",
}
VAGUE_GAIN = {
    "power",
    "efficiency",
    "performance",
    "productivity",
    "capability",
    "capacity",
    "potential",
    "experience",
    "value",
    "impact",
    "reach",
    "possibility",
    "innovation",
    "growth",
    "engagement",
    "outcome",
}
RANGE_OBJECT = {"everything", "anything"}
BE_FORMS = {
    ("VBZ", False): "is",
    ("VBP", False): "are",
    ("VBD", False): "was",
    ("VBD", True): "were",
    ("VB", False): "be",
    ("VBG", False): "being",
    ("VBN", False): "been",
    ("VBP", True): "are",
}


@functools.lru_cache(maxsize=1)
def lexicon():
    data = yaml.safe_load(resources.files("hpl").joinpath("data/lexicon.yaml").read_text())
    by_lemma: dict[str, list[dict]] = {}
    for e in data:
        e["_except"] = [re.compile(x, re.I) for x in e.get("except") or []]
        by_lemma.setdefault(e["lemma"].lower(), []).append(e)
    return by_lemma


# ------------------------------------------------------------------ helpers
def _concrete(tokens) -> bool:
    for t in tokens:
        if t.ent_type_ in CONCRETE_ENTS or t.pos_ in ("PROPN", "NUM") or t.like_num:
            return True
    return False


def _abstract(tokens) -> bool:
    nouns = [t for t in tokens if t.pos_ == "NOUN"]
    return bool(nouns) and any(ABSTRACT_SUFFIX.search(t.lemma_.lower()) for t in nouns)


def _neg(tok):
    return next((c for c in tok.children if c.dep_ == "neg"), None)


def _subj(tok):
    return next((c for c in tok.children if c.dep_ in ("nsubj", "nsubjpass", "expl")), None)


def _is_be_root(tok):
    """Root is 'be', or a verb carried by a 'be' auxiliary ("It's deciding...")."""
    if tok.dep_ != "ROOT":
        return False
    return tok.lemma_ == "be" or any(c.dep_ == "aux" and c.lemma_ == "be" for c in tok.children)


def _inflect(word: str, tag: str) -> str:
    from lemminflect import getInflection  # lemminflect imports spaCy; load it only when linting

    head, _, rest = word.partition(" ")
    if tag in ("VBD", "VBZ", "VBG", "VBN", "NNS", "VBP", "VB", "JJR", "JJS", "RBR"):
        inf = getInflection(head, tag=tag)
        if inf:
            head = inf[0]
    return head + (" " + rest if rest else "")


def _match_case(src: str, repl: str) -> str:
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


def _F(rule, s, e, msg, sev="warn", fix=None, conf=1.0, suggest=None, **data):
    return Finding(rule, s, e, msg, sev, fix, conf, suggest, data)


# ------------------------------------------------------------------ vocabulary
def vocabulary(doc, sent) -> list[Finding]:
    out = []
    lex = lexicon()
    low = sent.text.lower()
    toks = list(sent.span)
    for i, t in enumerate(toks):
        key = t.lemma_.lower()
        cands = lex.get(key) or lex.get(t.text.lower())
        if not cands:
            continue
        for e in cands:
            if t.pos_ not in e["pos"]:
                continue
            if any(rx.search(low) for rx in e["_except"]):
                continue
            s, en = sent.abs(t)
            repl = e.get("replace")
            fix = None
            if repl:
                new = _inflect(repl, t.tag_)
                # "delve into" -> "dig into", not "dig into into"
                tail = new.split(" ")[-1]
                if " " in new and i + 1 < len(toks) and toks[i + 1].text.lower() == tail:
                    new = new.rsplit(" ", 1)[0]
                new = _match_case(t.text, new)
                # fix a/an before the replacement
                if i > 0 and toks[i - 1].lower_ in ("a", "an"):
                    art = "an" if new[0].lower() in "aeiou" else "a"
                    if art != toks[i - 1].lower_:
                        s = sent.abs(toks[i - 1])[0]
                        new = (
                            _match_case(toks[i - 1].text, art)
                            + doc.text[sent.abs(toks[i - 1])[1] : sent.abs(t)[0]]
                            + new
                        )
                fix = new
            sug = e.get("suggest") or repl
            out.append(_F(e["rule"], s, en, f"'{t.text}'", "warn", fix, e.get("conf", 0.9), sug))
            break
    return out


# ------------------------------------------------------------------ contrast family
def contrast(doc, sents) -> list[Finding]:
    out = []
    for k, s in enumerate(sents):
        span = s.span
        root = span.root
        nxt = sents[k + 1] if k + 1 < len(sents) and sents[k + 1].block is s.block else None

        # C1 copula flip across two sentences: "It's not X. It's Y."
        neg = _neg(root)
        if _is_be_root(root) and neg is not None and nxt is not None:
            r2 = nxt.span.root
            sub1, sub2 = _subj(root), _subj(r2)
            if (
                _is_be_root(r2)
                and _neg(r2) is None
                and sub1 is not None
                and sub2 is not None
                and (sub1.lower_ == sub2.lower_ or (sub1.pos_ in ("NOUN", "PROPN") and sub2.lower_ in ("it", "they")))
            ):
                x = [t for t in span if t.i > neg.i and not t.is_punct]
                y = [t for t in nxt.span if t.i > r2.i and not t.is_punct]
                if not (_concrete(x) and _concrete(y)):
                    conf = 0.85 if _abstract(x + y) else 0.7
                    out.append(
                        _F(
                            "C1",
                            s.start,
                            nxt.start,
                            "copula flip: 'is not X. is Y.'",
                            "warn",
                            "",
                            conf,
                            "keep only the positive sentence",
                        )
                    )
                    continue

        # C2 hedged aphorism: "The hard part is rarely the code. It's deciding..."
        if _is_be_root(root) and nxt is not None:
            soft = next(
                (c for c in root.children if c.lower_ in ("rarely", "seldom", "never", "hardly", "not always")), None
            )
            r2 = nxt.span.root
            if (
                soft is not None
                and _is_be_root(r2)
                and (_subj(r2) is not None and _subj(r2).lower_ in ("it", "they", "that"))
            ):
                out.append(_F("C2", s.start, nxt.end, "hedged aphorism: 'is rarely X. It's Y.'", "error"))

        # C1 same-sentence flip: "It's not X, it's Y" / "It's not X; it's Y"
        m = re.search(
            r"\b(it|this|that|they)\s*(?:['’]s|\s+is|\s+was|['’]re|\s+are)\s*(?:n['’]t|\s+not)\b([^.;!?]{1,80}?)[,;:—–]\s*\1\s*(['’]s|\s+is|\s+was|['’]re|\s+are)\b(?!\s+not)",
            s.text,
            re.I,
        )
        if m:
            xs = s.span.char_span(m.start(2), m.end(2), alignment_mode="expand")
            if xs is None or not _concrete(list(xs)):
                a = s.start + m.start()
                b = s.start + m.end()
                fix = m.group(1) + m.group(3)
                out.append(
                    _F(
                        "C1",
                        a,
                        b,
                        "copula flip in one sentence",
                        "warn",
                        _match_case(m.group(0), fix),
                        0.8,
                        "keep only the positive clause",
                    )
                )

        # C4 verb mirror: "AI carries the busywork. It never carries the judgment."
        if nxt is not None and root.pos_ == "VERB" and root.lemma_ != "be" and _neg(root) is None:
            r2 = nxt.span.root
            o1 = next((c for c in root.children if c.dep_ == "dobj"), None)
            o2 = next((c for c in r2.children if c.dep_ == "dobj"), None)
            s2 = _subj(r2)
            if (
                r2.lemma_ == root.lemma_
                and (_neg(r2) is not None or any(c.lower_ == "never" for c in r2.children))
                and o1 is not None
                and o2 is not None
                and o1.lemma_ != o2.lemma_
                and s2 is not None
                and s2.lower_ in ("it", "they", "he", "she", "this", "that")
            ):
                out.append(_F("C4", s.start, nxt.end, f"verb mirror on '{root.lemma_}'", "error"))

        # C5 staccato: "Not a bug. Not a feature. A design flaw."
        if _staccato(s) and nxt is not None and _staccato(nxt):
            j = k
            while j < len(sents) and _staccato(sents[j]) and sents[j].block is s.block:
                j += 1
            if k == 0 or not _staccato(sents[k - 1]):
                end = sents[j].start if j < len(sents) and sents[j].block is s.block else sents[j - 1].end
                out.append(
                    _F("C5", s.start, end, "staccato negation run", "error", "", 0.8, "delete the 'Not a X.' fragments")
                )

        # C6 inline pair: "The work is judgement, not process."
        for m in re.finditer(
            r",\s+not\s+(?!just\b|only\b|merely\b|simply\b|even\b|necessarily\b|always\b|yet\b|all\b|least\b)((?:an?\s+|the\s+)?[^,.;:!?()]{1,40}?)(?=\s*[.;!?]|\s*$)",
            s.text,
        ):
            ys = s.span.char_span(m.start(1), m.end(1), alignment_mode="expand")
            pre = s.span.char_span(max(0, m.start() - 60), m.start(), alignment_mode="expand")
            if ys is None or pre is None:
                continue
            x = [t for t in pre if not t.is_punct][-6:]
            y = list(ys)
            if _concrete(x) or _concrete(y):
                continue  # factual correction: "406, not 421"
            if not any(t.lemma_ == "be" or t.pos_ in ("VERB", "AUX") for t in pre):
                continue
            conf = 0.85 if (_abstract(x) and _abstract(y)) else 0.6
            a, b = s.start + m.start(), s.start + m.end()
            out.append(
                _F(
                    "C6",
                    a,
                    b,
                    "inline contrast pair 'X, not Y'",
                    "warn",
                    "",
                    conf,
                    "drop the rejected twin unless it corrects a fact or fixes a scope",
                )
            )
    return out


def _staccato(s) -> bool:
    toks = [t for t in s.span if not t.is_punct]
    if not toks or toks[0].lower_ != "not" or len(toks) > 6:
        return False
    return any(t.pos_ in ("NOUN", "PROPN") for t in toks[1:]) and not any(t.pos_ in ("VERB", "AUX") for t in toks)


# what makes ", so ..." a cause-to-benefit tail: the reader, user or team gains something
_BENEFIT = re.compile(
    r"^\W*so\W+(?:that\W+)?(?:\w+\W+){0,2}?(?:you|your|users?|teams?|readers?|customers?|clients?|developers?|everyone|anyone)\b"
    r"|\byour\b|\b(?:easier|faster|simpler|cheaper|safer|smoother|quicker|effortless(?:ly)?|seamless(?:ly)?|instantly|"
    r"no longer|never (?:have|need) to|don['’]t (?:have|need) to|without (?:having|needing) to|peace of mind)\b",
    re.I,
)


_THAT_SUBJ = re.compile(
    r"That\s+(?:\S+\s+){0,12}?\S+(?:s|ed|n't)\b.*?,?\s(?:is|was|are|were|seems|remains|shows|suggests|"
    r"means|matters|proves|says|tells)\b(?:\s+(?:not|no|also|itself))?\s+(?:\w+ly\s+)?(?:a|an|the|noteworthy|"
    r"\w+(?:able|ible|ant|ent|ing|ive|ful|ic|al|ous))\b"
)


# ------------------------------------------------------------------ syntax rules
def syntax(doc, s) -> list[Finding]:
    out = []
    span = s.span
    toks = list(span)
    words = [t for t in toks if not t.is_punct and not t.is_space]

    # E1 that-clause subject
    # only when "That" opens a clause that is the subject of the main verb, not a
    # demonstrative ("That mindset cost me") or a fragment ("That you matter.")
    # en_core_web_sm rarely labels csubj, so: a finite verb inside the clause, then
    # a copula or verdict verb for the clause, and no noun right after "That"
    if (
        len(toks) > 3
        and toks[0].lower_ == "that"
        and toks[0].pos_ == "SCONJ"
        and toks[1].pos_ not in ("NOUN", "ADJ", "PUNCT", "ADV")
        and _THAT_SUBJ.match(s.text)
    ):
        out.append(_F("E1", s.start, s.end, "that-clause subject", "warn"))

    # E2 trailing participial clause
    for t in toks:
        if t.tag_ == "VBG" and t.dep_ in ("advcl", "acl", "xcomp", "conj", "dep") and t.i > span.start + 3:
            # the comma may sit before an adverb of the participle: ", exponentially increasing ..."
            lead = t.i
            while lead - 1 > span.start and t.doc[lead - 1].dep_ == "advmod" and t.doc[lead - 1].head.i == t.i:
                lead -= 1
            prev = t.doc[lead - 1]
            sub_end = max(x.i for x in t.subtree)
            in_series = t.dep_ == "conj" and t.head.tag_ == "VBG"  # "expanding a thesis, adding evidence"
            if prev.text == "," and sub_end >= span.end - 2 and sub_end - t.i >= 3 and not in_series:
                if t.lemma_ in EMPHATIC_PARTICIPLE:
                    sev, what = "warn", f"trailing participial clause ', {t.text} ...'"
                elif _vague_trailing(t):
                    sev, what = "info", f"trailing participial clause with a vague object ', {t.text} ...'"
                else:
                    break  # "..., using the one-factor driver" adds a fact
                a = s.block.start + prev.idx
                out.append(
                    _F(
                        "E2",
                        a,
                        s.block.start + t.doc[sub_end].idx + len(t.doc[sub_end].text),
                        what,
                        sev,
                        suggest="delete it if it adds no fact",
                    )
                )
                break

    # E3 noun-participle fragment: "The homepage, reimagined."
    # not ingredient or parts lines: "1/3 cup walnuts, chopped"
    if (
        2 <= len(words) <= 7
        and not any(t.tag_ in ("VBZ", "VBP", "VBD", "MD") for t in toks)
        and not words[0].like_num
        and not any(ch.isdigit() for ch in words[0].text)
        and not _MATH.search(doc.text[s.start : s.end])
    ):  # "Here $\theta=(1, 1.5)$, fixed."
        last = words[-1]
        if last.tag_ == "VBN" and last.i > 0 and last.doc[last.i - 1].text == ",":
            out.append(_F("E3", s.start, s.end, "noun-participle fragment", "error"))

    # E4 cause-to-benefit ", so" tail
    for t in toks:
        if (
            t.lower_ == "so"
            and t.i > span.start + 4
            and t.doc[t.i - 1].text == ","
            and t.dep_ in ("cc", "advmod", "mark")
        ):
            nxt = [x for x in t.doc[t.i + 1 : span.end] if not x.is_punct]
            if not nxt or nxt[0].lower_ in ("that", "far", "much", "many", "long", "too"):
                continue  # purpose clause or degree "so"
            if not _BENEFIT.search(doc.text[s.block.start + t.idx - 1 : s.end]):
                continue  # a derivation step: ", so $m=1.2$"
            verb = next((x for x in nxt if x.pos_ in ("VERB", "AUX")), None)
            if (
                verb is not None
                and verb.tag_ in ("VB", "VBP")
                and not any(c.dep_.startswith("nsubj") for c in verb.children)
                and not any(x.dep_.startswith("nsubj") for x in nxt[: nxt.index(verb)])
            ):
                continue  # imperative advice: ", so check it early"
            out.append(
                _F(
                    "E4",
                    s.block.start + t.idx - 1,
                    s.end,
                    "', so <benefit>' tail",
                    "info",
                    suggest="keep it only if the reader needs the causal link",
                )
            )
            break

    # E5 "is able to V" -> "Vs"
    for t in toks:
        if t.lower_ == "able" and t.head.lemma_ == "be" and t.head.tag_ in ("VBZ", "VBP") and _neg(t.head) is None:
            to = next((c for c in t.children if c.dep_ == "xcomp"), None)
            if to is not None and to.tag_ == "VB" and t.doc[t.i + 1].lower_ == "to" and t.doc[t.i + 2].i == to.i:
                a = s.block.start + t.head.idx
                b = s.block.start + to.idx + len(to.text)
                new = _inflect(to.lemma_, t.head.tag_)
                out.append(_F("E5", a, b, f"'{doc.text[a:b]}'", "warn", _match_case(t.head.text, new), 0.85))

    # E6 serves as / stands as -> is
    for t in toks:
        if t.lemma_ in ("serve", "stand", "act", "function") and t.pos_ == "VERB":
            prep = next((c for c in t.children if c.dep_ == "prep" and c.lower_ == "as"), None)
            if prep is None or t.doc[t.i + 1].i != prep.i:
                continue
            pobj = next((c for c in prep.children if c.dep_ == "pobj"), None)
            subj = _subj(t)
            if pobj is not None and pobj.lemma_.lower() in OFFICES:
                continue
            if subj is not None and (subj.ent_type_ == "PERSON" or subj.lower_ in PERSON_PRON):
                continue
            if t.lemma_ in ("act", "function"):
                continue  # "functions as a filter" carries meaning
            plural = (
                subj is not None
                and subj.tag_ in ("NNS", "NNPS")
                or (subj is not None and subj.lower_ in ("they", "we", "you"))
            )
            be = BE_FORMS.get((t.tag_, plural and t.tag_ == "VBD")) or BE_FORMS.get((t.tag_, False))
            if be is None:
                continue
            a = s.block.start + t.idx
            b = s.block.start + prep.idx + len(prep.text)
            out.append(_F("E6", a, b, f"copula dodge '{doc.text[a:b]}'", "error", _match_case(t.text, be), 0.85))

    # B5 quiet collocation
    for t in toks:
        if t.lower_ == "quiet" and t.dep_ == "amod" and t.head.lemma_.lower() in QUIET_ABSTRACT:
            out.append(_F("B5", *s.abs(t), f"'quiet {t.head.text}'", "error", suggest="say what happened"))
        elif t.lower_ == "quietly" and t.head.lemma_.lower() in QUIET_VERBS:
            out.append(_F("B5", *s.abs(t), f"'quietly {t.head.text}'", "error", suggest="say what happened"))
        elif t.lower_ in ("quiet", "quietly") and t.head.lemma_.lower() in ("truth", "revolution", "power"):
            out.append(_F("B5", *s.abs(t), "'quiet' collocation", "error"))

    # F6 metaphorical carry
    for t in toks:
        if t.lemma_ != "carry" or t.pos_ != "VERB":
            continue
        obj = next((c for c in t.children if c.dep_ in ("dobj", "obj")), None)
        subj = _subj(t)
        if obj is None:
            continue
        ol = obj.lemma_.lower()
        if ol == "weight" and any(c.lower_ == "with" for c in (*obj.children, *t.children)):
            continue  # "carries weight with the board"
        if subj is not None and (subj.ent_type_ == "PERSON" or subj.lower_ in PERSON_PRON):
            continue
        if (ol in CARRY_ABSTRACT_OBJ) or (_is_abs_subj(subj) and ol not in CARRY_OK_OBJ):
            out.append(
                _F(
                    "F6",
                    *s.abs(t),
                    f"metaphorical 'carry' ({subj.text if subj is not None else '?'} carries {obj.text})",
                    "error",
                    suggest="name the actor and the effect",
                )
            )

    # F7 time noun as agent
    for t in toks:
        # the time noun must be the verb's only subject and the verb must act on an object:
        # "Busy season eats the Fridays", not "The associate years are demanding"
        if (
            t.dep_ == "nsubj"
            and (t.lemma_.lower() in TIME_NOUNS or t.ent_type_ == "DATE")
            and t.head.lemma_ in TIME_VERBS
            and t.head.pos_ == "VERB"
            and any(c.dep_ in ("dobj", "obj") for c in t.head.children)
            and [c for c in t.head.children if c.dep_ in ("nsubj", "nsubjpass")] == [t]
        ):
            out.append(_F("F7", s.start, s.end, f"time noun as agent ('{t.text} {t.head.text}')", "error"))
            break

    # B7 nominalization chains: "the X-tion of Y" twice in a sentence
    noms = [
        t
        for t in toks
        if t.pos_ == "NOUN"
        and ABSTRACT_SUFFIX.search(t.lower_)
        and any(c.dep_ == "det" and c.lower_ == "the" for c in t.children)
        and any(c.dep_ == "prep" and c.lower_ == "of" for c in t.children)
    ]
    # one of them must be the subject: "The evolution of X allows the creation of Y";
    # "Buttermilk balances the richness of the butter" is ordinary English
    if len(noms) >= 2 and any(t.dep_ in ("nsubj", "nsubjpass") for t in noms):
        out.append(
            _F(
                "B7",
                s.start,
                s.end,
                f"{len(noms)} 'the N of' nominalizations in one sentence",
                "warn",
                suggest="turn the nouns back into verbs",
            )
        )

    # E9 distant subject and verb
    for t in toks:
        if t.dep_ in ("nsubj", "nsubjpass") and t.head.i > t.i:
            between = t.doc[t.i + 1 : t.head.i]
            opened = sum(1 for x in between if x.text == "(") - sum(1 for x in between if x.text == ")")
            if (
                opened > 0  # the "verb" sits inside brackets: "Items 1 to 7 fire ... (or a severity agreed"
                or any(x.text in (":", ";") for x in between)
                or "**" in doc.text[s.block.start + t.idx : s.block.start + t.head.idx]
            ):
                continue  # "**Label:** a; b": a misparse across clauses
            # coordinated subjects ("Bandwidth, step size and sample size require") are not modifiers
            conj = {x.i for c in t.children if c.dep_ in ("conj", "cc") for x in c.subtree}
            gap = [
                x
                for x in between
                if not x.is_punct and x.i not in conj and x.dep_ not in ("aux", "auxpass", "neg", "advmod")
            ]
            if len(gap) >= 9:
                out.append(
                    _F(
                        "E9",
                        s.block.start + t.idx,
                        s.block.start + t.head.idx + len(t.head.text),
                        f"subject '{t.text}' and verb '{t.head.text}' are {len(gap)} words apart",
                        "info",
                    )
                )
                break

    # D17 clipped verdict "Tutoring stays." / numeric caption "One app, every chat."
    if 1 <= len(words) <= 6:
        root = span.root
        if root.lemma_ in ("stay", "remain") and not any(
            c.dep_ in ("dobj", "acomp", "attr", "prep", "advmod", "oprd", "xcomp") for c in root.children
        ):
            out.append(_F("D17", s.start, s.end, "clipped verdict", "error", suggest="say who decided"))
        elif re.match(
            r"^(one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b[^,]{1,30},\s*(every|all|one|two|three|four|five|\d+|zero|no|each)\b",
            s.text,
            re.I,
        ) and not any(t.pos_ in ("VERB", "AUX") for t in toks):
            out.append(_F("D17", s.start, s.end, "numeric caption", "warn", suggest="say what the thing shows"))

    # D10 question-fragment beat (short NP + '?')
    if (
        s.text.rstrip().endswith("?")
        and 1 <= len(words) <= 4
        and not any(t.pos_ in ("VERB", "AUX") for t in toks)
        and words[0].pos_ in ("DET", "PRON")
        and words[-1].pos_ == "NOUN"
    ):
        out.append(_F("D10", s.start, s.end, "question-fragment beat", "warn", suggest="state it as a declarative"))
    return out


def _vague_trailing(t) -> bool:
    """A trailing participle whose object says nothing checkable.

    ", powering everything from spreadsheets to streaming video" (a range that stands for "a lot")
    and ", exponentially increasing the machine's processing power" (growth of an abstract quality).
    A name or a number in the clause is a fact, so the clause stays.
    """
    sub = list(t.subtree)
    if any(x.ent_type_ or x.like_num or x.pos_ == "PROPN" for x in sub):
        return False
    obj = next((c for c in t.children if c.dep_ in ("dobj", "attr")), None)
    if obj is not None and obj.lower_ in RANGE_OBJECT:
        return True
    if t.lemma_ not in GROWTH_PARTICIPLE:
        return False
    degree = any(c.dep_ == "advmod" and c.lower_ in DEGREE_ADVERB for c in t.children)
    return degree or (obj is not None and obj.lemma_.lower() in VAGUE_GAIN)


def _is_abs_subj(subj) -> bool:
    if subj is None:
        return False
    if subj.ent_type_ == "PERSON" or subj.lower_ in PERSON_PRON:
        return False
    return subj.pos_ == "NOUN" and (
        bool(ABSTRACT_SUFFIX.search(subj.lower_))
        or subj.lemma_.lower()
        in {
            "layout",
            "silence",
            "design",
            "rebuild",
            "rollout",
            "migration",
            "word",
            "page",
            "headline",
            "project",
            "process",
            "piece",
            "argument",
            "image",
            "photo",
            "scene",
        }
    )


# ------------------------------------------------------------------ em-dash
DASH = re.compile(r"\s*—\s*|\s+–\s+|\s+--\s+")


def emdash(doc, s) -> list[Finding]:
    out = []
    text = s.text
    ms = list(DASH.finditer(text))
    if not ms:
        return out
    used = set()
    # paired dashes: "A — B — C" -> "A, B, C" (or parentheses if B has commas)
    for i in range(len(ms) - 1):
        m1, m2 = ms[i], ms[i + 1]
        inner = text[m1.end() : m2.start()]
        if 0 < len(inner) <= 120 and "." not in inner:
            if "," in inner:
                f1, f2 = " (", ") "
            else:
                f1, f2 = ", ", ", "
            a1, b1 = s.start + m1.start(), s.start + m1.end()
            a2, b2 = s.start + m2.start(), s.start + m2.end()
            out.append(_F("E10", a1, b1, "em-dash (paired)", "error", f1, 0.85))
            out.append(_F("E10", a2, b2, "em-dash (paired)", "error", f2, 0.85))
            used |= {i, i + 1}
    for i, m in enumerate(ms):
        if i in used:
            continue
        after = text[m.end() :]
        a, b = s.start + m.start(), s.start + m.end()
        tail = s.span.char_span(m.end(), len(text), alignment_mode="expand")
        clause = (
            tail is not None
            and any(t.dep_ in ("nsubj", "nsubjpass", "expl") for t in tail)
            and any(t.tag_ in ("VBZ", "VBP", "VBD", "MD") for t in tail)
        )
        if clause and after[:1].isalpha():
            # "— iPhone users" starts the new sentence as "iPhone", not "IPhone"
            first = after[0].upper() if doc.capitalisable(s.start + m.end()) else after[0]
            fix = ". " + first
            out.append(_F("E10", a, b + 1, "em-dash joining two clauses", "error", fix, 0.85))
        elif m.end() >= len(text.rstrip()):
            out.append(_F("E10", a, b, "dangling em-dash", "error"))
        else:
            out.append(
                _F(
                    "E10",
                    a,
                    b,
                    "em-dash",
                    "error",
                    ", ",
                    0.8,
                    suggest="comma, or put the point first if the dash staged a reveal",
                )
            )
    return out


def run(doc) -> list[Finding]:
    out = []
    prose = doc.prose
    for s in doc.sentences:
        if s.block.kind == "heading":
            out.extend(emdash(doc, s))
            continue
        out.extend(vocabulary(doc, s))
        out.extend(syntax(doc, s))
        out.extend(emdash(doc, s))
    out.extend(contrast(doc, prose))
    return out
