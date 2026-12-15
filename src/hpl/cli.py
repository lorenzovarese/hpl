"""hpl: a static linter and fixer for AI writing patterns."""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from collections import Counter

from . import calibration, fixer, profiles, prompt
from .findings import RULES, rule_name
from .lint import SEV_ORDER, lint

COLORS = {"error": "\033[31m", "warn": "\033[33m", "info": "\033[36m"}
RESET = "\033[0m"


def _read(path: str) -> str:
    return sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()


def _common(p):
    p.add_argument("file", help="text or markdown file, or - for stdin")
    p.add_argument("--genre", default="general", choices=["general", "fiction", "product", "academic", "resume", "report"])
    p.add_argument("--profile", default="auto", help="model profile slug, 'auto', or 'none'")
    p.add_argument("--no-calibrate", action="store_true",
                   help="keep rule severities as written instead of weighting them by the profile's calibration ratios")


def cmd_lint(a) -> int:
    res = lint(_read(a.file), a.genre, None if a.profile == "none" else a.profile, not a.no_calibrate, a.file)
    fs = [f for f in res.findings if SEV_ORDER[f.severity] <= SEV_ORDER[a.min_severity]]
    if a.json:
        print(json.dumps({
            "profile": res.profile, "detected": res.detected, "metrics": res.metrics,
            "findings": [dict(rule=f.rule, name=rule_name(f.rule), severity=f.severity,
                              line=res.doc.linecol(f.start)[0], col=res.doc.linecol(f.start)[1],
                              start=f.start, end=f.end, text=res.doc.text[f.start:f.end],
                              message=f.message, fix=f.fix, confidence=f.confidence,
                              suggestion=f.suggestion) for f in fs]}, indent=2, ensure_ascii=False))
        return 1 if any(f.severity == "error" for f in fs) else 0
    color = sys.stdout.isatty() and not a.no_color
    for f in fs:
        ln, col = res.doc.linecol(f.start)
        ex = res.doc.text[f.start:f.end].replace("\n", " ")
        ex = ex if len(ex) <= 90 else ex[:87] + "..."
        sev = f"{COLORS[f.severity]}{f.severity:5}{RESET}" if color else f"{f.severity:5}"
        line = f"{a.file}:{ln}:{col}  {sev}  {f.rule:<6} {rule_name(f.rule)}: {f.message}  «{ex}»"
        if f.fix is not None:
            mark = "fix" if f.confidence >= fixer.SAFE_CONFIDENCE else "fix?"
            line += f"  [{mark}: {f.fix!r}]"
        elif f.suggestion:
            line += f"  → {f.suggestion}"
        print(line)
    c = Counter(f.severity for f in fs)
    by_rule = Counter(f.rule.split(":")[0] for f in fs)
    print()
    print(f"{len(fs)} findings: {c.get('error', 0)} error, {c.get('warn', 0)} warn, {c.get('info', 0)} info; "
          f"{sum(1 for f in fs if f.fix is not None and f.confidence >= fixer.SAFE_CONFIDENCE)} safe fixes")
    print("by rule: " + ", ".join(f"{r} {n}" for r, n in by_rule.most_common()))
    if res.detected:
        print("closest model profiles: " + ", ".join(f"{s} ({v:.1f})" for s, v in res.detected)
              + f"; using {res.profile or 'none (no model tells found)'}")
    ev = _evidence(res.profile, by_rule)
    if ev:
        print("rules that separate this profile from human text (calibration ratio): " + ev)
    if res.metrics:
        print("metrics: " + ", ".join(f"{k}={v}" for k, v in res.metrics.items()))
    return 1 if c.get("error") else 0


def _evidence(profile, by_rule) -> str:
    """Firing rules ranked by how much more the profile's model uses them than humans."""
    ratios = calibration.ratios(profile)
    items = sorted(((r, ratios[r]) for r in by_rule if ratios.get(r, 0) >= 2), key=lambda x: -x[1])
    return ", ".join(f"{r} {v:.0f}x" for r, v in items[:8])


def cmd_fix(a) -> int:
    text = _read(a.file)
    res = lint(text, a.genre, None if a.profile == "none" else a.profile, not a.no_calibrate, a.file)
    new, applied = fixer.apply(text, res.findings, 0.0 if a.all else fixer.SAFE_CONFIDENCE)
    if a.diff:
        sys.stdout.writelines(difflib.unified_diff(text.splitlines(True), new.splitlines(True), a.file, a.file + " (fixed)"))
    elif a.output:
        open(a.output, "w", encoding="utf-8").write(new)
    elif a.in_place and a.file != "-":
        open(a.file, "w", encoding="utf-8").write(new)
    else:
        sys.stdout.write(new)
    print(f"applied {len(applied)} fixes: " + ", ".join(f"{r} {n}" for r, n in Counter(f.rule for f in applied).most_common()),
          file=sys.stderr)
    return 0


def cmd_prompt(a) -> int:
    text = _read(a.file)
    if a.fix_first:
        res0 = lint(text, a.genre, None if a.profile == "none" else a.profile, not a.no_calibrate, a.file)
        text, _ = fixer.apply(text, res0.findings)
    res = lint(text, a.genre, None if a.profile == "none" else a.profile, not a.no_calibrate, a.file)
    print(prompt.build(res))
    return 0


def cmd_detect(a) -> int:
    from .document import Document
    doc = Document.from_text(_read(a.file))
    for slug, s in profiles.detect(doc, top=len(profiles.load_all())):
        print(f"{s:8.2f}  {slug:32} {profiles.load_all()[slug]['source_short']}")
    print("\nScores are log-ratio tell density per 1,000 words; profiles from different corpora are only roughly comparable.")
    return 0


def cmd_rules(a) -> int:
    for r, (name, advice) in RULES.items():
        print(f"{r:<5} {name:<28} {advice}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hpl", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("lint", help="report findings")
    _common(p)
    p.add_argument("--json", action="store_true")
    p.add_argument("--min-severity", default="info", choices=["error", "warn", "info"])
    p.add_argument("--no-color", action="store_true")
    p.set_defaults(fn=cmd_lint)

    p = sub.add_parser("fix", help="apply deterministic fixes")
    _common(p)
    p.add_argument("--all", action="store_true", help="also apply low-confidence fixes")
    p.add_argument("--diff", action="store_true")
    p.add_argument("-o", "--output")
    p.add_argument("-i", "--in-place", action="store_true")
    p.set_defaults(fn=cmd_fix)

    p = sub.add_parser("prompt", help="build a trimmed LLM prompt for what the linter could not fix")
    _common(p)
    p.add_argument("--fix-first", action="store_true", help="apply safe fixes before building the prompt")
    p.set_defaults(fn=cmd_prompt)

    p = sub.add_parser("detect", help="rank model profiles by tell density")
    p.add_argument("file")
    p.set_defaults(fn=cmd_detect)

    p = sub.add_parser("rules", help="list rules")
    p.set_defaults(fn=cmd_rules)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
