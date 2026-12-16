"""Issue 7: gaps found linting a short AI-written essay (tests/fixtures/quantum_leap.md)."""

from pathlib import Path

import pytest

from hpl import lint as lint_mod
from hpl import prompt
from hpl.cli import main
from hpl.findings import Finding, RuleId
from hpl.lint import lint

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "quantum_leap.md"
ESSAY = FIXTURE.read_text()


def found(text, rule, **kw):
    res = lint(text, profile=None, **kw)
    return [(f, res.doc.text[f.start : f.end]) for f in res.findings if f.rule.base == rule]


def excerpts(text, rule, **kw):
    return [e for _, e in found(text, rule, **kw)]


@pytest.fixture(scope="module")
def essay():
    res = lint(ESSAY, profile=None)
    return res, {(f.rule.base, ESSAY[f.start : f.end]): f for f in res.findings}


# --------------------------------------------------------------- part 1: missed patterns
def test_fixture_fires_every_new_check(essay):
    _, by = essay
    expected = {
        ("E2", ", powering everything from spreadsheets to streaming video"): "info",
        ("E2", ", exponentially increasing the machine's processing power"): "info",
        ("C9", 'aren\'t just "faster" versions of our current laptops; they are'): "info",
        ("D18", "The Secret Sauce"): "warn",
        ("D18", "The Road Ahead"): "warn",
        ("D18", "Closing Thoughts"): "warn",
        ("D19", "Enter quantum computing."): "warn",
        ("D20", "You might wonder"): "warn",
        ("D20", "If quantum computing is so powerful, why isn't there one on your desk?"): "warn",
        ("D2", "The quantum leap is coming. We just have to keep the qubits cold."): "warn",
        ("F14", "one of the most significant shifts in human history"): "warn",
    }
    for key, sev in expected.items():
        assert key in by, key
        assert by[key].severity == sev, key


@pytest.mark.parametrize(
    "text",
    [
        "The model reads the file, using the one-factor driver for each run.",
        "Sales rose in March, increasing revenue by 12 percent.",
        "She left the room, slamming the door behind her and the one after it.",
    ],
)
def test_e2_keeps_trailing_clauses_with_facts(text):
    assert not excerpts(text, "E2")


def test_e2_emphatic_participle_after_adverb_is_a_warning():
    [(f, _)] = found("The firm cut prices, further highlighting its weak position in the market.", "E2")
    assert f.severity == "warn"


def test_c9_semicolon_form():
    assert excerpts("The tools aren't just helpers; they are the product itself.", "C9")
    assert not excerpts("The tool is not only fast, and it was tested twice.", "C9")


@pytest.mark.parametrize("heading", ["Results", "Conclusion", "Why the cache misses", "Road works on the A2"])
def test_d18_leaves_plain_headings(heading):
    assert not excerpts(f"# {heading}\n\nThe cache works.\n", "D18")


def test_d18_is_case_blind_and_stops_at_the_colon():
    assert excerpts("## Final thoughts\n\nText.\n", "D18") == ["Final thoughts"]
    assert excerpts("## The Secret Sauce: Caching\n\nText.\n", "D18") == ["The Secret Sauce"]


def test_d18_reads_plain_text_headings():
    text = "The cache keeps pages for a day. Old pages leave.\n\nFinal Thoughts\n\nThe cache works well enough.\n"
    assert excerpts(text, "D18") == ["Final Thoughts"]
    assert not excerpts("Text here.\n\nFinal thoughts on the cache are below.\n\nMore text.\n", "D18")
    # the wider scope is D18's own: D8 still reads only real headings
    assert not excerpts("Text here.\n\nSummary\n\nMore text.\n", "D8")


PROSE = "The cache keeps pages for a day. Old pages leave at night."


@pytest.mark.parametrize(
    "text",
    [
        f"## Setup\n\nEnter the room.\n\n{PROSE}\n",  # after a heading
        f"{PROSE}\n\nEnter the data:\n\n- one\n- two\n",  # introduces what follows
        f"{PROSE}\n\nEnter the room?\n\n{PROSE}\n",  # a question
        f"{PROSE}\n\nMeet the team.\n",  # the last block
        f"{PROSE}\n\nEnter Settings\n\n{PROSE}\n",  # no full stop: a heading in plain text
    ],
)
def test_d19_leaves_ordinary_short_lines(text):
    assert not excerpts(text, "D19")


def test_d19_reports_only_the_stage_direction():
    assert excerpts(f"{PROSE}\n\nMeet the new cache.\n\n{PROSE}\n", "D19") == ["Meet the new cache."]
    assert not excerpts(f"{PROSE}\n\nThen it broke.\n\n{PROSE}\n", "D19")


def test_d20_one_is_info_two_is_warn():
    one = "You might wonder why the cache is slow. It reads from disk."
    assert {f.severity for f, _ in found(one, "D20")} == {"info"}
    two = one + "\n\nIf the cache is so slow, why keep it? It is cheap."
    assert {f.severity for f, _ in found(two, "D20")} == {"warn"}


def test_d2_couplet_needs_short_factless_pair():
    body = " ".join(["The cache keeps every page it reads for one full day before it drops it."] * 12)
    assert excerpts(f"{body}\n\nThe cache is here. We just keep it warm.\n", "D2")
    assert not excerpts(f"{body}\n\nThe cache is here. It saved 40 ms per page.\n", "D2")
    assert not excerpts("Short note. The cache is here. We keep it warm.\n", "D2")


@pytest.mark.parametrize(
    "text",
    [
        "The war ended in 1945 and the treaty followed.",
        "It was one of the most important ideas we had.",
    ],
)
def test_f14_leaves_ordinary_claims(text):
    assert not excerpts(text, "F14")


@pytest.mark.parametrize(
    "text",
    [
        "This will change the world forever.",
        "The tool could revolutionize the way we write.",
        "It was one of the greatest inventions in human history.",
    ],
)
def test_f14_grand_claims(text):
    assert excerpts(text, "F14")


# --------------------------------------------------------------- part 2: false positives
def test_b8_skips_literal_space_and_solutions(essay):
    _, by = essay
    assert ("B8", "space") not in by and ("B8", "solutions") not in by


def test_b8_still_flags_the_vague_senses():
    text = (
        "Our solution helps every stakeholder in this space. The framework gives each stakeholder a journey. "
        "The ecosystem keeps the methodology. Startups in the AI space build a landscape."
    )
    words = excerpts(text, "B8")
    assert "solution" in words and "space" in words


@pytest.mark.parametrize("name", ["README", "LICENSE", "TODO"])
def test_r3_knows_file_names(name):
    assert not excerpts(f"The {name} says the tool is fast.", "R3")


def test_e9_skips_a_verb_inside_brackets():
    text = (
        "- [ ] Items 1 to 7 each fire on the fixture at the severity proposed above (or a severity agreed in review).\n"
    )
    assert not excerpts(text, "E9")


def test_r2_skips_stop_words_shown_as_code():
    text = "The regex needs `but` here.\n\nThe tool is fast but the docs are thin."
    assert not excerpts(text, "R2")
    assert excerpts("The `nbins` value is set. Then nbins grows.", "R2")


def test_r5_list_items_get_list_advice():
    res = lint("Text.\n\n- **Cache:** keeps pages.\n- **Store:** keeps files.\n", profile=None)
    r5 = [f for f in res.findings if f.rule == "R5"]
    assert r5 and all("heading" not in f.suggestion for f in r5)
    para = [f for f in lint("**Cache.** It keeps pages.", profile=None).findings if f.rule == "R5"]
    assert "heading" in para[0].suggestion


# --------------------------------------------------------------- part 3: hpl prompt
def test_prompt_on_the_essay(essay):
    res, _ = essay
    p = prompt.build(res)
    assert "trained part" not in p and "experiment" not in p  # no designs block
    assert "reader who was not there" not in p  # R5 alone adds no reader block
    assert "Paragraph pass" in p and "Then make the paragraph pass" in p
    assert "B8" not in p and '"space"' not in p


def test_prompt_strict_keeps_flagged_passages_only(essay):
    res, _ = essay
    p = prompt.build(res, strict=True)
    assert "Paragraph pass" not in p
    assert "Edit only the flagged passages" in p


def test_prompt_reader_blocks_by_rule_and_genre():
    cfg = {}
    r3 = "The QPU runs fast. It works."  # an acronym with no definition
    p = prompt.build(lint(r3, profile=None, settings=cfg))
    assert "reader who was not there" in p and "trained part" not in p
    assert "A short definition at the first use of a term is allowed anywhere" in p
    p = prompt.build(lint(r3, profile=None, settings=cfg, genre="report"))
    assert "trained part" in p


def test_prompt_marks_low_confidence_fixes():
    p = prompt.build(lint("The tool could revolutionize energy grids.", profile=None))
    assert "Check first" in p


def test_cli_prompt_strict(capsys):
    assert main(["prompt", str(FIXTURE), "--profile", "none", "--strict"]) == 0
    assert "Paragraph pass" not in capsys.readouterr().out


# --------------------------------------------------------------- part 4: close profile scores
def _fake_profiles(monkeypatch, scores):
    def run(doc, slug):
        # both profiles flag the first word; each also flags a word of its own
        own = {"a": (4, 9), "b": (10, 15)}[slug]
        return [Finding(RuleId.tell(slug), 0, 3, "tell", "warn"), Finding(RuleId.tell(slug), *own, "tell", "warn")]

    monkeypatch.setattr(lint_mod.profiles, "load_all", lambda: {"a": {}, "b": {}})
    monkeypatch.setattr(lint_mod.profiles, "detect", lambda doc, source=None: scores)
    monkeypatch.setattr(lint_mod.profiles, "run", run)


def test_close_runner_up_profile_tells_are_reported(monkeypatch):
    _fake_profiles(monkeypatch, [("a", 4.4), ("b", 3.9)])
    res = lint("The cache sends files home now.", calibrate=False)
    tells = sorted((f.rule, f.start) for f in res.findings if f.rule.base == "P")
    assert res.profile == "a" and res.also == ["b"]
    assert tells == [("P:a", 0), ("P:a", 4), ("P:b", 10)]  # the shared span is reported once


def test_distant_runner_up_profile_is_ignored(monkeypatch):
    _fake_profiles(monkeypatch, [("a", 4.4), ("b", 2.0)])
    res = lint("The cache sends files home now.", calibrate=False)
    assert res.also == [] and {f.rule for f in res.findings if f.rule.base == "P"} == {"P:a"}


def test_evidence_line_leaves_out_reader_rules():
    from hpl.cli import _evidence

    ev = _evidence("claude-opus-4-20250514", {"R5": 6, "E2": 2})
    assert "R5" not in ev and "E2" in ev
