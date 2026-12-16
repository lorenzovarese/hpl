"""Model-attribution accuracy of the tell profiles.

DACTYL profiles were built from the test and validation splits, so this
samples the train split, which they never saw. Graphite profiles are only
scored for comparison (no held-out Graphite text exists).

Usage: python -I scripts/eval_detect.py data/raw 200
"""

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from hpl import profiles

WORD = re.compile(r"\b\w+\b")


def family(slug):
    for f in ("claude", "gpt", "gemini", "llama", "mistral", "deepseek"):
        if f in slug:
            return f
    return "?"


def main(raw, n):
    df = pd.read_parquet(Path(raw) / "dactyl/train.parquet", columns=["text", "model", "domain"])
    dactyl_only = {s: p for s, p in profiles.load_all().items() if s.endswith("-dactyl")}
    exact, fam, total = Counter(), Counter(), Counter()
    conf = defaultdict(Counter)
    for raw_model in df.model.unique():
        slug = re.sub(r"[^a-z0-9]+", "-", raw_model.lower()).strip("-") + "-dactyl"
        if slug not in dactyl_only:
            continue
        sample = df[df.model == raw_model].sample(n=min(n, (df.model == raw_model).sum()), random_state=1)
        for t in sample.text:
            w = len(WORD.findall(t))
            if w < 30:
                continue
            scores = sorted(((s, profiles.score(p, t, w)) for s, p in dactyl_only.items()), key=lambda x: -x[1])
            if scores[0][1] == 0:
                guess = "none"
            else:
                guess = scores[0][0]
            total[slug] += 1
            exact[slug] += guess == slug
            fam[slug] += family(guess) == family(slug)
            conf[slug][guess] += 1
    print(f"{'model':40} {'n':>4} {'exact':>6} {'family':>7}  most common guess")
    for s in sorted(total):
        g, c = conf[s].most_common(1)[0]
        print(f"{s:40} {total[s]:4} {exact[s] / total[s]:6.0%} {fam[s] / total[s]:7.0%}  {g} ({c})")
    T = sum(total.values())
    print(
        f"{'ALL':40} {T:4} {sum(exact.values()) / T:6.0%} {sum(fam.values()) / T:7.0%}   chance: {1 / len(total):.0%} exact"
    )


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
