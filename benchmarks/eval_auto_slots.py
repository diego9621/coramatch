"""Does mining slots from the titles themselves (no labels) improve matching?

Usage:
  python benchmarks/eval_auto_slots.py cameras computers shoes watches abt_buy walmart_amazon
  python benchmarks/eval_auto_slots.py --synthetic 20000
  options: --policy guard|require (default guard), --top N clusters used (default 10)

The slots come from `suggest_slots` on the titles only. Every suggested cluster becomes a slot whose
values are the cluster's words, with no human review and no aliases, so synonyms in one cluster
(phone / smartphone) count as different values. That is the worst case for a mined configuration;
reviewing the suggestions by hand can only help. On labelled data thresholds are swept on the same
labels as in eval_hf.py, so read the numbers with the same caveats.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from bench_vs_rapidfuzz import CONFIG, make_catalog, quality  # noqa: E402
from eval_hf import coramatch_pairs, evaluate, fetch  # noqa: E402

import numpy as np  # noqa: E402

from coramatch import ProductMatcher  # noqa: E402


def mined_config(texts, policy="guard", top=10):
    items = [{"id": i, "title": t} for i, t in enumerate(texts)]
    clusters = [c for c in ProductMatcher().suggest_slots(items)["clusters"] if len(c["values"]) >= 2][:top]
    slots = {f"slot{i}": sorted(c["values"]) for i, c in enumerate(clusters)}
    return dict(slots=slots, policies={name: policy for name in slots}) if slots else {}, clusters


def run_labelled(names, policy, top):
    for name in names:
        a, b, labelled = fetch(name)
        cfg, clusters = mined_config(list(a.values()) + list(b.values()), policy, top)
        print(f"\n{name}: {len(labelled)} labelled pairs ({sum(labelled.values())} matches); "
              f"{len(clusters)} mined clusters")
        for c in clusters[:5]:
            print("   ", sorted(c["values"])[:12])
        print(f"{'threshold':>9} | {'plain P':>8} {'R':>6} {'F1':>6} | {'mined P':>8} {'R':>6} {'F1':>6}")
        best = {"plain": 0.0, "mined": 0.0}
        for t in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            row = {}
            for label, conf in (("plain", {}), ("mined", cfg)):
                row[label] = evaluate(coramatch_pairs(a, b, t, **conf), labelled)
                best[label] = max(best[label], row[label][2])
            (p1, r1, f1), (p2, r2, f2) = row["plain"], row["mined"]
            print(f"{t:>9.1f} | {p1:>8.3f} {r1:>6.3f} {f1:>6.3f} | {p2:>8.3f} {r2:>6.3f} {f2:>6.3f}", flush=True)
        print(f"best F1: plain {best['plain']:.3f}, mined {best['mined']:.3f}")


def run_synthetic(n, policy, top):
    texts, groups = make_catalog(n)
    cfg, clusters = mined_config(texts, policy, top)
    print(f"{n:,} titles; {len(clusters)} mined clusters:")
    for c in clusters:
        print("   ", sorted(c["values"]))
    print(f"\n{'config':<8} {'time':>8} {'pairs':>9} {'precision':>10} {'recall':>7}")
    items = [{"id": i, "title": t} for i, t in enumerate(texts)]
    for label, conf in (("plain", {}), ("mined", cfg), ("manual", CONFIG)):
        t0 = time.perf_counter()
        pairs = ProductMatcher(threshold=0.7, **conf).deduplicate(items)
        dt = time.perf_counter() - t0
        i = np.array([p[0] for p in pairs], dtype=int)
        j = np.array([p[1] for p in pairs], dtype=int)
        p, r = quality(i, j, groups)
        print(f"{label:<8} {dt:>7.2f}s {len(i):>9,} {p:>10.3f} {r:>7.3f}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("datasets", nargs="*")
    ap.add_argument("--synthetic", type=int)
    ap.add_argument("--policy", default="guard", choices=["guard", "require"])
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args()
    if args.synthetic:
        run_synthetic(args.synthetic, args.policy, args.top)
    if args.datasets:
        run_labelled(args.datasets, args.policy, args.top)
