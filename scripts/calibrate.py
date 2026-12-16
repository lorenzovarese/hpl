"""Measure how often each rule fires per 1,000 words on human vs model text.

Uses Graphite's paired articles: the same topics written by humans and by each
model. Output: data/calibration.json and a table on stdout.

Usage: python -I scripts/calibrate.py data/raw 150
"""

from __future__ import annotations

import gzip
import json
import random
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

from hpl.lint import lint

CORPORA = [
    "human",
    "gpt41",
    "gpt5",
    "gpt-5-6-sol",
    "gpt-6-astra",
    "claude-opus-4-20250514",
    "claude-opus-4-6",
    "claude-opus-5",
    "claude-opus-5-5",
    "gemini-2-5-pro",
    "gemini-3-1-pro-preview",
]


def work(item):
    corpus, text = item
    try:
        res = lint(text[:20000], profile=None)
    except Exception as e:  # noqa: BLE001
        return corpus, 0, Counter(), str(e)
    return corpus, res.metrics.get("words", 0), Counter(f.rule for f in res.findings), None


def main(raw: Path, n: int):
    rows = []
    with gzip.open(raw / "graphite/opus55/ai_tells_articles.jsonl.gz", "rt") as f:
        for line in f:
            rows.append(json.loads(line))
    random.Random(7).shuffle(rows)
    rows = [r for r in rows if all(r.get(c) for c in CORPORA)][:n]
    items = [(c, r[c]) for r in rows for c in CORPORA]
    words = Counter()
    hits = defaultdict(Counter)
    docs_hit = defaultdict(Counter)
    errors = 0
    with Pool() as pool:
        for corpus, w, c, err in pool.imap_unordered(work, items, chunksize=4):
            if err:
                errors += 1
                continue
            words[corpus] += w
            hits[corpus].update(c)
            for r in c:
                docs_hit[corpus][r] += 1
    rules = sorted({r for c in hits.values() for r in c}, key=lambda r: (r[0], int(r[1:]) if r[1:].isdigit() else 0))
    out = {"n_topics": len(rows), "words": dict(words), "per1k": {}, "doc_rate": {}, "errors": errors}
    for c in CORPORA:
        out["per1k"][c] = {r: round(1000 * hits[c][r] / max(words[c], 1), 3) for r in rules}
        out["doc_rate"][c] = {r: round(docs_hit[c][r] / len(rows), 3) for r in rules}
    eps = 0.01
    out["ratio_vs_human"] = {
        c: {r: round((out["per1k"][c][r] + eps) / (out["per1k"]["human"][r] + eps), 2) for r in rules}
        for c in CORPORA
        if c != "human"
    }
    out["source"] = "Graphite AI Tells (2026) paired articles, CC BY 4.0; hits per 1,000 words"
    dest = Path(__file__).resolve().parents[1] / "src/hpl/data/calibration.json"
    dest.write_text(json.dumps(out, indent=1))
    short = {
        c: c.replace("claude-opus-", "op")
        .replace("-20250514", "")
        .replace("gemini-", "gem")
        .replace("-pro-preview", "")
        .replace("-pro", "")
        .replace("gpt-", "gpt")
        .replace("-sol", "")
        .replace("-astra", "")
        for c in CORPORA
    }
    print(f"{len(rows)} topics, {errors} errors; hits per 1k words")
    print("rule  " + " ".join(f"{short[c]:>8}" for c in CORPORA))
    for r in rules:
        print(f"{r:<5} " + " ".join(f"{out['per1k'][c][r]:8.3f}" for c in CORPORA))


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
