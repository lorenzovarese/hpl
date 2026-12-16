"""Fixer safety, config validation, the rule registry, typed findings and the CLI contract."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
import yaml

from hpl import config, fixer, patterns
from hpl.cli import main
from hpl.config import ConfigError
from hpl.findings import REGISTRY, Finding, RuleId, Severity
from hpl.lint import LintOptions, ProfileMode, UnknownProfile, lint

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = sorted((ROOT / "examples").rglob("*.md"))
TRICKY = [
    "The tool shipped.\n\nFurthermore, iPhone users and eBay sellers saw it.\n\nIn conclusion, macOS support works.\n",
    "The tool works — iPhone users noticed it at once.\n",
    "Furthermore, config.yaml holds the settings.\n",
    "We leverage it  ,  `a  ,b` too. In conclusion, `x  ,y` holds.\n",
    "Certainly! Here is the summary of `run_all  ,x`.\n\nThe tool works with ACME Corp in Paris.\n",
]


def fixed(text, **kw):
    res = lint(text, profile=None, **kw)
    return fixer.apply(text, res.findings, doc=res.doc)[0]


# ------------------------------------------------------------------ 1. fixer safety
@pytest.mark.parametrize(
    "src,expected",
    [
        ("Furthermore, iPhone users saw it.", "iPhone users saw it."),
        ("In conclusion, macOS support works.", "macOS support works."),
        ("Furthermore, eBay sellers saw it.", "eBay sellers saw it."),
        ("Furthermore, config.yaml holds the settings.", "config.yaml holds the settings."),
        ("Furthermore, the tool works.", "The tool works."),
    ],
)
def test_fix_keeps_the_spelling_of_names(src, expected):
    assert fixed(src) == expected


def test_emdash_fix_keeps_mixed_case_name():
    out = fixed("The tool works — iPhone users noticed it at once.")
    assert "IPhone" not in out


@pytest.mark.parametrize("text", [p.read_text() for p in EXAMPLES] + TRICKY)
def test_fix_preserves_protected_text(text):
    res = lint(text, profile=None)
    new, applied = fixer.apply(text, res.findings, 0.0, doc=res.doc)
    touched = [(f.start, f.end) for f in applied]
    for s, e in res.doc.protected:
        if not any(a < e and s < b for a, b in touched):
            assert text[s:e] in new


def test_tidy_does_not_reach_into_inline_code():
    out = fixed("We leverage it `a  ,b` too.")
    assert "`a  ,b`" in out


def test_invariant_catches_tidy_damage(monkeypatch):
    # with the window clipping turned off, tidy() would squeeze the spaces inside the code
    text = "We leverage `a  ,b` too."
    res = lint(text, profile=None)
    monkeypatch.setattr(fixer, "_window", lambda prot, s, e, n: (max(0, s - 3), min(n, e + 6)))
    with pytest.raises(fixer.FixInvariantError):
        fixer.apply(text, res.findings, doc=res.doc)


# ------------------------------------------------------------------ 2. config validation
def _cfg(tmp_path, body):
    (tmp_path / ".hpl.yaml").write_text(body)
    (tmp_path / "a.md").write_text("Some $T(n,k)$ text here.\n")
    return str(tmp_path / "a.md")


@pytest.mark.parametrize(
    "body,needle",
    [
        ('notation:\n  - forbid: "T(n,"\n    use: "T(k,n)"\n', "notation[0].forbid: invalid regex"),
        ("glossary:\n  code_names: [fastpath]\n", "glossary.code_names must be a dict"),
        ("glossary:\n  terms: warm cache\n", "glossary.terms must be a list"),
        ("notation:\n  - forbid: x\n", "needs both 'forbid' and 'use'"),
        (
            "reserved:\n  - {symbol: '\\lambda', means: rate, conflicts: ['(']}\n",
            "reserved[0].conflicts[0]: invalid regex",
        ),
        ("glossary:\n  code_names:\n    warm: {replace: x, exept: [y]}\n", "unknown keys ['exept']"),
        ("glossary: [\n", "not valid YAML"),
    ],
)
def test_bad_config_names_file_and_key(tmp_path, body, needle):
    path = _cfg(tmp_path, body)
    with pytest.raises(ConfigError) as e:
        config.load(path)
    assert needle in str(e.value) and ".hpl.yaml" in str(e.value)


def test_bad_config_exits_2_without_traceback(tmp_path, capsys):
    path = _cfg(tmp_path, 'notation:\n  - forbid: "T(n,"\n    use: x\n')
    assert main(["lint", path, "--profile", "none"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("hpl: ") and "Traceback" not in err


def test_config_search_stops_at_repo_root(tmp_path):
    (tmp_path / ".hpl.yaml").write_text("glossary:\n  terms: [warm cache]\n")
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "docs").mkdir()
    assert config.load(str(repo / "docs" / "x.md")) == config.EMPTY


def test_example_config_still_loads():
    cfg = config.load(str(ROOT / "examples" / "report" / "report.md"))
    assert cfg.terms and cfg.notation and cfg.source.name == ".hpl.yaml"


# ------------------------------------------------------------------ 3. rule registry
def test_unregistered_rule_is_refused():
    with pytest.raises(KeyError):
        Finding("Z9", 0, 1, "nope")


def test_every_rule_the_code_can_emit_is_registered():
    ids = {p.rule for p in patterns.PATTERNS}
    ids |= {e["rule"] for e in yaml.safe_load((ROOT / "src/hpl/data/lexicon.yaml").read_text())}
    assert ids <= REGISTRY.keys()


@pytest.mark.parametrize("text", [p.read_text() for p in EXAMPLES])
def test_example_findings_are_registered(text):
    assert all(f.rule.base in REGISTRY for f in lint(text).findings)


def test_interactions_are_declared_on_specs():
    assert REGISTRY["E11"].yields_to == ("R5",)
    assert REGISTRY["F8"].may_touch_protected and not REGISTRY["B1"].may_touch_protected
    assert not REGISTRY["R3"].calibrated and REGISTRY["R3"].genre_raise == ("report",)
    assert REGISTRY["R7"].genre_raise == ()


# ------------------------------------------------------------------ 4. typed ids, severities, profiles
def test_rule_id_and_severity_behave_as_strings():
    r = RuleId.tell("gpt5")
    assert r == "P:gpt5" and r.base == "P" and r.variant == "gpt5"
    assert RuleId("E11").variant is None
    assert Severity.WARN == "warn" and {Severity.WARN} == {"warn"} and f"{Severity.WARN:5}" == "warn "
    assert Severity.ERROR.lower() is Severity.WARN and Severity.INFO.lower() is Severity.INFO
    assert Severity.INFO.raise_() is Severity.WARN and Severity.ERROR.raise_() is Severity.ERROR


def test_bad_severity_fails_at_construction():
    with pytest.raises(ValueError):
        Finding("B1", 0, 1, "x", severity="warning")


def test_unknown_profile_is_refused():
    with pytest.raises(UnknownProfile):
        LintOptions(profile="bogus")
    assert LintOptions(profile=None).profile is ProfileMode.NONE
    assert LintOptions(profile="auto").profile is ProfileMode.AUTO


def test_cli_unknown_profile_exits_2(capsys):
    with pytest.raises(SystemExit) as e:
        main(["lint", str(EXAMPLES[0]), "--profile", "bogus"])
    assert e.value.code == 2 and "unknown profile" in capsys.readouterr().err


# ------------------------------------------------------------------ 5. immutable findings
def test_findings_are_frozen():
    f = Finding("B1", 0, 1, "x")
    with pytest.raises(FrozenInstanceError):
        f.severity = "error"
    with pytest.raises(TypeError):
        f.data["k"] = 1


def test_calibration_returns_new_findings():
    from hpl import calibration

    text = "The tool works — mostly. The plan — sadly — failed."
    before = lint(text, profile="claude-opus-5-5", calibrate=False).findings
    snapshot = [(f.rule, f.severity, dict(f.data)) for f in before]
    calibration.weigh(before, "claude-opus-5-5")
    assert [(f.rule, f.severity, dict(f.data)) for f in before] == snapshot


def test_lint_is_deterministic():
    text = (ROOT / "examples" / "ai_draft.md").read_text()
    a, b = lint(text), lint(text)
    assert [(f.rule, f.start, f.severity, f.message) for f in a.findings] == [
        (f.rule, f.start, f.severity, f.message) for f in b.findings
    ]


# ------------------------------------------------------------------ 6. CLI contract
def test_options_and_keywords_agree():
    text = "We leverage the cache."
    a = lint(text, LintOptions(profile=ProfileMode.NONE))
    b = lint(text, profile=None)
    assert [f.rule for f in a.findings] == [f.rule for f in b.findings]
    with pytest.raises(TypeError):
        lint(text, "general")


def test_fix_in_place_with_stdin_is_refused(capsys):
    assert main(["fix", "-", "-i"]) == 2
    assert "-i needs a file" in capsys.readouterr().err


def test_fix_in_place_is_atomic_and_keeps_mode(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("Furthermore, the tool works.\n")
    p.chmod(0o640)
    assert main(["fix", str(p), "-i", "--profile", "none"]) == 0
    assert p.read_text() == "The tool works.\n"
    assert p.stat().st_mode & 0o777 == 0o640
    assert [x.name for x in tmp_path.iterdir()] == ["a.md"]


def test_fix_exits_1_when_errors_remain(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("Monitoring plays a pivotal role in catching problems.\n")
    assert main(["fix", str(p), "--profile", "none"]) == 1


def test_non_utf8_input_exits_2(tmp_path, capsys):
    p = tmp_path / "a.md"
    p.write_bytes(b"\xff\xfe\x00bad")
    assert main(["lint", str(p)]) == 2
    assert "not UTF-8" in capsys.readouterr().err


# ------------------------------------------------------------------ R2 allowlist
def test_r2_allow_list():
    text = "Rule R2 and B11 fire, and spaCy parses. The nbins value and run_all stay flagged."
    plain = {text[f.start : f.end] for f in lint(text, profile=None, settings={}).findings if f.rule == "R2"}
    assert {"R2", "B11", "spaCy", "run_all"} <= plain
    cfg = {"glossary": {"allow": [r"[BR]\d{1,2}", "spaCy"]}}
    allowed = {text[f.start : f.end] for f in lint(text, profile=None, settings=cfg).findings if f.rule == "R2"}
    assert allowed == {"run_all"}


def test_r2_allow_is_a_full_match():
    cfg = {"glossary": {"allow": ["R2"]}}
    hits = [f for f in lint("Use R22 here.", profile=None, settings=cfg).findings if f.rule == "R2"]
    assert hits


def test_r2_allow_invalid_regex(tmp_path):
    path = _cfg(tmp_path, "glossary:\n  allow: ['[R']\n")
    with pytest.raises(ConfigError, match=r"glossary.allow\[0\]: invalid regex"):
        config.load(path)


def test_repo_config_allows_rule_ids():
    hits = [f for f in lint((ROOT / "README.md").read_text(), path=str(ROOT / "README.md")).findings if f.rule == "R2"]
    assert not hits


# ------------------------------------------------------------------ inline HTML
@pytest.mark.parametrize(
    "src,masked",
    [
        ("<b>This guide</b><sup>D8</sup> how", "   This guide         D8       how"),
        ('<a href="u" class=x>t</a> <br/> <!-- c -->', " " * 20 + "t" + " " * 21),
        ("if a < b and c > d", "if a < b and c > d"),
        ("n<5 and m>3", "n<5 and m>3"),
    ],
)
def test_mask_inline_html(src, masked):
    from hpl.document import mask_inline

    assert mask_inline(src) == masked


def test_html_tags_are_not_words():
    text = "<b>The cache</b> stores pages. <b>The cache</b> keeps them. <b>The cache</b> drops them."
    assert "E12" in {f.rule for f in lint(text, profile=None).findings}
    tagged = "<b>Cache</b> stores pages. <i>Old</i> pages leave. <span>New</span> ones arrive."
    assert "E12" not in {f.rule for f in lint(tagged, profile=None).findings}


def test_rules_see_through_tags():
    assert "B1" in {f.rule for f in lint("We <b>leverage</b> the cache.", profile=None).findings}


def test_fix_never_breaks_html():
    text = "<b>The best part?</b><sup>x</sup> It works. <b>Let's break it down.</b><sup>y</sup>\n\nMore text here."
    out = fixed(text)
    for tag in ("<b>", "</b>", "<sup>", "</sup>"):
        assert out.count(tag) == text.count(tag)


def test_sentence_delete_may_not_cut_inline_code():
    text = "The tool shipped.\n\nWould you like me to run `make  ,all` for you?"
    res = lint(text, profile=None)
    f8 = [f for f in res.findings if f.rule == "F8"]
    assert f8 and all(not res.doc.cuts_protected(f.start, f.end) or f.fix is None for f in f8)


# ------------------------------------------------------------------ profile matching and lazy imports
def test_cli_import_does_not_load_spacy():
    import subprocess
    import sys

    code = "import sys, hpl.cli; hpl.cli.main(['rules']); print('spacy' in sys.modules, 'lemminflect' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "False False"


def test_profile_validation_does_not_load_spacy():
    import subprocess
    import sys

    code = "import sys; from hpl.lint import parse_profile; parse_profile('gpt5'); print('spacy' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "False"


def _terms(text, slug="gemini-2-5-pro"):
    from hpl import profiles

    p = profiles.load_all()[slug]
    return [text[m.start : m.end].lower() for m, _ in profiles.select(p, profiles.text_matches(text))]


def test_tells_match_both_apostrophes_and_any_case():
    assert "in today's fast" in _terms("In today's fast-paced world.")
    assert "in today’s fast" in _terms("In Today’s fast-paced world.")


def test_tells_match_across_masked_markup():
    from hpl import profiles
    from hpl.document import Document

    doc = Document.from_text("The bridge is a <b>testament</b> to the town.")
    p = profiles.load_all()["gemini-2-5-pro"]
    assert "is a testament" in {m.term for m, _ in profiles.select(p, profiles.doc_matches(doc))}


def test_tell_groups_keep_regex_semantics():
    from hpl import profiles

    p = profiles.load_all()["gemini-2-5-pro"]
    picked = profiles.select(p, profiles.text_matches("Performance is not just a feature."))
    idx = sorted(p["_by_term"][m.term][0] for m, _ in picked)
    # overlapping tells are all counted when they sit in different groups, never twice in one group
    groups = [i // profiles.GROUP for i in idx]
    assert len(groups) == len(set(groups)) or len(picked) == 1


def test_detect_is_cached_per_document():
    from hpl import profiles
    from hpl.document import Document

    doc = Document.from_text("In today's fast-paced world, we leverage synergy.")
    profiles.detect(doc)
    first = doc.cache["tells"]
    profiles.run(doc, "gemini-2-5-pro")
    assert doc.cache["tells"] is first


def test_sentence_delete_leaves_no_trailing_space():
    assert (
        fixed("The best part? It's free. Let's break it down.\nNext line.\n")
        == "The best part? It's free.\nNext line.\n"
    )
    assert fixed("It's free. Let's break it down.") == "It's free."
