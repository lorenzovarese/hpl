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
      allow: ['[A-GPR]\d{1,2}', spaCy]   # R2: words that look like code but are fine in prose
    notation:                           # R4, checked inside $...$ only
      - forbid: 'T\(n,\s*k\)'
        use: 'T(k,n)'
    reserved:                           # R4
      - symbol: '\lambda'
        means: the arrival rate
        conflicts: ['\\lambda\s*=\s*\(']

The file is validated when it is loaded: a wrong shape or an invalid regex
raises ConfigError naming the file and the key. The search walks up from the
input file and stops at the repository root (a directory holding .git). It
never reads a .hpl.yaml in the home directory or above it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

NAME = ".hpl.yaml"


class ConfigError(ValueError):
    """A .hpl.yaml that cannot be used; the message names the file and the key."""


@dataclass(frozen=True)
class CodeName:
    replace: str | None = None
    except_: tuple[re.Pattern, ...] = ()


@dataclass(frozen=True)
class NotationRule:
    forbid: re.Pattern
    use: str


@dataclass(frozen=True)
class ReservedSymbol:
    symbol: str
    means: str
    conflicts: tuple[re.Pattern, ...] = ()


@dataclass(frozen=True)
class Settings:
    code_names: dict[str, CodeName] = field(default_factory=dict)
    terms: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    known_acronyms: tuple[str, ...] = ()
    allow: tuple[re.Pattern, ...] = ()  # R2 never flags a word one of these matches in full
    notation: tuple[NotationRule, ...] = ()
    reserved: tuple[ReservedSymbol, ...] = ()
    source: Path | None = None


EMPTY = Settings()


def find(path: str | None) -> Path | None:
    """The nearest .hpl.yaml above `path`, up to the repository root and below the home directory."""
    if not path or path == "-":
        return None
    home = Path.home().resolve()
    d = Path(path).resolve().parent
    for p in (d, *d.parents):
        if p == home or p in home.parents:
            return None
        if (p / NAME).is_file():
            return p / NAME
        if (p / ".git").exists():
            return None
    return None


def load(path: str | None) -> Settings:
    """Settings for the file at `path`; EMPTY when there is no .hpl.yaml."""
    f = find(path)
    if f is None:
        return EMPTY
    try:
        raw = yaml.safe_load(f.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"{f}: not valid YAML: {e}") from None
    return normalise(raw or {}, f)


# ------------------------------------------------------------------ validation
def _where(src: Path | None) -> str:
    return str(src) if src else "settings"


def _expect(v, typ, key: str, src: Path | None):
    if not isinstance(v, typ):
        names = typ.__name__ if isinstance(typ, type) else " or ".join(t.__name__ for t in typ)
        raise ConfigError(f"{_where(src)}: {key} must be a {names}, got {type(v).__name__}")
    return v


def _rx(v, key: str, src: Path | None) -> re.Pattern:
    _expect(v, str, key, src)
    try:
        return re.compile(v)
    except re.error as e:
        raise ConfigError(f"{_where(src)}: {key}: invalid regex {v!r}: {e}") from None


def _strings(v, key: str, src: Path | None) -> tuple[str, ...]:
    items = _expect(v or [], list, key, src)
    return tuple(str(_expect(x, (str, int, float), f"{key}[{i}]", src)) for i, x in enumerate(items))


def normalise(raw: dict | Settings, src: Path | None = None) -> Settings:
    """Validate a parsed .hpl.yaml (or an equivalent dict) and compile its regexes."""
    if isinstance(raw, Settings):
        return raw
    raw = _expect(raw, dict, "the top level", src)
    g = _expect(raw.get("glossary") or {}, dict, "glossary", src)

    names = {}
    for name, v in _expect(g.get("code_names") or {}, dict, "glossary.code_names", src).items():
        key = f"glossary.code_names.{name}"
        if isinstance(v, dict):
            unknown = set(v) - {"replace", "except"}
            if unknown:
                raise ConfigError(f"{_where(src)}: {key}: unknown keys {sorted(unknown)}")
            rep = v.get("replace")
            exc = _expect(v.get("except") or [], list, f"{key}.except", src)
            names[str(name)] = CodeName(
                None if rep is None else str(_expect(rep, str, f"{key}.replace", src)),
                tuple(re.compile(_rx(x, f"{key}.except[{i}]", src).pattern, re.I) for i, x in enumerate(exc)),
            )
        else:
            names[str(name)] = CodeName(None if v is None else str(_expect(v, str, key, src)))

    notation = []
    for i, r in enumerate(_expect(raw.get("notation") or [], list, "notation", src)):
        r = _expect(r, dict, f"notation[{i}]", src)
        if "forbid" not in r or "use" not in r:
            raise ConfigError(f"{_where(src)}: notation[{i}] needs both 'forbid' and 'use'")
        notation.append(
            NotationRule(
                _rx(r["forbid"], f"notation[{i}].forbid", src), str(_expect(r["use"], str, f"notation[{i}].use", src))
            )
        )

    reserved = []
    for i, r in enumerate(_expect(raw.get("reserved") or [], list, "reserved", src)):
        r = _expect(r, dict, f"reserved[{i}]", src)
        if "symbol" not in r or "means" not in r:
            raise ConfigError(f"{_where(src)}: reserved[{i}] needs both 'symbol' and 'means'")
        conflicts = _expect(r.get("conflicts") or [], list, f"reserved[{i}].conflicts", src)
        reserved.append(
            ReservedSymbol(
                str(_expect(r["symbol"], str, f"reserved[{i}].symbol", src)),
                str(_expect(r["means"], str, f"reserved[{i}].means", src)),
                tuple(_rx(c, f"reserved[{i}].conflicts[{k}]", src) for k, c in enumerate(conflicts)),
            )
        )

    return Settings(
        code_names=names,
        terms=_strings(g.get("terms"), "glossary.terms", src),
        symbols=_strings(g.get("symbols"), "glossary.symbols", src),
        known_acronyms=_strings(g.get("known_acronyms"), "glossary.known_acronyms", src),
        allow=tuple(
            _rx(x, f"glossary.allow[{i}]", src) for i, x in enumerate(_strings(g.get("allow"), "glossary.allow", src))
        ),
        notation=tuple(notation),
        reserved=tuple(reserved),
        source=src,
    )
