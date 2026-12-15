"""Run every rule over a document."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import calibration, config, discourse, patterns, profiles, reader, syntax
from .document import Document
from .findings import Finding

SEV_ORDER = {"error": 0, "warn": 1, "info": 2}
# fixes that delete a whole sentence may contain entities; that is the point
SENTENCE_DELETES = {"C1", "C5", "D5", "F8"}


@dataclass
class Result:
    doc: Document
    findings: list[Finding]
    metrics: dict = field(default_factory=dict)
    profile: str | None = None
    detected: list[tuple[str, float]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for f in self.findings:
            c[f.severity] = c.get(f.severity, 0) + 1
        return c


def lint(text: str, genre: str = "general", profile: str | None = "auto", calibrate: bool = True,
         path: str | None = None, settings: dict | None = None) -> Result:
    """Lint `text`. `path` locates the project's .hpl.yaml; `settings` overrides it."""
    doc = Document.from_text(text, genre=genre)
    found: list[Finding] = []
    found += patterns.run(doc)
    found += syntax.run(doc)
    extra, metrics = discourse.run(doc, found)
    found += extra
    cfg = settings if settings is not None else config.load(path)
    r_found, r_metrics, leads = reader.run(doc, config.normalise(cfg) if settings is not None else cfg)
    metrics.update(r_metrics)
    # R5 owns bold lead-ins: the colon of "**The loop:** ..." is not a staged reveal
    found = [f for f in found if not (f.rule == "E11" and any(a <= f.start < b + 2 for a, b in leads))]
    found += r_found

    detected = []
    slug = None
    if profile and profiles.load_all():
        # Graphite profiles are topic-controlled long-form; DACTYL scores are on another scale
        detected = profiles.detect(doc, source="graphite")
        # auto picks a profile only when some tell matched; with no evidence, no profile
        slug = (detected[0][0] if detected and detected[0][1] > 0 else None) if profile == "auto" else profile
        found += profiles.run(doc, slug)
        if calibrate:
            # severity follows how much more the profile's model uses each rule than humans do
            found = calibration.weigh(found, slug)

    # quoted speech is source material: report nothing inside it
    found = [f for f in found if not doc.in_quote(f.start, f.end)]
    for f in found:
        if f.fix is not None and doc.is_protected(f.start, f.end) and f.rule not in SENTENCE_DELETES:
            f.suggestion = f.suggestion or f"would change protected text; suggested: {f.fix!r}"
            f.fix = None

    # a tell inside a span a rule already reports ("rather than" under C10) says nothing new
    ruled = [(f.start, f.end) for f in found if not f.rule.startswith("P:")]
    found = [f for f in found if not f.rule.startswith("P:")
             or not any(s < f.end and f.start < e for s, e in ruled)]
    found = _dedupe(found)
    found.sort(key=lambda f: (f.start, SEV_ORDER[f.severity], f.rule))
    return Result(doc, found, metrics, slug, detected)


def _dedupe(found: list[Finding]) -> list[Finding]:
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
