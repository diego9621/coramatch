# coramatch

Fast, entity-aware product deduplication and cross-catalog matching. Python API, multi-threaded Rust core.

Fuzzy matchers such as `rapidfuzz` compare every title with every other title (O(N²)) and have no notion of *what* differs: a phone and a phone case, or `256GB` and `128GB`, look almost identical. coramatch fixes both:

1. **Decompose** each title into typed slots (category, colour, size, storage, …) with Aho-Corasick; what is left is the product name.
2. **Match on the name** with weighted MinHash + LSH (sub-quadratic candidate generation), verified exactly in parallel with `rayon`.
3. **Guard on the slots**: a different category blocks a match, a conflicting value (`256GB` vs `128GB`) blocks it, a missing value does not.

The library contains no domain vocabulary. You supply the slots, so it works for phones, cars, furniture or anything else with noisy titles.

## Install

```bash
uv add coramatch             # or: pip install coramatch
```

Pre-built wheels (abi3, Python >= 3.9) are published for Linux, macOS and Windows.

From source (needs a Rust toolchain):

```bash
uv sync && uv run maturin develop --release
```

## Quick start

```python
from coramatch import ProductMatcher

matcher = ProductMatcher(
    slots={
        "category": {"phone": ["smartphone", "mobile"], "case": ["cover"]},
        "color": ["black", "white", "red"],
    },
    units={"storage": ["gb", "tb"]},      # "256GB" and "256 GB" both become 256gb
    policies={"category": "require"},      # other slots default to "guard"
    threshold=0.7,
)

catalog = [
    {"id": 1, "title": "Samsung Galaxy S24 256GB Black Smartphone"},
    {"id": 2, "title": "Galaxy S24 Samsung 256 GB Black Mobile"},
    {"id": 3, "title": "Samsung Galaxy S24 Black Cover"},
    {"id": 4, "title": "Samsung Galaxy S24 128GB Black Smartphone"},
]

matcher.deduplicate(catalog)                      # [(1, 2, 1.0)]  (3 is a case, 4 is 128GB)

matcher.index(catalog)                            # cross-catalog: index one side ...
matcher.match_batch(other_catalog)                # ... match the other: [(query_id, indexed_id, score)]
```

Runnable versions of these snippets are in `examples/`. Custom id and text fields: `deduplicate(items, id_key="sku", text_key="name")`. Helpers for Shopify and WooCommerce payloads are in `coramatch.extractors`.

### Slot policies

| policy | meaning |
|---|---|
| `guard` (default) | conflict only if **both** titles have a value and the values differ |
| `require` | the sets of values must be equal; use for categories |
| `ignore` | dropped entirely; use for storefront noise (`sale`, `free shipping`) |

`penalty` parameters (`neg_penalty`, `spec_penalty`, default `0.0` = hard block) turn blocks into soft score multipliers when you prefer recall.

Digit-bearing tokens such as `s24` or `50cm` are also guarded automatically when they share a shape but differ in value.

### Parsing on its own

```python
from coramatch import Parser

Parser({"category": {"phone": ["smartphone"]}, "color": ["black"]}, {"storage": ["gb"]}).parse(
    "Samsung Galaxy S24 256 GB Black Smartphone")
# {'slots': {'storage': ['256gb'], 'color': ['black'], 'category': ['phone']}, 'name': 'samsung galaxy s24'}
```

## Finding slots in your own data

Slot lists are the one thing you provide, so coramatch can suggest them from a catalog. A human confirms the result.

```python
m = ProductMatcher()
m.suggest_slots(items)      # {"clusters": [...], "heads": [...]}
m.frequent_tokens(items)    # frequent unigrams and bigrams not yet configured
m.suggest_modifiers(items)  # words that turn a product into a different one (accessory, kit, ...)
```

`suggest_slots` clusters words that replace each other in otherwise identical titles (colours, sizes, grades) and ranks them by how often their values occur. Its `heads` list proposes category candidates from leading words with many different continuations. Open-class values (product names) form low-frequency clusters at the bottom; ignore those.

## Configuration

| parameter | default | |
|---|---|---|
| `threshold` | `0.85` | minimum weighted Jaccard of the product names |
| `num_perm` | `128` | MinHash length |
| `bands` | derived | LSH bands; derived from `threshold` so that a pair at the threshold becomes a candidate with at least 97% probability. Pass an integer to override |
| `idf` | `False` | down-weight tokens that occur in many titles |
| `anchors` | none | `{"phrase": weight}` boosts for known high-signal phrases |

The older `negative_anchors` / `noise_words` parameters (no slots) still work.

## Performance

`benchmarks/bench_vs_rapidfuzz.py` builds a synthetic catalog with known duplicate groups: several listings per product, plus variants (colour, storage) and accessories (case, charger) that share brand and model with the product they belong to. It compares `deduplicate` (threshold 0.7, slots configured) with `rapidfuzz.process.cdist(..., scorer=fuzz.token_set_ratio, workers=-1)` at a score of 90 or more. Measured on a MacBook Air M3:

| titles | coramatch | rapidfuzz | speed-up |
|---|---|---|---|
| 2,000 | 0.01 s | 0.31 s | ~30x |
| 5,000 | 0.01 s | 1.85 s | ~100x+ |
| 10,000 | 0.03 s | 7.23 s | ~240x |
| 100,000 | 0.25 s | not run | |
| 500,000 | 2.0 s | not run | |

rapidfuzz compares every pair, so its time grows quadratically and it was only run up to 10,000 titles. On the same data it reaches precision 0.54 and recall 0.66 with no configuration; coramatch, configured with the slots of this vocabulary, reaches 1.00 and 1.00. Small timings are rounded to 10 ms, so the speed-ups at 2,000 and 5,000 titles are approximate.

Read the quality numbers with care: the generator is clean and the slot configuration covers its whole vocabulary, so they show what a well-configured run can do, not accuracy on messy real catalogs. The speed numbers scale with cores (the Rust core releases the GIL).

## Limitations

- Categories and other slot values are lists you configure (or confirm from `suggest_slots`); an unknown category stays part of the product name.
- Decimal units (`2.5cm`) and apostrophe units (`10'`) are not recognised; bare numbers are never units.
- A title consisting only of slots has no name: with a `require` slot configured, such titles match when their required values are equal and no guard conflicts; without one they never match.
- Names that contain another name (`Aura` vs `Hot Aura`) score below the default threshold; lower it or mark the extra word as a slot.
- Matching is probabilistic by design (LSH). Measure recall and precision on a labelled sample of your own data.

## Development

```bash
cargo test
uv run maturin develop --release
uv run pytest -q
uv run python benchmarks/bench_vs_rapidfuzz.py     # speed and quality vs rapidfuzz
```

Set `CORAMATCH_PROFILE=1` to print the time spent in each phase of `deduplicate` (analysis, signatures, LSH insert, query and verify) and the number of LSH candidates to stderr.
