"""Per-rule precision on hand-labelled findings.

data/labels/precision.jsonl holds findings sampled from 400 Graphite topics
(human and Claude Opus 5.5 articles, up to four of each per sentence-level
rule), each labelled tp (an instance of the pattern the rule describes) or fp
(a misfire: literal sense, term of art, table debris, wrong parse). The labels
store the article URL and the sentence offsets only; the sentence is read back
from data/raw, since Graphite's texts belong to their publishers.

For each label the article is linted again, so the table shows both the
precision of the rules when the sample was drawn and what the current code
still flags: a fp that no longer fires is a fixed misfire, a tp that no
longer fires is lost recall.

Usage: python -I scripts/precision.py data/raw
"""
from __future__ import annotations

import functools
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from hpl.lint import lint

LABELS = Path(__file__).resolve().parents[1] / "data/labels/precision.jsonl"


@functools.lru_cache(maxsize=None)
def _findings(text):
    return lint(text, profile=None).findings


def main(raw: Path):
    labels = [json.loads(line) for line in LABELS.open()]
    urls = {x["url"] for x in labels}
    arts = {}
    for line in gzip.open(raw / "graphite/opus55/ai_tells_articles.jsonl.gz", "rt"):
        r = json.loads(line)
        if r["url"] in urls:
            arts[r["url"]] = r
    n = defaultdict(Counter)
    for x in labels:
        text = arts[x["url"]][x["corpus"]][:12000]
        fires = any(f.rule == x["rule"] and f.start < x["end"] and x["start"] < f.end
                    for f in _findings(text))
        n[x["rule"]][x["label"]] += 1
        n[x["rule"]][x["label"] + ("_fires" if fires else "_gone")] += 1
    print(f"{'rule':5} {'tp':>3} {'fp':>3} {'precision':>9}   now: {'tp kept':>7} {'fp left':>7} {'precision':>9}")
    T = Counter()
    for r in sorted(n, key=lambda r: (r[0], int(r[1:]))):
        c = n[r]
        T.update(c)
        p0 = c["tp"] / (c["tp"] + c["fp"])
        kept, left = c["tp_fires"], c["fp_fires"]
        p1 = f"{kept / (kept + left):9.0%}" if kept + left else f"{'-':>9}"
        print(f"{r:5} {c['tp']:3} {c['fp']:3} {p0:9.0%}        {kept:7} {left:7} {p1}")
    print(f"{'ALL':5} {T['tp']:3} {T['fp']:3} {T['tp'] / (T['tp'] + T['fp']):9.0%}        "
          f"{T['tp_fires']:7} {T['fp_fires']:7} {T['tp_fires'] / (T['tp_fires'] + T['fp_fires']):9.0%}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data/raw"))
