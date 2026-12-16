"""Rule data: the YAML files under hpl/data, checked with pydantic when they load.

The rules' logic lives in Python. Their vocabulary does not: regex rows, the
lexicon and the word lists are data, so they can be read, reviewed and changed
without touching code. Every file is validated once, on first use. A bad entry
fails with the file, the line and the field, so a typo is an error, not a rule
that silently never fires.

  data/patterns.yaml   regex rules (patterns.py)
  data/lexicon.yaml    single-word vocabulary rules (syntax.vocabulary)
  data/wordlists.yaml  named word lists the parse rules look words up in
"""

from __future__ import annotations

import functools
import re
from importlib import resources
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .findings import GENRES, REGISTRY

AP = "['’]"
SCOPES = ("sentence", "start", "heading", "heading_like", "first", "last_para")
ACTIONS = ("flag", "count", "delete", "delete_sentence", "graded")
# spaCy's English entity labels, for `unless_ents`
ENT_LABELS = frozenset(
    "PERSON NORP FAC ORG GPE LOC PRODUCT EVENT WORK_OF_ART LAW LANGUAGE "
    "DATE TIME PERCENT MONEY QUANTITY ORDINAL CARDINAL".split()
)
POS_TAGS = frozenset("ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X".split())


class RuleDataError(ValueError):
    """A rule data file failed validation."""


def widen(rx: str) -> str:
    """Patterns are written with a plain apostrophe; match ' and ’."""
    return rx.replace("'", AP)


def _compiles(rx: str) -> str:
    try:
        re.compile(widen(rx), re.I)
    except re.error as e:
        raise ValueError(f"bad regex: {e}") from None
    return rx


def _known_rule(rule: str) -> str:
    if rule not in REGISTRY:
        raise ValueError(f"unknown rule id {rule!r}: register it in findings.py first")
    return rule


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PatternSpec(_Entry):
    """One regex rule. See patterns.py for what scope and action mean."""

    rule: str
    rx: str
    msg: str
    scope: Literal[SCOPES] = "sentence"
    action: str = "flag"
    severity: Literal["error", "warn", "info"] = "warn"
    conf: float = Field(1.0, ge=0, le=1)
    genres: tuple[Literal[GENRES], ...] = ()
    skip_genres: tuple[Literal[GENRES], ...] = ()
    unless_ents: tuple[str, ...] = ()
    unless: str | None = None
    suggest: str | None = None

    _rule = field_validator("rule")(_known_rule)
    _rx = field_validator("rx")(_compiles)

    @field_validator("unless")
    @classmethod
    def _unless(cls, v):
        return None if v is None else _compiles(v)

    @field_validator("unless_ents")
    @classmethod
    def _ents(cls, v):
        bad = sorted(set(v) - ENT_LABELS)
        if bad:
            raise ValueError(f"unknown entity labels {bad}")
        return v

    @model_validator(mode="after")
    def _action(self):
        if self.action in ACTIONS:
            groups = re.compile(widen(self.rx)).groups
            if self.action == "graded" and groups < 1:
                raise ValueError("action 'graded' needs a capture group in rx")
            return self
        # anything else is a replacement template: its backrefs must exist
        refs = [int(g) for g in re.findall(r"\\(\d+)|\\g<(\d+)>", self.action) for g in g if g]
        groups = re.compile(widen(self.rx)).groups
        if refs and max(refs) > groups:
            raise ValueError(f"action refers to group {max(refs)}, rx has {groups}")
        return self


class LexiconEntry(_Entry):
    """One vocabulary rule, matched on spaCy lemma and part of speech."""

    rule: str
    lemma: str
    pos: tuple[str, ...]
    replace: str | None = None
    suggest: str | None = None
    except_: tuple[str, ...] = Field((), alias="except")
    conf: float = Field(0.9, ge=0, le=1)

    _rule = field_validator("rule")(_known_rule)

    @field_validator("pos")
    @classmethod
    def _pos(cls, v):
        bad = sorted(set(v) - POS_TAGS)
        if bad or not v:
            raise ValueError(f"unknown or missing POS tags {bad}")
        return v

    @field_validator("except_")
    @classmethod
    def _except(cls, v):
        return tuple(_compiles(x) for x in v)

    @functools.cached_property
    def exceptions(self) -> tuple[re.Pattern, ...]:
        return tuple(re.compile(x, re.I) for x in self.except_)


class WordList(_Entry):
    """A named list of words. `groups` instead of `words` for lists of sets."""

    rules: tuple[str, ...]
    note: str | None = None
    words: tuple[str, ...] = ()
    groups: tuple[tuple[str, ...], ...] = ()

    @field_validator("rules")
    @classmethod
    def _rules(cls, v):
        if not v:
            raise ValueError("name the rules that use this list")
        return tuple(_known_rule(r) for r in v)

    @model_validator(mode="after")
    def _shape(self):
        if bool(self.words) == bool(self.groups):
            raise ValueError("give exactly one of words or groups")
        for ws in (self.words, *self.groups):
            dup = sorted({w for w in ws if ws.count(w) > 1})
            if dup:
                raise ValueError(f"duplicate words {dup}")
            blank = [w for w in ws if not w.strip() or w != w.strip()]
            if blank:
                raise ValueError(f"blank or padded words {blank}")
        return self


# ------------------------------------------------------------------ loading
def _read(name: str):
    text = resources.files("hpl").joinpath(f"data/{name}").read_text(encoding="utf-8")
    return text, yaml.safe_load(text)


def _lines(text: str) -> list[int]:
    """1-based start line of each top-level item, list or mapping."""
    node = yaml.compose(text)
    if isinstance(node, yaml.SequenceNode):
        return [n.start_mark.line + 1 for n in node.value]
    return [k.start_mark.line + 1 for k, _ in node.value]


def _fail(name: str, text: str, idx: int, label: str, err: ValidationError):
    line = _lines(text)[idx]
    why = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'entry'}: {e['msg']}" for e in err.errors())
    raise RuleDataError(f"{name}:{line}: {label}: {why}") from None


def _load_list(name: str, model):
    text, data = _read(name)
    if not isinstance(data, list):
        raise RuleDataError(f"{name}: expected a list of entries")
    out = []
    for i, raw in enumerate(data):
        try:
            out.append(model.model_validate(raw))
        except ValidationError as e:
            label = raw.get("rule", "?") if isinstance(raw, dict) else "?"
            _fail(name, text, i, label, e)
    return tuple(out)


@functools.lru_cache(maxsize=1)
def patterns() -> tuple[PatternSpec, ...]:
    return _load_list("patterns.yaml", PatternSpec)


@functools.lru_cache(maxsize=1)
def lexicon() -> tuple[LexiconEntry, ...]:
    return _load_list("lexicon.yaml", LexiconEntry)


@functools.lru_cache(maxsize=1)
def wordlists() -> dict[str, WordList]:
    name = "wordlists.yaml"
    text, data = _read(name)
    if not isinstance(data, dict):
        raise RuleDataError(f"{name}: expected a mapping of list names")
    out = {}
    for i, (key, raw) in enumerate(data.items()):
        try:
            out[key] = WordList.model_validate(raw)
        except ValidationError as e:
            _fail(name, text, i, key, e)
    return out


def words(name: str) -> frozenset[str]:
    """The word list `name` from wordlists.yaml."""
    return frozenset(wordlists()[name].words)


def groups(name: str) -> tuple[frozenset[str], ...]:
    """The list of word sets `name` from wordlists.yaml."""
    return tuple(frozenset(g) for g in wordlists()[name].groups)
