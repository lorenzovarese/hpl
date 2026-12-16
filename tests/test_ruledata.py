"""The rule data files load, and a bad entry fails loudly with its line."""

from __future__ import annotations

import pytest

from hpl import ruledata
from hpl.ruledata import LexiconEntry, PatternSpec, RuleDataError, WordList


def test_shipped_files_validate():
    assert len(ruledata.patterns()) >= 78
    assert len(ruledata.lexicon()) >= 94
    assert "emphatic_participle" in ruledata.wordlists()


def test_every_word_list_is_used():
    import pathlib

    src = "".join(p.read_text() for p in pathlib.Path(ruledata.__file__).parent.glob("*.py"))
    unused = [n for n in ruledata.wordlists() if f'("{n}")' not in src]
    assert not unused


@pytest.mark.parametrize(
    "entry, why",
    [
        ({"rule": "Z9", "rx": "x", "msg": "m"}, "unknown rule id"),
        ({"rule": "B4", "rx": "(unclosed", "msg": "m"}, "bad regex"),
        ({"rule": "B4", "rx": "x", "msg": "m", "scope": "paragraph"}, "scope"),
        ({"rule": "B4", "rx": "x", "msg": "m", "sevrity": "info"}, "sevrity"),
        ({"rule": "B4", "rx": "x", "msg": "m", "conf": 1.5}, "conf"),
        ({"rule": "B4", "rx": "x", "msg": "m", "genres": ["poetry"]}, "genres"),
        ({"rule": "B4", "rx": "x", "msg": "m", "unless_ents": ["CITY"]}, "entity labels"),
        ({"rule": "B4", "rx": "(a)", "msg": "m", "action": r"\2"}, "group 2"),
        ({"rule": "B4", "rx": "a", "msg": "m", "action": "graded"}, "capture group"),
        ({"rule": "B4", "rx": "x", "msg": "m", "unless": "[bad"}, "bad regex"),
    ],
)
def test_bad_pattern_is_rejected(entry, why):
    with pytest.raises(ValueError, match=why):
        PatternSpec.model_validate(entry)


def test_replacement_with_valid_backref_passes():
    PatternSpec.model_validate({"rule": "B4", "rx": "(a) (b)", "msg": "m", "action": r"\2 \1"})


def test_bad_lexicon_entry_is_rejected():
    with pytest.raises(ValueError, match="sugar"):  # an unquoted comma in YAML made a stray key
        LexiconEntry.model_validate({"rule": "B1", "lemma": "refine", "pos": ["VERB"], "sugar": None})
    with pytest.raises(ValueError, match="POS"):
        LexiconEntry.model_validate({"rule": "B1", "lemma": "x", "pos": ["VRB"]})


@pytest.mark.parametrize(
    "entry, why",
    [
        ({"rules": ["E2"], "words": ["a", "a"]}, "duplicate"),
        ({"rules": ["E2"], "words": ["a "]}, "padded"),
        ({"rules": [], "words": ["a"]}, "name the rules"),
        ({"rules": ["E2"]}, "exactly one"),
        ({"rules": ["E2"], "words": ["a"], "groups": [["b"]]}, "exactly one"),
    ],
)
def test_bad_word_list_is_rejected(entry, why):
    with pytest.raises(ValueError, match=why):
        WordList.model_validate(entry)


def test_load_error_names_file_and_line(monkeypatch):
    text = "- rule: B4\n  rx: ok\n  msg: m\n- rule: B4\n  rx: '(oops'\n  msg: m\n"
    import yaml

    monkeypatch.setattr(ruledata, "_read", lambda name: (text, yaml.safe_load(text)))
    with pytest.raises(RuleDataError, match=r"patterns\.yaml:4: B4: rx: .*bad regex"):
        ruledata._load_list("patterns.yaml", PatternSpec)
