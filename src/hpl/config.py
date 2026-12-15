r"""Per-project settings from .hpl.yaml, found by walking up from the input file.

Example (see examples/report/.hpl.yaml):

    glossary:
      code_names:                       # R2: identifiers that leak into prose
        fastpath: the cached renderer   # offered as a low-confidence fix
        nbins: null                     # flag only, no replacement
        warm: {replace: null, except: ['warm (?:up|start)']}
      terms: [p95, cold start, warm pool]   # R3: need a definition before first use
      symbols: [k]                      # R3: math symbols that need a definition
      known_acronyms: [CDN]             # R3: never flagged
    notation:                           # R4, checked inside $...$ only
      - forbid: 'T\(n,\s*k\)'
        use: 'T(k,n)'
    reserved:                           # R4
      - symbol: '\lambda'
        means: the arrival rate
        conflicts: ['\\lambda\s*=\s*\(']
"""
from __future__ import annotations

from pathlib import Path

import yaml

NAME = ".hpl.yaml"
EMPTY = {"glossary": {"code_names": {}, "terms": [], "symbols": [], "known_acronyms": []},
         "notation": [], "reserved": []}


def find(path: str | None) -> Path | None:
    if not path or path == "-":
        return None
    d = Path(path).resolve().parent
    for p in (d, *d.parents):
        if (p / NAME).is_file():
            return p / NAME
    return None


def load(path: str | None) -> dict:
    """Settings for the file at `path`, with every key present."""
    f = find(path)
    raw = yaml.safe_load(f.read_text()) if f else {}
    return normalise(raw or {})


def normalise(raw: dict) -> dict:
    g = raw.get("glossary") or {}
    names = {}
    for name, v in (g.get("code_names") or {}).items():
        if isinstance(v, dict):
            names[name] = {"replace": v.get("replace"), "except": list(v.get("except") or [])}
        else:
            names[name] = {"replace": v, "except": []}
    return {
        "glossary": {"code_names": names,
                     "terms": list(g.get("terms") or []),
                     "symbols": list(g.get("symbols") or []),
                     "known_acronyms": list(g.get("known_acronyms") or [])},
        "notation": list(raw.get("notation") or []),
        "reserved": list(raw.get("reserved") or []),
    }
