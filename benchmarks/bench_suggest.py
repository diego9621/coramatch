"""Speed and recovery of the slot-mining helpers on the synthetic catalog of bench_vs_rapidfuzz.py.

Usage: python benchmarks/bench_suggest.py [sizes...]   (default: 10000 100000 500000)

Recovery is measured against the vocabulary the generator used: how many of its colour and
category words appear in a suggested cluster, and how many suggested values are generator
vocabulary at all (brand and model tokens are false positives).
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from bench_vs_rapidfuzz import CATEGORIES, COLORS, NOISE, make_catalog  # noqa: E402

from coramatch import ProductMatcher  # noqa: E402

CATEGORY_WORDS = {w for k, v in CATEGORIES.items() for w in (k, *v)}
KNOWN = set(COLORS) | CATEGORY_WORDS | {w for n in NOISE for w in n.split()}


def main(sizes):
    m = ProductMatcher(threshold=0.7)
    print(f"{'titles':>8} {'frequent_tokens':>16} {'suggest_slots':>14} {'clusters':>9} "
          f"{'colours found':>14} {'category words found':>21} {'values in vocabulary':>21}")
    for n in sizes:
        texts, _ = make_catalog(n)
        items = [{"id": i, "title": t} for i, t in enumerate(texts)]
        t0 = time.perf_counter()
        m.frequent_tokens(items)
        t_freq = time.perf_counter() - t0
        t0 = time.perf_counter()
        res = m.suggest_slots(items)
        t_slots = time.perf_counter() - t0
        values = {v.lower() for c in res["clusters"] for v in c["values"]}
        colours = len(values & set(COLORS))
        cats = len(values & CATEGORY_WORDS)
        print(f"{n:>8,} {t_freq:>15.2f}s {t_slots:>13.2f}s {len(res['clusters']):>9} "
              f"{colours:>8}/{len(COLORS):<5} {cats:>10}/{len(CATEGORY_WORDS):<10} "
              f"{len(values & KNOWN):>9}/{len(values):<10}", flush=True)
    print("\nclusters at the last size:")
    for c in res["clusters"]:
        print(" ", sorted(c["values"]))


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or [10_000, 100_000, 500_000])
