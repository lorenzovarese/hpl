import pytest

from hpl.fixer import apply
from hpl.lint import SEV_ORDER, lint


def rules(text, genre="general"):
    return {f.rule for f in lint(text, genre=genre, profile=None).findings}


def fixed(text):
    res = lint(text, profile=None)
    return apply(text, res.findings)[0]


# --------------------------------------------------------------- positives
@pytest.mark.parametrize(
    "rule,text",
    [
        ("B1", "We leverage the new cache."),
        ("B2", "The system is robust and fast."),
        ("B3", "In this realm, data rules."),
        ("B4", "That being said, the plan holds."),
        ("B5", "She led with quiet confidence."),
        ("C1", "It's not about the tools. It's about the judgment."),
        ("C1", "It's not a feature, it's a platform."),
        ("C2", "The hard part is rarely the code. It's deciding what to build."),
        ("C4", "AI carries the busywork. It never carries the judgment."),
        ("C5", "Not a bug. Not a feature. A design flaw."),
        ("C6", "The real skill is judgement, not process."),
        ("C7", "It's less about speed and more about trust."),
        ("C8", "Not because the person stopped mattering, but because the officer is reachable."),
        ("C9", "This isn't just a refactor, but also a rethink."),
        ("D1", "What matters here is the restraint."),
        ("D3", "This matters because teams ship faster."),
        ("D4", "When it comes to pricing, we keep it simple."),
        ("D5", "Let's break this down. The cache is slow."),
        ("D6", "Think of it as a Swiss Army knife for your workflow."),
        ("D7", "Here's the kicker: nobody reads the docs."),
        ("D8", "This guide walks you through the setup."),
        ("D10", "The best part? It's free."),
        ("D11", "Monitoring plays a pivotal role in catching problems."),
        ("D12", "Honestly? Most people never follow up."),
        ("D12", "It shipped late, and I won't pretend otherwise."),
        ("D13", "The tool shipped.\n\nLooking ahead, the future looks bright."),
        ("D14", "The tool shipped.\n\nIn conclusion, it works."),
        ("D15", "As mentioned above, the cache is slow."),
        ("D16", "You're not alone in this."),
        ("D17", "Tutoring stays."),
        ("E1", "That the system performed well is noteworthy."),
        ("E2", "The town grew quickly, underscoring its enduring significance for the region."),
        ("E3", "The homepage, reimagined."),
        ("E5", "The engine is able to process requests."),
        ("E6", "The report serves as a guide."),
        ("E6", "The award marks a milestone for the team."),
        ("E10", "The tool works — mostly."),
        ("E13", "Furthermore, the tool works."),
        ("F1", "While automation has clear benefits, it also carries risks."),
        ("F2", "Studies show that remote work helps."),
        ("F6", "The layout carries the weight of the argument."),
        ("F7", "Busy season eats the Fridays."),
        ("F8", "Certainly! Here is the summary.\n\nThe tool works."),
        ("F8", "The tool works.\n\nWould you like me to expand on any section?"),
        ("F9", "The village is a hidden gem."),
        ("F10", "Despite its success, the firm faces problems."),
        ("F11", "It is important to note that the cache is slow."),
        ("F4", "Her voice barely above a whisper, she left."),
    ],
)
def test_positive(rule, text):
    assert rule in rules(text), rules(text)


# --------------------------------------------------------------- negatives (legitimate English)
@pytest.mark.parametrize(
    "rule,text",
    [
        ("C1", "It isn't Tuesday. It's Wednesday the 4th."),
        ("C6", "The response was 406, not 421."),
        ("C6", "Bring the receipt, not just the box."),
        ("C8", "Not all of them agreed, but most did."),
        ("C8", "He did not go to the store, but to the park."),
        ("C5", "Not now. Not ever."),
        ("B2", "We fit a robust estimator to the data."),
        ("B1", "She placed the child in foster care."),
        ("B5", "They walked down a quiet street."),
        ("F6", "The plan carries risk."),
        ("F6", "Her view carries weight with the board."),
        ("F6", "The truck carries the load."),
        ("E6", "She serves as chair of the committee."),
        ("E6", "The capacitor functions as a filter."),
        ("D13", "The tool shipped.\n\nLooking ahead, the forecast calls for rain through Thursday."),
        ("F2", "A 2024 Stanford study of 16,000 workers found that remote work helps."),
        ("F8", "The tool works.\n\nThe launch is on Monday."),
        ("D12", "I'm not going to pretend I understand the tax code."),
        ("D3", "In this matter, the court ruled."),
        ("E11", "Bring three things: a pen, your ID and the form."),
        ("F7", "The winter killed the roses."),
        ("B6", "The real-time feed shows real estate prices."),
    ],
)
def test_negative(rule, text):
    assert rule not in rules(text), rules(text)


def test_quotes_are_not_linted():
    assert "B1" not in rules('He said "we leverage synergies" and left.')


def test_code_is_untouched():
    text = "Intro.\n\n```\nx  =  1  # leverage — robust\n```\n\nFurthermore, done."
    out = fixed(text)
    assert "x  =  1  # leverage — robust" in out
    assert out.endswith("Done.")


def test_entities_are_protected():
    out = fixed("Robust Analytics Inc. utilizes the cache.")
    assert out.startswith("Robust Analytics Inc.")
    assert "uses" in out


# --------------------------------------------------------------- fixes
@pytest.mark.parametrize(
    "src,expected",
    [
        ("We utilized the cache.", "We used the cache."),
        ("We delve into the logs.", "We dig into the logs."),
        ("An innovative and robust tool.", "An innovative and strong tool."),
        ("Furthermore, the tool works.", "The tool works."),
        ("In conclusion, it works.", "It works."),
        ("The engine is able to process requests.", "The engine processes requests."),
        ("The report serves as a guide.", "The report is a guide."),
        ("The reports served as guides.", "The reports were guides."),
        ("It's less about speed and more about trust.", "It's about trust."),
        ("This isn't just a refactor, but also a rethink.", "This is a refactor and a rethink."),
        ("Honestly? Most people never follow up.", "Most people never follow up."),
        ("The tool works — and it is fast.", "The tool works. And it is fast."),
        ("The tool — new this year — works.", "The tool, new this year, works."),
        ("It is important to note that the cache is slow.", "The cache is slow."),
    ],
)
def test_fix(src, expected):
    assert fixed(src) == expected


def test_budget_escalates_repeated_flips():
    text = "It's not about the tools. It's about the judgment.\n\nIt isn't a feature. It's a platform."
    sev = [f.severity for f in lint(text, profile=None).findings if f.rule == "C1"]
    assert sev and all(s == "error" for s in sev)


def test_single_flip_is_info():
    sev = [
        f.severity
        for f in lint("It's not about the tools. It's about the judgment.", profile=None).findings
        if f.rule == "C1"
    ]
    assert sev == ["info"]


def test_calibration_downgrades_em_dash_for_opus55():
    text = "The tool works — and it is fast. The cache — new this year — helps. The queue — oddly — stalls."
    plain = {f.severity for f in lint(text, profile="claude-opus-5-5", calibrate=False).findings if f.rule == "E10"}
    weighed = [f for f in lint(text, profile="claude-opus-5-5").findings if f.rule == "E10"]
    assert weighed and plain
    assert max(SEV_ORDER[f.severity] for f in weighed) >= max(SEV_ORDER[s] for s in plain)
    assert all(f.data["calibration_ratio"] < 0.67 for f in weighed)


def test_calibration_upgrades_strong_rule():
    text = "This matters because the cache is slow."
    sev = {f.severity for f in lint(text, profile="claude-opus-5-5").findings if f.rule == "D3"}
    assert sev and "info" not in sev


def test_calibration_off_without_profile():
    from hpl import calibration

    assert calibration.weigh([], None) == []
    assert calibration.ratios("gpt-4o-mini-dactyl") == {}


def test_b11_needs_recurring_synonyms():
    once = "The company grew. The firm hired. The business moved. The enterprise sold. The company won."
    twice = "The company grew. The firm hired. The business moved. The company sold. The firm won. The business lost."
    assert "B11" not in rules(once)
    assert "B11" in rules(twice)


@pytest.mark.parametrize(
    "rule,text",
    [
        # misfires found while labelling data/labels/precision.jsonl
        ("E1", "That all-or-nothing mindset cost me more progress than any single treat ever could."),
        ("E1", "That, in turn, helps to stave off depression."),
        ("E1", "That you matter."),
        ("E3", "1/3 cup walnuts, chopped"),
        ("B7", "Buttermilk balances the richness of the butter and brings out the brightness of the fruit."),
        ("F7", "The associate years in a law firm are demanding."),
    ],
)
def test_labelled_misfires(rule, text):
    assert rule not in rules(text)


def test_b7_nominalized_subject():
    assert "B7" in rules("The evolution of AI portrait generators allows for the creation of custom personas.")


def test_front_matter_and_div_fences_are_not_prose():
    text = (
        "---\nformat:\n  html:\n    toc: true\n---\n\n## One\n\nThe tool works.\n\n"
        "::: notes\nThe cache is slow.\n:::\n\n## Two\n\nThe queue stalls.\n\n::: notes\nIt restarts.\n:::\n"
    )
    res = lint(text, profile=None)
    assert not any(":::" in res.doc.text[f.start : f.end] or f.start < text.index("## One") for f in res.findings)
    assert [s.text for s in res.doc.prose] == [
        "The tool works.",
        "The cache is slow.",
        "The queue stalls.",
        "It restarts.",
    ]


def test_b8_skips_defined_terms():
    text = (
        "The pipeline framework is split into stages. The framework runs per job. "
        "We update the framework after each release. The factor grows."
    )
    assert "B8" not in rules(text)


def test_d2_skips_description_of_a_figure():
    text = "The queue drains every night.\n\nThe chart is a rough approximation for illustration."
    assert "D2" not in rules(text)


def test_math_is_not_prose():
    text = "Intro.\n\n$$\nE=mc^2+\\alpha(t)\n$$\n\nHere $k=(2, 3.5)$, assumed. It costs $5 and $10."
    res = lint(text, profile=None)
    assert not any(f.rule in ("E3", "E12", "E8") for f in res.findings)
    assert res.doc.is_protected(text.index("$k"), text.index("$k") + 3)


@pytest.mark.parametrize(
    "rule,text",
    [
        # misfires found on technical project notes
        (
            "B6",
            "We test on synthetic images. The real images are held out. Two real images failed. "
            "The genuine test is pending.",
        ),
        ("E4", "Half of the jars hold 3 litres and half hold 1, so the mean is 2."),
        ("E2", "Write a parser that reads logs from the server, using the standard two-pass tokenizer."),
        ("D3", "The meeting separated build time from the page speed that matters to visitors."),
    ],
)
def test_technical_misfires(rule, text):
    assert rule not in rules(text)


@pytest.mark.parametrize(
    "rule,text",
    [
        ("E4", "The tool caches every query, so you can get answers faster."),
        ("E2", "The company doubled its revenue, underscoring its commitment to growth."),
        ("D3", "This matters for the release schedule."),
    ],
)
def test_kept_after_tightening(rule, text):
    assert rule in rules(text)


def test_profile_tells_skip_own_terms_and_ruled_spans():
    from hpl import profiles

    slug = "claude-opus-5"
    terms = {t["term"] for t in profiles.load_all()[slug]["tells"]}
    assert "payoff" in terms and "rather than" in terms
    text = (
        "The payoff of a call is max(S-K, 0). Each payoff is averaged. A payoff table is stored. "
        "We price the payoff rather than fit it. Rather than refit, we reuse the table. "
        "We sample rather than enumerate."
    )
    fs = lint(text, profile=slug).findings
    assert not any(f.rule == f"P:{slug}" and text[f.start : f.end].lower() in ("payoff", "rather than") for f in fs)


@pytest.mark.parametrize(
    "text",
    [
        "Flour, sugar, butter, the number of eggs, and oven temperature need careful checks.",
        "- **Timing:** on a slow laptop with many tabs and extensions open, the two builds finish within a second.",
    ],
)
def test_e9_skips_coordination_and_labels(text):
    assert "E9" not in rules(text)


def test_e9_still_flags_heavy_modifier():
    assert "E9" in rules(
        "The report that the auditors wrote last spring with the old template for every branch office is the long part."
    )


# ---------------------------------------------------------------- reader rules (R)
CFG = {
    "glossary": {
        "code_names": {"turbo": "the fast build", "basis": {"replace": None, "except": ["basis points?"]}},
        "terms": ["bp", "warm cache"],
        "symbols": ["m"],
    },
    "notation": [{"forbid": r"f\(y,\s*x\)", "use": "f(x,y)"}],
    "reserved": [{"symbol": r"\theta", "means": "network weights", "conflicts": [r"\\kappa"]}],
}


def rrules(text, genre="general"):
    return lint(text, genre=genre, profile=None, settings=CFG).findings


def rr(text, rule, **kw):
    return [f for f in rrules(text, **kw) if f.rule == rule]


@pytest.mark.parametrize(
    "text",
    [
        "We reused the 03-14 build for the test.",
        "Since 2026-12-11 the queue is empty.",
        "As agreed in the 06-02 meeting, the plan holds.",
    ],
)
def test_r1_date_as_name(text):
    assert rr(text, "R1")


@pytest.mark.parametrize(
    "text",
    [
        "The error fell to 10.12 bp.",
        "Runs took 3.25 s each.",
        "[^1]: Minutes of 2026-12-10 meeting, internal.",
        "Holdout days: 2023-10-04 (`D2`) and 2023-12-06.",
        "- 2026-12-15 00:28 (after the reset): the run resumed.",
    ],
)
def test_r1_numbers_and_footnotes(text):
    assert not rr(text, "R1")


def test_r2_backticked_english_words_read_fine():
    text = "Run `table` and `nbins` first. The table is ready and nbins is next."
    hits = [f.message.split("'")[1] for f in rr(text, "R2")]
    assert hits == ["nbins"]


def test_r2_identifiers_and_glossary():
    text = (
        "We call `train_loop` once. Then train_loop stops and run2 restarts it. "
        "The turbo variant wins. Errors are in basis points."
    )
    hits = {(f.message.split("'")[1], f.fix) for f in rr(text, "R2")}
    assert ("train_loop", None) in hits and ("run2", None) in hits
    assert ("turbo", "the fast build") in hits
    assert not any(h[0] == "basis" for h in hits)
    assert all(f.confidence < 0.8 for f in rr(text, "R2") if f.fix is not None)


def test_r3_first_undefined_use_only():
    text = (
        "The SLV model is calibrated. Later SLV runs are slower. The warm cache helps. "
        "The warm cache is the store of recent pages."
    )
    f = rr(text, "R3")
    assert [(x.message.split("'")[1], x.severity) for x in f] == [("SLV", "error"), ("warm cache", "warn")]


@pytest.mark.parametrize(
    "text",
    [
        "Stochastic local volatility (SLV) is calibrated. SLV runs are slow.",
        "Errors are in basis points (bp). The worst is 4 bp.",
        "The *warm cache* keeps recent pages. The warm cache helps.",
    ],
)
def test_r3_definitions(text):
    assert not rr(text, "R3")


@pytest.mark.parametrize(
    "text",
    [
        "TL;DR: it works.",
        "Claude reads CLAUDE.md first.",
        "An NVIDIA card with 8 GB runs it.",
        "It runs WhisperX large-v3 well.",
    ],
)
def test_reader_rules_skip_common_forms(text):
    assert not rr(text, "R3") and not rr(text, "R2")


def test_r3_symbol():
    assert rr("The model uses $m$ often. Here $m(t,s)=E[V]$ is the mean.", "R3")
    assert not rr("Let $m(t,s)=E[V]$. Then $m$ is small.", "R3")
    (f,) = rr("The model uses $q+m$ often.", "R3")
    assert (f.start, f.end) == (18, 19)  # the symbol, not the whole formula


def test_r2_defers_to_r3_on_the_same_word():
    from hpl import config

    cfg = config.normalise({"glossary": {"terms": ["p95"]}})
    found = lint("The p95 latency fell.", profile=None, settings=cfg).findings
    assert [f.rule for f in found if f.rule.startswith("R")] == ["R3"]


def test_r4_notation_and_reserved():
    text = "We fit $f(y,x)$ with $\\theta=(\\kappa,1)$. Here $\\theta$ are the model parameters."
    msgs = [f.message for f in rr(text, "R4")]
    assert any("f(x,y)" in m for m in msgs)
    assert sum("reserved" in m for m in msgs) == 2
    assert all(f.fix is None for f in rr(text, "R4"))
    assert not rr("We fit $f(x,y)$ and the network weights $\\theta$.", "R4")


def test_r5_bold_leads_and_e11_handoff():
    text = "**One run per page.** It works.\n\n- **The loop:** fetch, parse, store.\n\nA plain paragraph."
    fs = rrules(text)
    assert len([f for f in fs if f.rule == "R5"]) == 2
    assert not any(f.rule == "E11" for f in fs)
    assert not any(f.rule == "F12" for f in fs)


def test_report_genre_raises_r_rules():
    text = "**One run per page.** It works."
    assert {f.severity for f in rr(text, "R5")} == {"warn"}
    assert {f.severity for f in rr(text, "R5", genre="report")} == {"error"}


def test_r6_captions():
    dense = "Text.\n\n![Loss of $a$ over $b$ for $c$ and $d$ per run.](fig.png)\n"
    flow = "Text.\n\n![One training step: the loop feeds the network and trains it.](fig.png)\n"
    clear = "Text.\n\n![One training step, from input (top) to output (bottom).](fig.png)\n"
    assert rr(dense, "R6") and rr(flow, "R6") and not rr(clear, "R6")


def test_r7_templated_paragraphs():
    para = "The cache stores pages. It keeps them for a day. Old pages leave."
    text = "\n\n".join([para] * 6)
    assert rr(text, "R7")
    varied = (
        "Short one.\n\nThe cache stores pages and keeps them for a day, which is long. It is fine. "
        "Old pages leave. Then new ones come.\n\nWhy? Because.\n\nThe end is near now.\n\n"
        "Pages expire after a day and the store shrinks again over the night."
    )
    assert not rr(varied, "R7")


def test_prompt_reader_block():
    from hpl import prompt

    res = lint("The turbo path is on. It works.", profile=None, settings=CFG)  # R2 code name
    assert "reader who was not there" in prompt.build(res)
    assert "reader who was not there" not in prompt.build(lint("The tool works.", profile=None, settings=CFG))


def test_config_found_by_walking_up(tmp_path):
    from hpl import config

    (tmp_path / ".hpl.yaml").write_text("glossary:\n  terms: [warm cache]\n")
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    assert config.load(str(sub / "x.md")).terms == ("warm cache",)
    assert config.load("-").terms == ()
