"""Apply deterministic fixes."""
from __future__ import annotations

import re

from .findings import Finding

SAFE_CONFIDENCE = 0.8


def apply(text: str, findings: list[Finding], min_conf: float = SAFE_CONFIDENCE) -> tuple[str, list[Finding]]:
    cands = [f for f in findings if f.fix is not None and f.confidence >= min_conf]
    # longest first at equal start, then skip anything overlapping an accepted fix
    cands.sort(key=lambda f: (f.start, -(f.end - f.start)))
    accepted: list[Finding] = []
    last_end = -1
    for f in cands:
        if f.start < last_end:
            continue
        accepted.append(f)
        last_end = f.end
    out = text
    for f in reversed(accepted):
        # tidy only a small window around each fix, never the whole text
        a, b = max(0, f.start - 3), min(len(out), f.end + 3)
        window = out[a:f.start] + f.fix + out[f.end:b]
        out = out[:a] + tidy(window) + out[b:]
    if accepted:
        out = _collapse_blank_lines(out, text)
    return out, accepted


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
