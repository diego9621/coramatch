"""Quality of coramatch vs rapidfuzz on labelled product-matching benchmarks from Hugging Face.

Usage:
  python benchmarks/eval_hf.py abt_buy walmart_amazon        # downloads from RUC-DataLab/ER-dataset
  python benchmarks/eval_hf.py abt_buy --dir path/to/folder   # use a local folder instead of downloading
  python benchmarks/eval_hf.py abt_buy --text-col name

Needs: huggingface_hub (only for downloading), rapidfuzz.

Evaluation: all labelled pairs (train + valid + test) are pooled. A labelled pair counts as predicted
when the tool scores it at or above the threshold. Pairs that are not labelled cannot be judged and
are ignored, so recall is over labelled positives and precision over labelled pairs.
"""
import argparse
import csv
import re
import sys
import time
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz, process

from coramatch import ProductMatcher

REPO = "RUC-DataLab/ER-dataset"
TEXT_COLS = ("title", "name", "entity")


def find(files, *keys):
    hits = [f for f in files if any(k in f.stem.lower().replace("_", "") for k in keys)]
    return sorted(hits)


def clean(text):
    """Strip the quotes and language tags (@en, @en-US) of WDC-style titles."""
    return " ".join(re.sub(r"@[a-z]{2}(-[A-Za-z]+)?\b", " ", text.replace('"', " ")).split())


def read(path):
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))


def load_pairs(path, text_col=None):
    """One csv of labelled pairs with A_<col>, B_<col> and label columns (RUC-DataLab layout)."""
    rows = read(path)
    col = text_col or next((c for c in TEXT_COLS if f"A_{c}" in rows[0]), None)
    if col is None:
        sys.exit(f"No text column: pass --text-col (columns: {list(rows[0])})")
    a, b, labelled = {}, {}, {}
    for r in rows:
        ia = a.setdefault(clean(r[f"A_{col}"]), f"a{len(a)}")
        ib = b.setdefault(clean(r[f"B_{col}"]), f"b{len(b)}")
        labelled[(ia, ib)] = int(r["label"])
    return {v: k for k, v in a.items()}, {v: k for k, v in b.items()}, labelled


def load(folder, text_col=None):
    files = [p for p in Path(folder).rglob("*.csv")]
    for f in files:
        if "A_" + (text_col or "name") in f.read_text(errors="replace")[:2000] or "A_title" in f.read_text(errors="replace")[:2000]:
            return load_pairs(f, text_col)
    a, b = find(files, "tablea", "left"), find(files, "tableb", "right")
    pairs = [f for f in find(files, "train", "valid", "val", "test") if f not in a + b]
    if not (a and b and pairs):
        print(f"Layout not recognised in {folder}. Files found:", file=sys.stderr)
        for p in sorted(files):
            print(f"  {p.relative_to(folder)}", file=sys.stderr)
        sys.exit(1)
    ta, tb = read(a[0]), read(b[0])
    col = text_col or next((c for c in TEXT_COLS if c in ta[0]), None)
    if col is None or col not in tb[0]:
        sys.exit(f"No text column: pass --text-col (table columns: {list(ta[0])})")
    labelled = {}
    for p in pairs:
        for r in read(p):
            labelled[(r["ltable_id"], r["rtable_id"])] = int(r["label"])
    return {r["id"]: r[col] for r in ta}, {r["id"]: r[col] for r in tb}, labelled


def score(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def evaluate(predicted, labelled):
    tp = sum(1 for k, y in labelled.items() if y and k in predicted)
    fp = sum(1 for k, y in labelled.items() if not y and k in predicted)
    return score(tp, fp, sum(labelled.values()) - tp)


def coramatch_pairs(a, b, threshold, **config):
    ids_a, ids_b = list(a), list(b)
    items = [{"id": i, "title": a[k]} for i, k in enumerate(ids_a)]
    items += [{"id": len(ids_a) + i, "title": b[k]} for i, k in enumerate(ids_b)]
    out = set()
    for x, y, *_ in ProductMatcher(threshold=threshold, **config).deduplicate(items):
        x, y = min(x, y), max(x, y)
        if x < len(ids_a) <= y:
            out.add((ids_a[x], ids_b[y - len(ids_a)]))
    return out


def fetch(name, local_dir=None, text_col=None):
    if local_dir:
        return load(local_dir, text_col)
    from huggingface_hub import snapshot_download
    root = Path(snapshot_download(REPO, repo_type="dataset", allow_patterns=[f"{name}/*", f"{name}.*"]))
    single = root / f"{name}.csv"
    return load_pairs(single, text_col) if single.exists() else load(root / name, text_col)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("datasets", nargs="+")
    ap.add_argument("--dir", help="local folder with the dataset (single dataset only)")
    ap.add_argument("--text-col")
    ap.add_argument("--idf", action="store_true", help="use idf weighting for coramatch")
    args = ap.parse_args()
    for name in args.datasets:
        a, b, labelled = fetch(name, args.dir, args.text_col)
        pos = sum(labelled.values())
        print(f"\n{name}: {len(a)} x {len(b)} records, {len(labelled)} labelled pairs ({pos} matches)")
        print(f"{'tool':<10} {'threshold':>9} {'precision':>10} {'recall':>7} {'F1':>6} {'time':>7}")
        for t in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            t0 = time.perf_counter()
            pred = coramatch_pairs(a, b, t, idf=args.idf)
            dt = time.perf_counter() - t0
            p, r, f = evaluate(pred, labelled)
            print(f"{'coramatch':<10} {t:>9.1f} {p:>10.3f} {r:>7.3f} {f:>6.3f} {dt:>6.2f}s", flush=True)
        t0 = time.perf_counter()
        process.cdist(list(a.values()), list(b.values()), scorer=fuzz.token_set_ratio, workers=-1, dtype=np.uint8)
        print(f"rapidfuzz all-pairs ({len(a)} x {len(b)}): {time.perf_counter() - t0:.2f}s")
        scores = {k: fuzz.token_set_ratio(a[k[0]], b[k[1]]) for k in labelled if k[0] in a and k[1] in b}
        for t in (60, 70, 80, 90, 95):
            p, r, f = evaluate({k for k, s in scores.items() if s >= t}, labelled)
            print(f"{'rapidfuzz':<10} {t:>9} {p:>10.3f} {r:>7.3f} {f:>6.3f}", flush=True)


if __name__ == "__main__":
    main()
