"""Build per-model tell profiles into src/hpl/data/profiles/.

1. Graphite "AI Tells" (2026), CC BY 4.0: model-vs-human n-gram document
   frequencies on the paired articles of the training topics (four in five).
   The rest are held out for scripts/eval_graphite_holdout.py.
2. DACTYL (MIT): computes model-vs-human n-gram document-frequency ratios,
   with the human rate re-weighted to each model's domain mix.

Usage: python -I scripts/build_profiles.py data/raw
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "src/hpl/data/profiles"
GRAPHITE_NAMES = {
    "gpt41": "GPT-4.1",
    "gpt5": "GPT-5",
    "gpt-5-6-sol": "GPT-5.6 Sol",
    "gpt-6-astra": "GPT-6 Astra",
    "claude-opus-4-20250514": "Claude Opus 4",
    "claude-opus-4-6": "Claude Opus 4.6",
    "claude-opus-5": "Claude Opus 5",
    "claude-opus-5-5": "Claude Opus 5.5",
    "gemini-2-5-pro": "Gemini 2.5 Pro",
    "gemini-3-1-pro-preview": "Gemini 3.1 Pro",
}
DACTYL_NAMES = {
    "gpt-4o-2024-11-20": "GPT-4o",
    "gpt-4o-mini": "GPT-4o mini",
    "claude-3-5-sonnet-20241022": "Claude 3.5 Sonnet",
    "claude-3-5-haiku-20241022": "Claude 3.5 Haiku",
    "gemini-1.5-pro": "Gemini 1.5 Pro",
    "gemini-1.5-flash": "Gemini 1.5 Flash",
    "llama-3.3-70b": "Llama 3.3 70B",
    "llama-3.2-90b": "Llama 3.2 90B",
    "mistral-large-latest": "Mistral Large 2",
    "mistral-small-latest": "Mistral Small",
    "DeepSeek-V3": "DeepSeek-V3",
}
URLISH = {"co", "http", "https", "www", "amp", "com", "rt"}
STOP = set("the a an of to and or in on for with is are was were be it this that as at by from".split())
TOKEN = re.compile(r"[a-z]+(?:['’][a-z]+)?")
MAX_TELLS = 500
CAP = 20000  # characters per article, as in calibrate.py


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _ok_term(term: str) -> bool:
    words = term.split()
    content = [w for w in words if w != "_" and w not in STOP]
    if any(w in URLISH for w in words):
        return False
    return bool(content) and not any(ch.isdigit() for ch in term) and all(re.fullmatch(r"[a-z'’_-]+", w) for w in words)


def is_test_topic(row) -> bool:
    """Every fifth topic (stable hash of the URL) is held out for scripts/eval_graphite_holdout.py."""
    key = row.get("url") or row["human"][:200]
    return int(hashlib.sha1(key.encode()).hexdigest(), 16) % 5 == 0


def graphite_rows(raw: Path) -> list[dict]:
    rows = [json.loads(line) for line in gzip.open(raw / "graphite/opus55/ai_tells_articles.jsonl.gz", "rt")]
    return [r for r in rows if all(r.get(c) for c in ["human", *GRAPHITE_NAMES])]


def _count(args):
    texts, keep = args
    c = Counter()
    for t in texts:
        g = _grams(t[:CAP])
        c.update(g if keep is None else g & keep)
    return c


def _df(pool, texts, keep=None, chunk=200) -> Counter:
    out = Counter()
    for c in pool.imap_unordered(_count, [(texts[i : i + chunk], keep) for i in range(0, len(texts), chunk)]):
        out.update(c)
    return out


def graphite_tells(pool, train: list[dict]) -> dict[str, list[dict]]:
    """Model-vs-human document-frequency ratios on paired articles (same topics).

    Thresholds follow Graphite's published tell list, scaled to the number of
    topics: n-grams in >= 40 per 10k model articles at >= 10x the human rate,
    single words in >= 150 per 10k at >= 15x.
    """
    scale = len(train) / 10000
    min_multi, min_uni = max(10, round(40 * scale)), max(20, round(150 * scale))
    model_df = {m: _df(pool, [r[m] for r in train]) for m in GRAPHITE_NAMES}
    cand = {t for c in model_df.values() for t, k in c.items() if k >= min_multi and _ok_term(t)}
    human = _df(pool, [r["human"] for r in train], keep=cand)
    out = {}
    for m, c in model_df.items():
        tells = []
        for t in cand:
            k = c.get(t, 0)
            uni = len(t.split()) == 1
            if k < (min_uni if uni else min_multi):
                continue
            h = human.get(t, 0)
            ratio = k / (h + 0.5)
            if ratio >= (15 if uni else 10):
                tells.append(
                    {
                        "term": t,
                        "kind": "ngram",
                        "ratio": round(ratio, 1),
                        "articles": k,
                        "human_articles": h,
                        "_s": math.log10(ratio) * math.log10(k),
                    }
                )
        tells.sort(key=lambda x: -x["_s"])
        tells = tells[:MAX_TELLS]
        for t in tells:
            del t["_s"]
        out[m] = tells
    return out


def graphite(raw: Path):
    train = [r for r in graphite_rows(raw) if not is_test_topic(r)]
    with Pool() as pool:
        tells = graphite_tells(pool, train)
    for model, ts in tells.items():
        _write(
            model,
            GRAPHITE_NAMES[model],
            "graphite",
            'Graphite, "AI Tells" (2026), CC BY 4.0. https://graphite.io/five-percent/research/ai-tells',
            f"Graphite AI Tells 2026 ({len(train)} training topics, article rewrites)",
            ts,
            split="training topics: sha1(url) % 5 != 0",
        )


def _grams(text: str, n_max=3) -> set[str]:
    toks = TOKEN.findall(text.lower())
    out = set()
    for n in range(1, n_max + 1):
        for i in range(len(toks) - n + 1):
            out.add(" ".join(toks[i : i + n]))
    return out


def dactyl(raw: Path):
    df = pd.concat(
        [
            pd.read_parquet(raw / f"dactyl/{s}.parquet", columns=["text", "domain", "model"])
            for s in ("test", "validation")
        ]
    )
    df = df[df.model.isin(["human", *DACTYL_NAMES])]
    human = df[df.model == "human"]
    h_df: dict[str, Counter] = {}
    h_n: Counter = Counter()
    for dom, g in human.groupby("domain"):
        c = Counter()
        for t in g.text:
            c.update(_grams(t))
        h_df[dom] = c
        h_n[dom] = len(g)
    for model, g in df[df.model != "human"].groupby("model"):
        m_df = Counter()
        cover = defaultdict(set)  # domains in which the term shows up
        for dom, gd in g.groupby("domain"):
            dc = Counter()
            for t in gd.text:
                dc.update(_grams(t))
            m_df.update(dc)
            for term, k in dc.items():
                if k >= 3:
                    cover[term].add(dom)
        n = len(g)
        w = (g.domain.value_counts() / n).to_dict()
        tells = []
        for term, c in m_df.items():
            if c < 25 or not _ok_term(term) or len(cover[term]) < 3:
                continue  # topic words live in one domain; style tells travel
            if len(term.split()) == 1 and c < 60:
                continue
            h_rate = sum(wd * (h_df[d][term] + 0.5) / h_n[d] for d, wd in w.items())
            m_rate = c / n
            ratio = m_rate / h_rate
            if ratio >= 10:
                human_docs = sum(h_df[d][term] for d in w)
                tells.append(
                    {
                        "term": term,
                        "kind": "ngram",
                        "ratio": round(ratio, 1),
                        "articles": c,
                        "human_articles": human_docs,
                        "_s": math.log10(ratio) * math.log10(c),
                    }
                )
        tells.sort(key=lambda t: -t["_s"])
        tells = tells[:MAX_TELLS]
        for t in tells:
            del t["_s"]
        _write(
            model,
            DACTYL_NAMES[model],
            "dactyl",
            "DACTYL (Thorat et al., 2025), MIT. https://huggingface.co/datasets/ShantanuT01/DACTYL",
            "DACTYL 2025 (tweets, reviews, abstracts, news, essays, stories)",
            tells,
        )


def _write(model, name, source, citation, short, tells, split=None):
    slug = _slug(model) if source == "graphite" else _slug(model) + "-dactyl"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{slug}.json").write_text(
        json.dumps(
            {
                "model": slug,
                "name": name,
                "source": source,
                "citation": citation,
                "source_short": short,
                **({"split": split} if split else {}),
                "n_tells": len(tells),
                "tells": tells,
            },
            indent=1,
            ensure_ascii=False,
        )
    )
    print(f"{slug:40} {len(tells):4} tells  e.g. {', '.join(t['term'] for t in tells[:6])}")


if __name__ == "__main__":
    raw = Path(sys.argv[1] if len(sys.argv) > 1 else "data/raw")
    graphite(raw)
    dactyl(raw)
