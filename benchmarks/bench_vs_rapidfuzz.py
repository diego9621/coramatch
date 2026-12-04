"""Speed and quality of coramatch vs rapidfuzz on a synthetic catalog with known duplicate groups.

Usage: python benchmarks/bench_vs_rapidfuzz.py [max_rapidfuzz_n] [--plain]

--plain runs coramatch without slots (out of the box).
"""
import random
import sys
import time
from collections import Counter

import numpy as np
from rapidfuzz import fuzz, process

from coramatch import ProductMatcher

SYLLABLES = ["ka", "vo", "ri", "mel", "tor", "zan", "lex", "pio", "dun", "fey", "bru", "sol", "nim", "qua", "tek"]
CATEGORIES = {"phone": ["smartphone", "mobile"], "case": ["cover"], "charger": ["adapter"], "cable": ["cord"],
              "tablet": [], "watch": [], "speaker": [], "headphones": ["earphones"]}
COLORS = ["black", "white", "red", "blue", "green", "silver", "gold", "pink"]
STORAGE = ["64gb", "128gb", "256gb", "512gb"]
NOISE = ["new", "sale", "free shipping", "official"]
SLOTS = {"category": CATEGORIES, "color": COLORS, "noise": NOISE}
CONFIG = dict(slots=SLOTS, units={"storage": ["gb"]}, policies={"category": "require", "noise": "ignore"})


PLAIN = "--plain" in sys.argv


def make_catalog(n, seed=7):
    """Listings of products that share brand and model but differ in category, colour or storage."""
    rng = random.Random(seed)
    word = lambda: "".join(rng.choices(SYLLABLES, k=rng.randint(2, 3)))
    brands = sorted({word() for _ in range(80)})
    texts, groups, seen = [], [], set()
    while len(texts) < n:
        brand, model = rng.choice(brands), f"{word()}{rng.randint(1, 99)}"
        for cat in rng.sample(list(CATEGORIES), rng.randint(1, 3)):
            for _ in range(rng.randint(1, 3)):
                color = rng.choice(COLORS)
                storage = rng.choice(STORAGE) if cat in ("phone", "tablet") else None
                key = (brand, model, cat, color, storage)
                if key in seen:
                    continue
                seen.add(key)
                for _ in range(rng.randint(1, 3)):
                    parts = [brand, model, color]
                    if storage:
                        parts.append(storage if rng.random() < 0.5 else storage[:-2] + " gb")
                    parts.insert(0 if rng.random() < 0.3 else len(parts), rng.choice([cat, *CATEGORIES[cat]]))
                    parts += rng.sample(NOISE, rng.randint(0, 2))
                    if rng.random() < 0.3:
                        rng.shuffle(parts)
                    texts.append(" ".join(parts).title())
                    groups.append(len(seen))
    return texts[:n], np.array(groups[:n])


def quality(i, j, groups):
    truth = sum(c * (c - 1) // 2 for c in Counter(groups.tolist()).values())
    tp = int((groups[i] == groups[j]).sum())
    return (tp / len(i) if len(i) else 1.0), tp / truth


def run_coramatch(texts, threshold=0.7):
    m = ProductMatcher(threshold=threshold, **({} if PLAIN else CONFIG))
    t = time.perf_counter()
    pairs = m.deduplicate([{"id": k, "title": x} for k, x in enumerate(texts)])
    dt = time.perf_counter() - t
    return dt, np.array([p[0] for p in pairs], dtype=int), np.array([p[1] for p in pairs], dtype=int)


def run_rapidfuzz(texts, threshold=90):
    t = time.perf_counter()
    s = process.cdist(texts, texts, scorer=fuzz.token_set_ratio, workers=-1, dtype=np.uint8)
    idx = np.argwhere(np.triu(s >= threshold, 1))
    return time.perf_counter() - t, idx[:, 0], idx[:, 1]


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    max_rf = int(args[0]) if args else 10_000
    print('coramatch:', 'plain (no slots)' if PLAIN else 'with slots')
    print(f"{'titles':>8} {'tool':<10} {'time':>9} {'pairs':>9} {'precision':>10} {'recall':>7}")
    for n in (2_000, 5_000, 10_000, 100_000, 500_000):
        texts, groups = make_catalog(n)
        rows = [("coramatch", *run_coramatch(texts))]
        if n <= max_rf:
            rows.append(("rapidfuzz", *run_rapidfuzz(texts)))
        for name, dt, i, j in rows:
            p, r = quality(i, j, groups)
            print(f"{n:>8,} {name:<10} {dt:>8.2f}s {len(i):>9,} {p:>10.3f} {r:>7.3f}", flush=True)
