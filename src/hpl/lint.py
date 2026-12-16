"""Run every rule over a document.

lint() collects the findings of every rule family, then passes them through
STAGES, an ordered list of pure transforms. A stage never changes a Finding: it
returns new ones (dataclasses.replace). How rules interact (which gives way to
which, which may delete protected text, what calibration and genres do) is
read from each rule's RuleSpec in findings.py, so no stage names a rule.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum

from . import calibration, config, discourse, patterns, profiles, reader, syntax
from .config import Settings
from .document import Document
from .findings import Finding, Severity

GENRES = ("general", "fiction", "product", "academic", "resume", "report")
# auto mode also reports the tells of a runner-up profile scoring within this share of the top one,
# so fixing one profile's tells does not just hand the text to the next profile
CLOSE_PROFILE = 0.8
SEV_ORDER = {s.value: s.rank for s in Severity}


class ProfileMode(Enum):
    AUTO = "auto"  # pick the closest profile, or none when no tell matched
    NONE = "none"  # no model profile, no calibration


Profile = ProfileMode | str


class UnknownProfile(ValueError):
    pass


def parse_profile(value: Profile | None) -> Profile:
    """'auto', 'none', None (same as 'none') or a slug from profiles.load_all()."""
    if value is None:
        return ProfileMode.NONE
    if isinstance(value, ProfileMode):
        return value
    if value in ("auto", "none"):
        return ProfileMode(value)
    known = profiles.load_all()
    if value not in known:
        raise UnknownProfile(f"unknown profile {value!r}; known: auto, none, {', '.join(sorted(known))}")
    return value


@dataclass(frozen=True)
class LintOptions:
    genre: str = "general"
    profile: Profile = ProfileMode.AUTO
    calibrate: bool = True
    path: str | None = None  # locates the project's .hpl.yaml
    settings: Settings | dict | None = None  # overrides the .hpl.yaml

    def __post_init__(self):
        if self.genre not in GENRES:
            raise ValueError(f"unknown genre {self.genre!r}; known: {', '.join(GENRES)}")
        object.__setattr__(self, "profile", parse_profile(self.profile))
        if self.settings is not None:
            object.__setattr__(self, "settings", config.normalise(self.settings))


@dataclass
class Result:
    doc: Document
    findings: list[Finding]
    metrics: dict = field(default_factory=dict)
    profile: str | None = None
    detected: list[tuple[str, float]] = field(default_factory=list)
    also: list[str] = field(default_factory=list)  # runner-up profiles whose tells are reported too

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for f in self.findings:
            c[f.severity.value] = c.get(f.severity.value, 0) + 1
        return c


@dataclass(frozen=True)
class Context:
    doc: Document
    options: LintOptions
    profile: str | None  # the profile in use, after auto-detection


Stage = Callable[[list[Finding], Context], list[Finding]]


def lint(text: str, options: LintOptions | None = None, /, **overrides) -> Result:
    """Lint `text`. Pass a LintOptions, or its fields as keywords (genre=, profile=, calibrate=,
    path=, settings=); keywords override the fields of `options`."""
    if options is not None and not isinstance(options, LintOptions):
        raise TypeError("lint(text, options): options must be a LintOptions; pass other settings as keywords")
    opts = replace(options or LintOptions(), **overrides) if overrides else (options or LintOptions())

    doc = Document.from_text(text, genre=opts.genre)
    found = patterns.run(doc) + syntax.run(doc)
    found, metrics = discourse.run(doc, found)
    cfg = opts.settings if opts.settings is not None else config.load(opts.path)
    r_found, r_metrics = reader.run(doc, cfg)
    metrics.update(r_metrics)
    found += r_found

    detected: list[tuple[str, float]] = []
    slug = None
    also: list[str] = []
    if opts.profile is not ProfileMode.NONE and profiles.load_all():
        # Graphite profiles are topic-controlled long-form; DACTYL scores are on another scale
        detected = profiles.detect(doc, source="graphite")
        if opts.profile is ProfileMode.AUTO:
            # auto picks a profile only when some tell matched; with no evidence, no profile
            slug = detected[0][0] if detected and detected[0][1] > 0 else None
            if slug is not None:
                also = [s for s, v in detected[1:2] if v > 0 and v >= CLOSE_PROFILE * detected[0][1]]
        else:
            slug = opts.profile
        tells = profiles.run(doc, slug)
        for other in also:
            # one finding per span: the top profile's tell wins where both flag the same words
            tells += [
                f for f in profiles.run(doc, other) if not any(f.start < g.end and g.start < f.end for g in tells)
            ]
        found += tells

    ctx = Context(doc, opts, slug)
    for stage in STAGES:
        found = stage(found, ctx)
    return Result(doc, found, metrics, slug, detected, also)


# ------------------------------------------------------------------ stages
def raise_for_genre(found: list[Finding], ctx: Context) -> list[Finding]:
    g = ctx.options.genre
    return [replace(f, severity=f.severity.raise_()) if g in f.spec.genre_raise else f for f in found]


def calibrate(found: list[Finding], ctx: Context) -> list[Finding]:
    """Severity follows how much more the profile's model uses each rule than humans do."""
    if not ctx.options.calibrate or ctx.profile is None:
        return found
    return calibration.weigh(found, ctx.profile)


def drop_quoted(found: list[Finding], ctx: Context) -> list[Finding]:
    """Quoted speech is source material: report nothing inside it."""
    return [f for f in found if not ctx.doc.in_quote(f.start, f.end)]


def demote_protected_fixes(found: list[Finding], ctx: Context) -> list[Finding]:
    """A fix that would change protected text (entities, code, URLs, HTML) becomes a suggestion.

    Rules whose spec allows it may delete protected spans, but only whole ones, and never HTML tags.
    """
    doc = ctx.doc
    out = []
    for f in found:
        if f.fix is None:
            unsafe = False
        elif f.spec.may_touch_protected:
            unsafe = doc.cuts_protected(f.start, f.end) or doc.touches_html(f.start, f.end)
        else:
            unsafe = doc.is_protected(f.start, f.end)
        if unsafe:
            f = replace(f, fix=None, suggestion=f.suggestion or f"would change protected text; suggested: {f.fix!r}")
        out.append(f)
    return out


def resolve_overlaps(found: list[Finding], ctx: Context) -> list[Finding]:
    """Drop findings that overlap a finding of a rule their spec yields to."""

    def yields(f: Finding) -> bool:
        spec = f.spec
        if not spec.yields_to:
            return False
        anyone = "*" in spec.yields_to
        return any(
            o.start < f.end and f.start < o.end + spec.yield_slack
            for o in found
            if o.rule.base != spec.id and (anyone or o.rule.base in spec.yields_to) and not o.spec.yields_to
        )

    return [f for f in found if not yields(f)]


def dedupe(found: list[Finding], ctx: Context | None = None) -> list[Finding]:
    """Drop exact duplicates and same-rule findings nested inside another."""
    found = sorted(found, key=lambda f: (f.rule, f.start, -(f.end - f.start)))
    out: list[Finding] = []
    for f in found:
        if out and out[-1].rule == f.rule and out[-1].start <= f.start and f.end <= out[-1].end:
            if out[-1].fix is None and f.fix is not None and (out[-1].start, out[-1].end) == (f.start, f.end):
                out[-1] = f
            continue
        out.append(f)
    return out


def order(found: list[Finding], ctx: Context) -> list[Finding]:
    return sorted(found, key=lambda f: (f.start, f.severity.rank, f.rule))


STAGES: tuple[Stage, ...] = (
    raise_for_genre,
    calibrate,
    drop_quoted,
    demote_protected_fixes,
    resolve_overlaps,
    dedupe,
    order,
)
