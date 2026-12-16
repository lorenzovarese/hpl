"""Apply deterministic fixes."""
from __future__ import annotations

import bisect
import re
from collections import Counter

from .findings import Finding

SAFE_CONFIDENCE = 0.8
TIDY_REACH = 3      # characters on each side of a fix that tidy() may touch


class FixInvariantError(RuntimeError):
    """Applying the fixes would change protected text that no fix was allowed to touch."""


def apply(text: str, findings: list[Finding], min_conf: float = SAFE_CONFIDENCE,
          doc=None) -> tuple[str, list[Finding]]:
    """Apply every fix with confidence >= min_conf that does not overlap an earlier one.

    With `doc` (the Document the findings came from), tidying never reaches into
    protected text, and the result is checked: every protected span outside the
    accepted fixes must survive, or FixInvariantError is raised and nothing is returned.
    """
    cands = [f for f in findings if f.fix is not None and f.confidence >= min_conf]
    # longest first at equal start, then skip anything overlapping an accepted fix
    cands.sort(key=lambda f: (f.start, -(f.end - f.start), f.rule))
    accepted: list[Finding] = []
    last_end = -1
    for f in cands:
        if f.start < last_end:
            continue
        accepted.append(f)
        last_end = f.end
    protected = doc.protected if doc is not None else []
    out = text
    for f in reversed(accepted):
        # tidy only a small window around each fix, never the whole text, and never protected text
        a, b = _window(protected, f.start, f.end, len(out))
        window = out[a:f.start] + f.fix + out[f.end:b]
        out = out[:a] + tidy(window) + out[b:]
    if accepted:
        out = _collapse_blank_lines(out, text)
        if doc is not None:
            _check_protected(text, out, protected, accepted)
            # no fix may touch an HTML tag, so every tag must survive
            _check_protected(text, out, doc.html, [])
    return out, accepted


def _window(protected: list[tuple[int, int]], start: int, end: int, n: int) -> tuple[int, int]:
    """[a, b) around the fix [start, end) that tidy() may rewrite, stopping at protected spans."""
    a, b = max(0, start - TIDY_REACH), min(n, end + TIDY_REACH)
    lo = max(0, bisect.bisect_left(protected, (a, -1)) - 1)
    hi = bisect.bisect_left(protected, (start, -1))
    for s, e in protected[lo:hi]:
        if a < e <= start:
            a = e
    j = bisect.bisect_left(protected, (end, -1))
    if j < len(protected) and protected[j][0] < b:
        b = protected[j][0]
    return a, b


def _check_protected(old: str, new: str, protected, accepted: list[Finding]) -> None:
    fixed = [(f.start, f.end) for f in accepted]
    kept = Counter(old[s:e] for s, e in protected
                   if not any(a < e and s < b for a, b in fixed) and old[s:e].strip())
    for span, n in kept.items():
        if new.count(span) < n:
            raise FixInvariantError(f"a fix changed protected text {span[:60]!r}; no fix was applied")


def _collapse_blank_lines(new: str, old: str) -> str:
    """Deleting a whole paragraph leaves extra blank lines; squeeze them back
    to the longest run the original had (outside fenced code)."""
    longest = max((len(m.group(0)) for m in re.finditer(r"\n{2,}", old)), default=2)
    out, in_code, blank = [], False, 0
    for ln in new.split("\n"):
        if re.match(r"\s*(```|~~~)", ln):
            in_code = not in_code
        if not in_code and not ln.strip():
            blank += 1
            if blank >= longest:
                continue
        else:
            blank = 0
        out.append(ln)
    while out and not out[0].strip():
        out.pop(0)
    return "\n".join(out)


def tidy(text: str) -> str:
    lines = []
    for ln in text.split("\n"):
        lead = len(ln) - len(ln.lstrip(" "))
        body = ln[lead:]
        body = re.sub(r"(?<=\S) {2,}", " ", body)
        body = re.sub(r" +([,.;:!?)])", r"\1", body)
        body = re.sub(r"\( +", "(", body)
        body = re.sub(r",\s*,", ",", body)
        body = re.sub(r",\s*\.", ".", body)
        body = re.sub(r"(?<!\.)\.\s+\.(?!\.)", ".", body)
        lines.append(ln[:lead] + body)
    return "\n".join(lines)
