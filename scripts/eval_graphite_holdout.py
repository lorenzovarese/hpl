"""Out-of-sample attribution accuracy of the shipped Graphite profiles.

scripts/build_profiles.py builds the Graphite profiles from four topics in
five; this scores the articles of the held-out fifth, which the profiles
never saw.

Usage: python -I scripts/eval_graphite_holdout.py data/raw 500
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

from hpl import profiles

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_profiles import CAP, GRAPHITE_NAMES, graphite_rows, is_test_topic  # noqa: E402

MODELS = list(GRAPHITE_NAMES)
WORD = re.compile(r"\b\w+\b")


def _attribute(item):
    model, text = item
    text = text[:CAP]
    w = len(WORD.findall(text))
    ps = {s: p for s, p in profiles.load_all().items() if p["source"] == "graphite"}
    scores = sorted(((s, profiles.score(p, text, w)) for s, p in ps.items()), key=lambda x: -x[1])
    return model, scores[0][0] if scores[0][1] > 0 else "none"


def family(slug):
    return next((f for f in ("claude", "gpt", "gemini") if f in slug), "?")


def main(raw: Path, n_test: int):
    ps = [p for p in profiles.load_all().values() if p["source"] == "graphite"]
    if not ps or any("split" not in p for p in ps):
        sys.exit("shipped Graphite profiles carry no train/test split; rebuild them with scripts/build_profiles.py")
    test = [r for r in graphite_rows(raw) if is_test_topic(r)][:n_test]
    items = [(m, r[m]) for r in test for m in MODELS]
    exact, fam, total = Counter(), Counter(), Counter()
    conf = defaultdict(Counter)
    with Pool() as pool:
        for model, guess in pool.imap_unordered(_attribute, items, chunksize=8):
            total[model] += 1
            exact[model] += guess == model
            fam[model] += family(guess) == family(model)
            conf[model][guess] += 1
    print(f"{len(test)} held-out topics\n{'model':28} {'exact':>6} {'family':>7}  most common wrong guess")
    for m in MODELS:
        wrong = [(g, c) for g, c in conf[m].most_common() if g != m]
        w = f"{wrong[0][0]} ({wrong[0][1]})" if wrong else "-"
        print(f"{m:28} {exact[m] / total[m]:6.0%} {fam[m] / total[m]:7.0%}  {w}")
    T = sum(total.values())
    print(
        f"{'ALL':28} {sum(exact.values()) / T:6.0%} {sum(fam.values()) / T:7.0%}   chance {1 / len(MODELS):.0%} exact"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
