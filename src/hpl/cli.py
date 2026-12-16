"""hpl: a static linter and fixer for AI writing patterns."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

from . import calibration, fixer, profiles, prompt
from .config import ConfigError
from .findings import REGISTRY, Severity, rule_name
from .lint import CLOSE_PROFILE, GENRES, LintOptions, UnknownProfile, lint, parse_profile

COLORS = {Severity.ERROR: "\033[31m", Severity.WARN: "\033[33m", Severity.INFO: "\033[36m"}
RESET = "\033[0m"
EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2


class CliError(Exception):
    """A problem with the input or the command line; printed without a traceback, exit status 2."""


def _read(path: str) -> str:
    try:
        if path == "-":
            return sys.stdin.read()
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except UnicodeDecodeError as e:
        raise CliError(f"{path}: not UTF-8 text ({e.reason} at byte {e.start})") from None
    except OSError as e:
        raise CliError(f"{path}: {e.strerror}") from None


def _write_atomic(path: str, data: str) -> None:
    """Write to a temporary file next to `path`, then rename it over `path`."""
    target = Path(path)
    fd, tmp = tempfile.mkstemp(dir=target.parent or ".", prefix=f".{target.name}.", suffix=".hpl-tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(data)
        if target.exists():
            os.chmod(tmp, target.stat().st_mode & 0o7777)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _profile_arg(value: str):
    try:
        return parse_profile(value)
    except UnknownProfile as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _options(a) -> LintOptions:
    return LintOptions(genre=a.genre, profile=a.profile, calibrate=not a.no_calibrate, path=a.file)


def _common(p):
    p.add_argument("file", help="text or markdown file, or - for stdin")
    p.add_argument("--genre", default="general", choices=GENRES)
    p.add_argument("--profile", default="auto", type=_profile_arg, help="model profile slug, 'auto', or 'none'")
    p.add_argument(
        "--no-calibrate",
        action="store_true",
        help="keep rule severities as written instead of weighting them by the profile's calibration ratios",
    )


def cmd_lint(a) -> int:
    res = lint(_read(a.file), _options(a))
    floor = Severity(a.min_severity).rank
    fs = [f for f in res.findings if f.severity.rank <= floor]
    has_error = any(f.severity is Severity.ERROR for f in fs)
    if a.json:
        print(
            json.dumps(
                {
                    "profile": res.profile,
                    "also_profiles": res.also,
                    "detected": res.detected,
                    "metrics": res.metrics,
                    "findings": [
                        dict(
                            rule=str(f.rule),
                            name=rule_name(f.rule),
                            severity=f.severity.value,
                            line=res.doc.linecol(f.start)[0],
                            col=res.doc.linecol(f.start)[1],
                            start=f.start,
                            end=f.end,
                            text=res.doc.text[f.start : f.end],
                            message=f.message,
                            fix=f.fix,
                            confidence=f.confidence,
                            suggestion=f.suggestion,
                        )
                        for f in fs
                    ],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return EXIT_FINDINGS if has_error else EXIT_OK
    color = sys.stdout.isatty() and not a.no_color
    for f in fs:
        ln, col = res.doc.linecol(f.start)
        ex = res.doc.text[f.start : f.end].replace("\n", " ")
        ex = ex if len(ex) <= 90 else ex[:87] + "..."
        sev = f"{COLORS[f.severity]}{f.severity:5}{RESET}" if color else f"{f.severity:5}"
        line = f"{a.file}:{ln}:{col}  {sev}  {f.rule:<6} {rule_name(f.rule)}: {f.message}  «{ex}»"
        if f.fix is not None:
            mark = "fix" if f.confidence >= fixer.SAFE_CONFIDENCE else "fix?"
            line += f"  [{mark}: {f.fix!r}]"
        elif f.suggestion:
            line += f"  → {f.suggestion}"
        print(line)
    c = Counter(f.severity.value for f in fs)
    by_rule = Counter(f.rule.base for f in fs)
    print()
    print(
        f"{len(fs)} findings: {c.get('error', 0)} error, {c.get('warn', 0)} warn, {c.get('info', 0)} info; "
        f"{sum(1 for f in fs if f.fix is not None and f.confidence >= fixer.SAFE_CONFIDENCE)} safe fixes"
    )
    print("by rule: " + ", ".join(f"{r} {n}" for r, n in by_rule.most_common()))
    if res.detected:
        print(
            "closest model profiles: "
            + ", ".join(f"{s} ({v:.1f})" for s, v in res.detected)
            + f"; using {res.profile or 'none (no model tells found)'}"
            + "".join(f", with the tells of {s} (score within {1 - CLOSE_PROFILE:.0%})" for s in res.also)
        )
    ev = _evidence(res.profile, by_rule)
    if ev:
        print("rules that separate this profile from human text (calibration ratio): " + ev)
    if res.metrics:
        print("metrics: " + ", ".join(f"{k}={v}" for k, v in res.metrics.items()))
    return EXIT_FINDINGS if has_error else EXIT_OK


def _evidence(profile, by_rule) -> str:
    """Firing rules ranked by how much more the profile's model uses them than humans."""
    ratios = calibration.ratios(profile)
    # reader rules are not AI tells: their ratios are recorded but never count as evidence
    items = sorted(
        ((r, ratios[r]) for r in by_rule if ratios.get(r, 0) >= 2 and REGISTRY[r].calibrated),
        key=lambda x: -x[1],
    )
    return ", ".join(f"{r} {v:.0f}x" for r, v in items[:8])


def cmd_fix(a) -> int:
    """Exit status 1 when error-level findings remain after the fixes, as with `lint`."""
    if a.in_place and a.file == "-":
        raise CliError("-i needs a file; with stdin, the fixed text goes to stdout or to -o")
    if a.in_place and a.output:
        raise CliError("use -i or -o, not both")
    text = _read(a.file)
    res = lint(text, _options(a))
    try:
        new, applied = fixer.apply(text, res.findings, 0.0 if a.all else fixer.SAFE_CONFIDENCE, doc=res.doc)
    except fixer.FixInvariantError as e:
        raise CliError(f"{a.file}: {e}") from None
    if a.diff:
        sys.stdout.writelines(
            difflib.unified_diff(text.splitlines(True), new.splitlines(True), a.file, a.file + " (fixed)")
        )
    elif a.output:
        _write_atomic(a.output, new)
    elif a.in_place:
        if new != text:
            _write_atomic(a.file, new)
    else:
        sys.stdout.write(new)
    print(
        f"applied {len(applied)} fixes: "
        + ", ".join(f"{r} {n}" for r, n in Counter(f.rule for f in applied).most_common()),
        file=sys.stderr,
    )
    done = {id(f) for f in applied}
    remaining = [f for f in res.findings if f.severity is Severity.ERROR and id(f) not in done]
    if remaining:
        print(f"{len(remaining)} error-level findings left; run `hpl lint` or `hpl prompt` for them", file=sys.stderr)
    return EXIT_FINDINGS if remaining else EXIT_OK


def cmd_prompt(a) -> int:
    text = _read(a.file)
    opts = _options(a)
    if a.fix_first:
        # the fixes move every offset, so the fixed text is linted again
        res0 = lint(text, opts)
        try:
            text, _ = fixer.apply(text, res0.findings, doc=res0.doc)
        except fixer.FixInvariantError as e:
            raise CliError(f"{a.file}: {e}") from None
    print(prompt.build(lint(text, opts), strict=a.strict))
    return EXIT_OK


def cmd_detect(a) -> int:
    from .document import Document

    doc = Document.from_text(_read(a.file))
    for slug, s in profiles.detect(doc, top=len(profiles.load_all())):
        print(f"{s:8.2f}  {slug:32} {profiles.load_all()[slug]['source_short']}")
    print(
        "\nScores are log-ratio tell density per 1,000 words; profiles from different corpora are only roughly comparable."
    )
    return EXIT_OK


def cmd_rules(a) -> int:
    for r, spec in REGISTRY.items():
        print(f"{r:<5} {spec.name:<28} {spec.advice}")
    return EXIT_OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hpl", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("lint", help="report findings")
    _common(p)
    p.add_argument("--json", action="store_true")
    p.add_argument("--min-severity", default="info", choices=[s.value for s in Severity])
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
    p.add_argument(
        "--strict",
        action="store_true",
        help="edit the flagged passages only, with no paragraph pass for the habits the linter cannot see",
    )
    p.set_defaults(fn=cmd_prompt)

    p = sub.add_parser("detect", help="rank model profiles by tell density")
    p.add_argument("file")
    p.set_defaults(fn=cmd_detect)

    p = sub.add_parser("rules", help="list rules")
    p.set_defaults(fn=cmd_rules)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (CliError, ConfigError) as e:
        print(f"hpl: {e}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
