"""Deduplication quality and speed on a Hugging Face product set that has a cluster id per offer.

Usage:
  python benchmarks/eval_clusters.py lakritidis/product-matching
  python benchmarks/eval_clusters.py willcb/wdc-products-multi-80cc
  options: --title-col NAME  --cluster-col NAME  --rf-n 10000 (titles for the rapidfuzz comparison)

Steps: coramatch on all titles (no slots, then slots mined from the titles, no labels), then coramatch and
rapidfuzz on the same random subset of --rf-n titles, since rapidfuzz compares every pair. Pairs inside one
cluster count as true. Thresholds are fixed, not tuned on the labels.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

sys.path.insert(0, str(Path(__file__).parent))
from bench_vs_rapidfuzz import quality  # noqa: E402
from eval_auto_slots import mined_config  # noqa: E402

from coramatch import ProductMatcher  # noqa: E402

TITLES = ("product title", "product_title", "title", "name")


def load(repo, title_col, cluster_col):
    from huggingface_hub import snapshot_download
    root = Path(snapshot_download(repo, repo_type="dataset"))
    files = [p for p in root.rglob("*") if p.suffix in (".csv", ".parquet", ".jsonl", ".json") and p.is_file()]
    if not files:
        sys.exit(f"No csv/parquet/json files in {root}")
    frames = []
    for f in sorted(files):
        read = {".csv": pd.read_csv, ".parquet": pd.read_parquet}.get(f.suffix, lambda p: pd.read_json(p, lines=f.suffix == ".jsonl"))
        frames.append(read(f))
    df = pd.concat(frames, ignore_index=True)
    cols = {c.lower(): c for c in df.columns}
    t = title_col or next((cols[c] for c in TITLES if c in cols), None)
    k = cluster_col or next((c for low, c in cols.items() if "cluster" in low and "label" not in low), None)
    if t is None or k is None:
        sys.exit(f"Could not find title/cluster columns. Columns: {list(df.columns)} (use --title-col, --cluster-col)")
    df = df[[t, k]].dropna().drop_duplicates().reset_index(drop=True)
    return df[t].astype(str).tolist(), pd.factorize(df[k])[0], files


def run(texts, groups, threshold, **config):
    items = [{"id": i, "title": t} for i, t in enumerate(texts)]
    t0 = time.perf_counter()
    pairs = ProductMatcher(threshold=threshold, **config).deduplicate(items)
    dt = time.perf_counter() - t0
    i = np.array([p[0] for p in pairs], dtype=int)
    j = np.array([p[1] for p in pairs], dtype=int)
    p, r = quality(i, j, groups)
    return dt, len(i), p, r


def row(name, dt, n, p, r):
    f = 2 * p * r / (p + r) if p + r else 0.0
    print(f"{name:<26} {dt:>8.2f}s {n:>10,} {p:>10.3f} {r:>7.3f} {f:>6.3f}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--title-col")
    ap.add_argument("--cluster-col")
    ap.add_argument("--rf-n", type=int, default=10_000)
    args = ap.parse_args()
    texts, groups, files = load(args.repo, args.title_col, args.cluster_col)
    sizes = np.bincount(groups)
    print(f"{args.repo}: {len(texts):,} titles, {len(sizes):,} clusters (largest {sizes.max()}), files: {[f.name for f in files][:4]}")
    cfg, clusters = mined_config(texts)
    print(f"mined {len(clusters)} slot clusters from the titles:")
    for c in clusters[:8]:
        print("   ", sorted(c["values"])[:12])
    hdr = f"{'config':<26} {'time':>9} {'pairs':>10} {'precision':>10} {'recall':>7} {'F1':>6}"
    print(f"\nAll {len(texts):,} titles\n{hdr}")
    for t in (0.3, 0.4, 0.5, 0.7):
        row(f"coramatch plain {t}", *run(texts, groups, t))
        row(f"coramatch plain idf {t}", *run(texts, groups, t, idf=True))
        if cfg:
            row(f"coramatch mined {t}", *run(texts, groups, t, **cfg))
            row(f"coramatch mined idf {t}", *run(texts, groups, t, idf=True, **cfg))
    rng = np.random.default_rng(7)
    idx = np.sort(rng.choice(len(texts), min(args.rf_n, len(texts)), replace=False))
    sub, sg = [texts[i] for i in idx], groups[idx]
    print(f"\nRandom subset of {len(sub):,} titles\n{hdr}")
    for t in (0.3, 0.4, 0.5, 0.7):
        row(f"coramatch plain {t}", *run(sub, sg, t))
        row(f"coramatch plain idf {t}", *run(sub, sg, t, idf=True))
    t0 = time.perf_counter()
    s = process.cdist(sub, sub, scorer=fuzz.token_set_ratio, workers=-1, dtype=np.uint8)
    dt = time.perf_counter() - t0
    for th in (80, 90):
        ij = np.argwhere(np.triu(s >= th, 1))
        p, r = quality(ij[:, 0], ij[:, 1], sg)
        row(f"rapidfuzz {th}", dt, len(ij), p, r)


if __name__ == "__main__":
    main()
