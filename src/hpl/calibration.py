"""Per-profile severity weights from data/calibration.json.

calibration.json (scripts/calibrate.py) holds, for each Graphite model, how
often every rule fires per 1,000 words on its articles and on the human
articles about the same topics. A rule the model uses far more than humans is
strong evidence for that model; a rule it uses less than humans is not.

weigh() moves each finding's severity one step along that evidence:
  ratio >= UP     and enough hits: info -> warn
  ratio <= DOWN   and enough hits: error -> warn, warn -> info
Rules in WEAK are heuristics that only separate a few models from humans; at
ratio <= DOWN their info findings are dropped.
"""
from __future__ import annotations

import functools
import json
from importlib import resources

from .findings import Finding

UP = 5.0
DOWN = 0.67
MIN_HITS = 10           # model + human hits behind a ratio before it moves a severity
WEAK = {"E4", "B11"}
ALIASES = {"claude-opus-4": "claude-opus-4-20250514"}
_DOWN = {"error": "warn", "warn": "info", "info": "info"}


@functools.lru_cache(maxsize=1)
def load() -> dict | None:
    try:
        return json.loads(resources.files("hpl").joinpath("data/calibration.json").read_text())
    except FileNotFoundError:
        return None


def _key(profile: str | None) -> str | None:
    cal = load()
    if not profile or cal is None:
        return None
    key = ALIASES.get(profile, profile)
    return key if key in cal["ratio_vs_human"] else None


def ratios(profile: str | None) -> dict[str, float]:
    key = _key(profile)
    return load()["ratio_vs_human"][key] if key else {}


def hits(profile: str, rule: str) -> float:
    """Hits behind the model-vs-human ratio of a rule, both corpora together."""
    cal = load()
    key = _key(profile)
    if not key:
        return 0.0
    return sum(cal["per1k"][c].get(rule, 0) * cal["words"][c] / 1000 for c in (key, "human"))


def weigh(findings: list[Finding], profile: str | None) -> list[Finding]:
    rs = ratios(profile)
    if not rs:
        return findings
    out = []
    for f in findings:
        rule = f.rule.split(":")[0]
        r = None if rule.startswith("R") else rs.get(rule)      # reader rules are not AI tells
        if r is None or hits(profile, rule) < MIN_HITS:
            out.append(f)
            continue
        f.data["calibration_ratio"] = r
        if r >= UP and f.severity == "info":
            f.severity = "warn"
        elif r <= DOWN:
            if rule in WEAK and f.severity == "info":
                continue
            f.severity = _DOWN[f.severity]
        out.append(f)
    return out
