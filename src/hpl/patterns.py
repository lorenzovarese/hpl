"""Regex rules.

Patterns are written with a plain apostrophe; it is widened to match ' and ’.
Matching is case-insensitive and runs on one sentence at a time.

scope
  sentence        anywhere in a prose sentence
  start           anchored at the start of a prose sentence
  heading         heading text
  heading_like    heading text, and one-line paragraphs that read as headings (plain-text input)
  first           first prose sentence of the document
  last_para       sentences of the last paragraph
action
  flag            report only
  delete          delete the match; capitalise what follows if it was at the start
  delete_sentence delete the whole sentence
  <str>           replace the match (backrefs allowed)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .findings import Finding

AP = "['’]"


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
            src = self.rx.replace("'", AP)
            if self.scope in ("start", "first"):
                src = r"^\s*(?:" + src + ")"
            self._c = re.compile(src, re.I)
            self._u = re.compile(self.unless.replace("'", AP), re.I) if self.unless else None
        return self._c


P = Pattern
TRANSITIONS = r"(?:Furthermore|Moreover|Additionally|Notably|Importantly|Consequently|Crucially|In addition|What's more|On top of that|Ultimately|Indeed)"

PATTERNS: list[Pattern] = [
    # ------------------------------------------------------------ B4 phrases
    P("B4", r"That (?:being|said)(?: said)?,\s*", "stock phrase", "start", "However, ", conf=0.9),
    P("B4", r"At (?:its|their) (?:core|heart),\s*", "stock phrase", "start", "delete"),
    P(
        "B4",
        r"To put it (?:simply|another way|bluntly),\s*",
        "say it simply instead of announcing it",
        "start",
        "delete",
    ),
    P("B4", r"Without further ado,?\s*", "stock phrase", "start", "delete"),
    P("B4", r"In the realm of\b", "stock phrase", "sentence", "In", conf=0.9),
    P(
        "B4",
        r"\bin today's (?:rapidly |ever-|fast-|increasingly )?\w*[- ]?(?:\w+ )?(?:world|landscape|age|era|environment|market|economy)\b",
        "empty opener; be specific",
        severity="error",
    ),
    P("B4", r"\b(?:this|which) underscores the (?:importance|need|value)\b", "stock phrase", suggest="this shows why"),
    P("B4", r"\bfrom a broader perspective\b", "stock phrase", suggest="when you zoom out"),
    P("B4", r"\bdiverse array\b", "stock phrase", suggest="range / mix"),
    P("B4", r"\btreasure trove\b", "stock phrase", suggest="wealth / goldmine"),
    P("B4", r"\bnatural beauty\b", "stock phrase", suggest="name what is actually there"),
    P("B4", r"\bnorth star\b", "strategy jargon", suggest="goal / priority"),
    P("B4", r"\brich (?:tapestry|history|heritage|culture)\b", "stock phrase"),
    P("B4", r"\bboasts? (?:a|an|over|more than|some)\b", "feature brag", suggest="has / offers"),
    P("B4", r"\belevate (?:your|the|their|our)\b", "marketing verb", suggest="improve / raise"),
    # ---------------------------------------------------------- F11 didactic
    P(
        "F11",
        r"(?:It's|It is) (?:important|crucial|essential|vital|worth) (?:to (?:note|remember|recognize|mention|understand|keep in mind)|noting|remembering|mentioning) (?:that )?",
        "didactic disclaimer",
        "start",
        "delete",
        severity="error",
    ),
    P(
        "F11",
        r",? (?:it's|it is) (?:important|crucial|worth) (?:to note|noting|to remember)(?: that)?,?",
        "didactic disclaimer",
        "sentence",
        "flag",
        severity="error",
    ),
    P(
        "F11",
        r"\b(?:is|are|was|were) not widely documented\b|\bbased on (?:the )?available information\b|\bshould be (?:treated|understood|seen) as [^.]{1,60} rather than\b",
        "corrective disclaimer or source-gap hedge",
    ),
    # ---------------------------------------------------------- C family (regex part)
    P(
        "C7",
        r"\bless (about|like|a matter of)\b([^.;!?]{1,60}?)(?:,\s*|\s+and\s+|;\s*)(?:much\s+)?more (?:about|like|a matter of)\b",
        "graded contrast",
        action="graded",
    ),
    P(
        "C8",
        r"(?:^|(?<=[.!?]\s))Not (because|to|for|that|so|when|in|as)\b[^.!?]{1,140}?,?\s+but \1\b",
        "antithesis fragment",
        severity="error",
    ),
    P(
        "C9",
        r"\b(is|are|was|were)(?:n't| not) (?:just|only|merely|simply) ([^.;!?]{1,80}?),? but(?: also)? ",
        "not just X but Y",
        action=r"\1 \2 and ",
        conf=0.85,
    ),
    P(
        "C9",
        r"\bnot (?:just|only|merely|simply) ([^.;!?,]{1,60}?),? but also ",
        "not just X but also Y",
        action=r"\1 and ",
        conf=0.8,
    ),
    P("C9", r"\bnot (?:just|only|merely) [^.;!?]{1,80}?,? but\b", "not just X but Y"),
    P(
        "C9",
        r"\b(?:is|are|was|were)(?:n't| not) (?:just|only|merely|simply) [^.;!?]{1,80}?[;,.]\s*(?:it|they|this|these|that)(?:'s| is| are|'re| was| were)\b",
        "not just X; it is Y",
    ),
    P(
        "C11",
        r"\b(?:is|are|was|were) (?:much |far )?more than (?:just )?an? [^.;!?]{1,50}?[;,.]\s*(?:it|they|this)(?:'s| is| are|'re| was)\b",
        "'more than a X; it's Y' frame (Opus 5.5: 98x human)",
    ),
    P(
        "C3",
        r"(?:I|We) (?:won't|will not|can't|cannot|am not going to|'m not going to|are not going to|'re not going to) (?:pretend|lie|sugarcoat|sugar-coat)\b",
        "disclaimer reversal / candour performance",
        "start",
    ),
    P("C10", r"\brather than\b", "rather-than contrast", action="count"),
    # ---------------------------------------------------------- D frames
    P(
        "D1",
        r"What (?:really |truly |actually )?(?:matters|counts|stands out|makes (?:\w+ ){0,3}(?:work|different|special)|I (?:learned|noticed|realized)|we (?:learned|found|noticed)|is (?:interesting|striking|clear))(?: [^.!?]{0,40})? (?:is|was)\b",
        "cleft pronouncement",
        "start",
    ),
    P(
        "D1",
        r"The (?:point|goal|aim|purpose|idea|key|trick|secret|lesson|real question|whole point|takeaway) (?:of|behind|here|with)\b[^.!?]{0,60}\b(?:is|was)\b",
        "thesis opener",
        "start",
        severity="info",
    ),
    P("D1", r"\bis as much about\b[^.!?]{1,60}\bas\b", "balanced maxim"),
    P(
        "D1",
        r"\bthe (?:result|outcome) is an? [^.!?]{1,40}\bthat\b",
        "'the result is a X that' frame (Opus 5.5: 130x human)",
        "sentence",
    ),
    P(
        "D3",
        r"\b(?:this|(?<!\w )that|which|these|the (?:distinction|difference|choice|order|detail|context)) (?:really |also |still |especially )?matters\b(?! less)|\bit (?:really )?matters (?:because|for|here|so much|more)\b",
        "importance flag (Opus 5.5: 'this matters' 116x human)",
        severity="error",
    ),
    P("D3", r"\bwhy (?:this|it|that|the \w+|\w+) matters\b", "importance flag", severity="error"),
    P(
        "D3",
        r"\bmatters (?:more|most) than (?:most|many|you)\b|\bthis is (?:important|crucial|critical|key) because\b",
        "importance flag",
        severity="error",
    ),
    P(
        "D3",
        r"\b(?:is|are) especially valuable\b|\bjust as importantly\b|\bsimple but powerful\b|\bone of the most (?:effective|powerful|important) (?:\w+ )?(?:tools|ways)\b",
        "importance puffery (Opus 5.5 tell)",
    ),
    P("D4", r"When it comes to\b", "frame opener", "start"),
    P(
        "D4",
        r"In (?:a world|an era|an age|a time) (?:where|of|when)\b|Imagine a world\b",
        "frame opener",
        "start",
        severity="error",
    ),
    P("D4", r"\bthat's where [^.!?]{1,40} comes? in\b", "staged reveal", severity="error"),
    P(
        "D5",
        r"Let's (?:break (?:this|it|that) down|unpack (?:this|that|it|what)|dive (?:in|into|deeper)|delve|take a (?:closer|deeper) look|walk through|get started)\b[^.!?]{0,60}[.:!]\s*$",
        "announced procedure",
        "start",
        "delete_sentence",
        severity="error",
    ),
    P("D6", r"Think of (?:it|this|that|them|\w+) (?:as|like)\b", "instructed analogy", "start", severity="error"),
    P(
        "D7",
        r"\bhere's the (?:kicker|catch|twist|thing (?:most|nobody|no one))\b|\bhere's (?:the part|what) (?:most people|nobody|no one)\b|\bwhat (?:nobody|no one|most people don't) (?:tells?|realizes?|knows?)\b|\bthe part (?:most people|everyone) (?:miss|misses|gets? wrong)\b",
        "withheld insight",
        severity="error",
    ),
    P(
        "D8",
        r"\bthis (?:guide|article|post|piece|section|tutorial|overview|report) (?:walks (?:you )?through|explains|looks at|covers|will (?:show|explain|walk|cover|look|help)|breaks down|explores|aims to|helps)\b",
        "self-describing meta frame (Opus 5.5: 'this guide walks' / 'this article explains' 100x+)",
    ),
    P(
        "D8",
        r"\bin plain (?:terms|language|english)\b|\btaken together,?\b|\bbringing it all together\b|\b(?:the|a|one) (?:key )?takeaways? (?:is|here)\b",
        "meta signpost (Opus 5.5 tell)",
    ),
    P(
        "D8",
        r"^(?:In \d+ words|In brief|In short|The short version|The long version|At a high level|Quick summary|The bottom line|Summary)\s*[.:]?\s*$",
        "meta label",
        "heading",
        severity="error",
    ),
    P(
        "D9",
        r",\s*and (?:why|how|what|the \w+ (?:that|who|which)?\s*[^,]{0,40}(?:turns on|hinges on|depends on|rests on|matters))\b",
        "appended significance label",
        "heading",
        action="count",
    ),
    P("D9", r"^why (?:this|it|that|\w+) matters\b", "importance heading", "heading", severity="error"),
    P(
        "D10",
        r"(?:The|Your|My|Our|His|Her|Their) (?:\w+ ){0,2}(?:part|result|catch|answer|kicker|twist|problem|upside|downside|bottom line|secret|difference|reason|verdict|cost|payoff)\?\s",
        "question-fragment beat",
        "start",
    ),
    P(
        "D11",
        r"\bplays? (?:a|an) (?:pivotal|key|central|crucial|vital|critical|significant|major|important|instrumental) role in\b",
        "pivotal-role padding",
        severity="error",
    ),
    P(
        "D12",
        r"(?:Honestly|Frankly|Truthfully|Candidly|Real talk|Truth be told)\?\s*",
        "false-candour opener",
        "start",
        "delete",
        severity="error",
    ),
    P(
        "D12",
        r"(?:,|;)? and I(?:'m| am) not going to pretend\b[^.!?]*|,? and I won't pretend (?:otherwise|it was|that)\b[^.!?]*|,? I won't lie\b",
        "appended candour disclaimer",
        severity="error",
    ),
    P(
        "D13",
        r"As (?:the \w+|\w+|AI|technology|the field|the industry|the landscape) continues? to (?:evolve|grow|develop|advance|change)\b|Looking ahead,|One thing is (?:clear|certain)\b|The future (?:of [^.]{1,40} )?(?:looks|is) (?:bright|promising|exciting)\b|\bthe possibilities are endless\b",
        "upbeat forecast ending",
        "last_para",
        unless_ents=("DATE", "TIME"),
    ),
    P(
        "D14",
        r"(?:In conclusion|In summary|To sum (?:it )?up|To summarize|All in all|In closing|To conclude|Overall),\s*",
        "signposted conclusion",
        "start",
        "delete",
        severity="error",
        skip_genres=("academic",),
    ),
    P(
        "D15",
        r"As (?:mentioned|noted|discussed|stated|shown|described|explained|outlined|we (?:discussed|saw|have seen|noted|mentioned|established))(?: (?:above|earlier|previously|before))?,\s*",
        "backward self-reference",
        "start",
        "delete",
        severity="error",
    ),
    P(
        "D16",
        r"\byou(?:'re| are) not (?:alone|imagining (?:it|things)|broken|crazy|the only one)\b|\bit's not just you\b|\bif this sounds familiar, (?:take heart|you're not alone|don't worry)\b",
        "unsolicited reassurance",
        severity="error",
    ),
    P(
        "D16",
        r"If you've ever (?:struggled|wondered|felt|found yourself|been frustrated)\b",
        "manufactured empathy hook",
        "start",
        severity="error",
    ),
    P(
        "D16",
        r"\blet that sink in\b|\bread that again\b|\bsit with that\b|\bare you ready to go deeper\b",
        "instruction to feel",
        severity="error",
    ),
    P("D17", r",? and I want to keep it (?:there|that way)\b", "stance closer"),
    P(
        "D18",
        r"^(?:(?:Closing|Final|Concluding|Parting) (?:Thoughts|Words|Remarks)|The Road Ahead|The Secret Sauce|"
        r"Why (?:Does|Should) (?:This|It|That|Any of This) Matter|Key Takeaways?|Wrapping (?:It )?Up|"
        r"The Big Picture|Looking Ahead|What's Next|The Takeaway)(?=\s*[:?.!]|\s*$)",
        "stock heading",
        "heading_like",
    ),
    P(
        "D20",
        r"You (?:might|may|could|probably) (?:be )?(?:wonder(?:ing)?|ask(?:ing)?)\b",
        "rhetorical reader question",
        "start",
        action="count",
    ),
    P(
        "D20",
        r"(?:Have you ever|Ever) wondered\b",
        "rhetorical reader question",
        "start",
        action="count",
    ),
    P(
        "D20",
        r"If [^,?]{3,60}\b(?:is|are|was|were) (?:so|that) \w+,\s*(?:then )?(?:why|how come)\b[^?]*\?",
        "rhetorical reader question",
        "start",
        action="count",
    ),
    # ---------------------------------------------------------- E syntax (regex part)
    P(
        "E5",
        r"\b(?:has|have|had) been shown to\b|\bcan be used to\b|\b(?:is|are|was|were) designed to (?:facilitate|enable|help|support|provide)\b|\bserves to\b",
        "periphrastic verb",
        suggest="use the direct verb",
    ),
    P(
        "E6",
        r"\b(?:represents?|represented|marks?|marked|signals?|signaled|embod(?:y|ies|ied)) (?:a|an|the) (?:\w+ ){0,2}(?:shift|milestone|turning point|step|departure|new chapter|watershed|evolution|leap|new era|commitment|testament)\b",
        "inflating copula dodge",
        severity="error",
    ),
    P(
        "E11",
        r"(?:The|Here's|Here is|One|My|Our) (?:\w+ ){0,3}\w+:\s+(?-i:[a-z])",
        "staged colon reveal",
        "start",
        unless=r"^\W*(?:\w+ ){0,5}?(?:is|are|was|were|looks?|like|follows?|following|includes?|these|example|steps|ways|tips|reasons)\b[^:]*:",
    ),
    P("E13", TRANSITIONS + r",\s*", "stock transition", "start", "delete", skip_genres=("academic",)),
    # ---------------------------------------------------------- F tone
    P(
        "F1",
        r"While [^,]{3,90}\b(?:benefits?|advantages?|promise|potential|strengths?|upsides?|merits?|valuable|useful|powerful)\b[^,]{0,60}, (?:it|they|there|this|that)\b[^.]{0,80}\b(?:risks?|drawbacks?|challenges?|downsides?|limitations?|concerns?|pitfalls?)\b",
        "balancing hedge",
        "start",
        severity="error",
    ),
    P(
        "F2",
        r"\b(?:studies|research|surveys|data) (?:shows?|suggests?|indicates?|has shown|have shown|consistently show)\b|\bexperts (?:agree|say|believe|warn|suggest)\b|\bit is (?:widely|generally|commonly) (?:believed|accepted|known|agreed)\b|\bmany (?:argue|believe|experts|researchers|people (?:assume|believe|think))\b",
        "vague authority",
        unless_ents=("ORG", "PERSON", "DATE", "WORK_OF_ART", "LAW"),
        unless=r"\[\d+\]|\([A-Z][\w-]+(?: et al\.)?,? \d{4}\)|https?://",
    ),
    P(
        "F3",
        r"\b(?:an? )?(?:strange |odd |bittersweet |curious |complex |heady |familiar )?(?:mix|blend|mixture|tangle|cocktail|swirl) of (?:\w+ ){0,1}(?:pride|sadness|relief|dread|joy|fear|grief|hope|anger|guilt|excitement|anxiety|nostalgia|longing|regret|gratitude|love|shame|awe|unease|resentment|nervousness|anticipation)\b|\bfelt a (?:wave|surge|pang|rush|flicker|twinge|knot) of\b|\bthe weight of the unspoken\b",
        "emotion inventory",
    ),
    P(
        "F4",
        r"\b(?:voice|whisper) (?:barely|scarcely) above a whisper\b|\bheart (?:hammering|pounding|racing) (?:against|in) (?:his|her|their|my) (?:ribs|chest)\b|\bthe air (?:thick|heavy) with\b|\ba smile playing (?:on|at) (?:his|her|their) lips\b|\beyes never leaving\b|\bcasting long shadows\b|\bbreath (?:she|he|they|I) didn't know (?:she|he|they|I) (?:was|were) holding\b|\ba testament to\b",
        "stock phrase",
    ),
    P("F4", r"\bcouldn't shake the feeling\b|\ba profound sense of\b", "stock fiction phrase", genres=("fiction",)),
    P(
        "F5",
        r"\b(?:Elara|Kael|Lyra|Seraphina|Thorne|Aria Chen|Dr\.? Chen|Kaelen|Elian|Zephyr|Isolde|Orion Vance|Mara Voss|Silas)\b",
        "model-default character name",
        genres=("fiction",),
    ),
    P(
        "F8",
        r"(?:Certainly|Sure|Absolutely|Of course|Great question|Happy to help)[!.,][^.!?\n]{0,120}(?:[.!:]\s*|$)",
        "chatbot residue",
        "first",
        "delete_sentence",
        severity="error",
    ),
    P(
        "F8",
        r"(?:Here's|Here is|Below is) (?:a|an|the|your) (?:polished|revised|rewritten|improved|updated|edited|humanized|refined|concise|summary|draft|version)\b[^.!?\n]{0,80}[:.]\s*$",
        "chatbot residue",
        "first",
        "delete_sentence",
        severity="error",
        conf=0.85,
    ),
    P(
        "F8",
        r"(?:Would you like me to|Let me know if you(?:'d| would) like|Feel free to (?:ask|reach out|let me know)|I hope this helps|Hope this helps|Do you want me to)\b[^\n]*$",
        "chatbot residue",
        "last_para",
        "delete_sentence",
        severity="error",
        conf=0.8,
    ),
    P(
        "F8",
        r"\bas an AI(?: language model)?\b|\bas of my (?:last )?(?:knowledge )?(?:update|cutoff|training)\b",
        "chatbot residue",
        severity="error",
    ),
    P(
        "F9",
        r"\bhidden gem\b|\brich cultural heritage\b|\bfascinating glimpse\b|\bnestled (?:in|among|between|within)\b|\bin the heart of\b",
        "brochure puffery",
    ),
    P(
        "F14",
        r"\bone of the (?:most|greatest|biggest) (?:significant|important|transformative|consequential|profound|"
        r"remarkable|momentous|pivotal|dramatic)?\s*\w+(?: \w+){0,2} in (?:human|modern|recorded|world) history\b|"
        r"\bchange(?:s|d)? the world forever\b|\b(?:will|could|would|may|might) (?:forever |fundamentally )?change "
        r"(?:the world|everything|history|the course of history)\b|\brevolutioni[sz]e the way (?:we|people|you|humans)\b",
        "grand historical claim",
    ),
    P(
        "F10",
        r"Despite (?:its|their|these|the|this|such) (?:\w+ )?(?:success|challenges|popularity|achievements|setbacks|obstacles|difficulties)\b",
        "despite-challenges formula",
        "start",
    ),
]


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
