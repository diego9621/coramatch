# coramatch

[![CI](https://github.com/diego9621/coramatch/actions/workflows/CI.yml/badge.svg)](https://github.com/diego9621/coramatch/actions/workflows/CI.yml)
[![PyPI](https://img.shields.io/pypi/v/coramatch)](https://pypi.org/project/coramatch/)
[![Python](https://img.shields.io/pypi/pyversions/coramatch)](https://pypi.org/project/coramatch/)

Fast, entity-aware product deduplication and cross-catalog matching. Python API, multi-threaded Rust core.

Fuzzy matchers such as `rapidfuzz` compare every title with every other title (O(N²)) and have no notion of *what* differs: a phone and a phone case, or `256GB` and `128GB`, look almost identical. coramatch fixes both:

1. **Decompose** each title into typed slots (category, colour, size, storage, …) with Aho-Corasick; what is left is the product name.
2. **Match on the name** with weighted MinHash + LSH (sub-quadratic candidate generation), verified exactly in parallel with `rayon`.
3. **Guard on the slots**: a different category blocks a match, a conflicting value (`256GB` vs `128GB`) blocks it, a missing value does not.

The library contains no domain vocabulary. You supply the slots, so it works for phones, cars, furniture or anything else with noisy titles.

## Example

![coramatch compared with rapidfuzz on seven title pairs](https://raw.githubusercontent.com/diego9621/coramatch/main/docs/vs_fuzzy.gif)

Title pairs, the `rapidfuzz` score (`token_set_ratio`, 0 to 100) and what coramatch decides with a few slots configured (`python examples/vs_fuzzy.py` prints this table):

| the two titles are | title A | title B | rapidfuzz | coramatch |
|---|---|---|---|---|
| different products | Kavo12 Phone Black 128GB | Kavo12 Phone Black 256GB | 92 | no match |
| different products | Kavo12 Phone Black 128GB | Kavo12 Phone White 128GB | 86 | no match |
| different products | Kavo12 Black Phone | Kavo12 Black Case | 83 | no match |
| different products | Kavo12 Phone Black Charger | Kavo12 Phone Black | 100 | no match |
| the same product | Kavo12 Smartphone Black 128GB | Kavo12 Mobile Black 128 GB | 76 | match |
| the same product | Kavo12 Phone Black 128GB NEW Free Shipping | Black Kavo12 Phone 128gb | 86 | match |
| the same product | Kavo12 Phone Black 128GB | Black Kavo 12 128 GB Mobile Handset | 64 | no match |

The last row is a known limit: the same product described in entirely different words is not matched. These are hand-picked cases that illustrate the design; the measurements are in [Performance](#performance).

## Why

- **Plain fuzzy matching cannot tell variants apart.** A phone and its case, or 128GB and 256GB, differ in one word and score as near-duplicates.
- **All-pairs comparison does not scale.** Comparing every title with every other one grows quadratically; coramatch only compares likely pairs.
- **It needs no training data.** You give it word lists and units instead of labels, and it can suggest candidate lists from your catalog for you to confirm.
- **It is a fast first pass, not a final judge.** Models trained on labelled pairs are far more accurate on public benchmarks. Use coramatch to shrink a large catalog to candidate duplicates, then review them or hand them to a stronger matcher.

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
| `idf` | `False` | down-weight tokens that occur in many titles; helped on most real sets measured below, and shifts the best threshold lower |
| `anchors` | none | `{"phrase": weight}` boosts for known high-signal phrases |

The older `negative_anchors` / `noise_words` parameters (no slots) still work.

## Performance

All numbers below were measured on a MacBook Air and come from scripts in `benchmarks/`. Timings vary between runs of the same script (the rapidfuzz timings in particular), so read the speed-ups as orders of magnitude.

### Speed and quality on a synthetic catalog

`benchmarks/bench_vs_rapidfuzz.py` builds a catalog with known duplicate groups: several listings per product, plus variants (colour, storage) and accessories (case, charger) that share brand and model with the product they belong to. It compares `deduplicate` (threshold 0.7) with `rapidfuzz.process.cdist(..., scorer=fuzz.token_set_ratio, workers=-1)` at a score of 90 or more.

With slots configured:

| titles | coramatch | rapidfuzz | speed-up |
|---|---|---|---|
| 2,000 | 0.01 s | 0.31 s | ~30x |
| 5,000 | 0.01 s | 1.85 s | ~100x+ |
| 10,000 | 0.03 s | 7.23 s | ~240x |
| 100,000 | 0.25 s | not run | |
| 500,000 | 2.0 s | not run | |

Without any configuration (`--plain`):

| titles | coramatch | rapidfuzz | speed-up | coramatch precision / recall | rapidfuzz precision / recall |
|---|---|---|---|---|---|
| 2,000 | 0.01 s | 0.70 s | ~70x | 0.87 / 0.30 | 0.54 / 0.66 |
| 10,000 | 0.04 s | 16.3 s | ~400x | 0.85 / 0.30 | 0.54 / 0.67 |
| 100,000 | 1.4 s | not run | | 0.54 / 0.31 | |
| 500,000 | 43 s | not run | | 0.21 / 0.31 | |

rapidfuzz compares every pair, so its time grows quadratically and it was only run up to 10,000 titles. With slots, coramatch reaches precision 1.00 and recall 1.00 on this data. Without them, precision drops as the catalog grows, because many products share brand and model and differ only in colour or accessory. On large catalogs, configure slots.

The generator is clean and the slot configuration covers its whole vocabulary, so the quality numbers show what a well-configured run can do, not accuracy on messy catalogs.

### Quality on labelled real data

`benchmarks/eval_hf.py` evaluates the tools on the labelled pairs of public product-matching benchmarks (`RUC-DataLab/ER-dataset` on Hugging Face), with no slots configured. Best F1 over the thresholds tried (coramatch 0.2 to 0.9, rapidfuzz `token_set_ratio` 60 to 95):

| dataset | coramatch | coramatch, `idf=True` | rapidfuzz |
|---|---|---|---|
| cameras | 0.648 | 0.642 | 0.467 |
| computers | 0.643 | 0.662 | 0.463 |
| shoes | 0.508 | 0.547 | 0.404 |
| watches | 0.551 | 0.632 | 0.467 |
| abt_buy | 0.466 | 0.539 | 0.434 |
| walmart_amazon | 0.427 | 0.469 | 0.450 |

With `idf=True` coramatch is ahead of rapidfuzz on all six sets (narrowly on Walmart-Amazon); without it, it is level on Abt-Buy and Walmart-Amazon. Caveats: the sets are small (about 1,000 labelled pairs each), the threshold of each tool was chosen on the same labels, rapidfuzz was only run with one scorer, and supervised matching models score far higher on these benchmarks (they need training data; coramatch does not).

`benchmarks/eval_clusters.py` measures what `deduplicate` is meant for: all titles of a set, with a known product group per offer, and every pair inside a group counts as a match. Best F1 over the thresholds 0.3, 0.4, 0.5 and 0.7 (the threshold is in brackets):

| dataset | titles / groups | coramatch | coramatch, `idf=True` | rapidfuzz (best of 80, 90) |
|---|---|---|---|---|
| PriceRunner (`lakritidis/product-matching`) | 32,311 / 13,233 | 0.072 (0.5) | 0.163 (0.5) | 0.056 (random 10,000 titles) |
| WDC Products multi (`willcb/wdc-products-multi-80cc`) | 6,056 / 1,000 | 0.487 (0.4) | 0.509 (0.3) | 0.338 |

Speed on these: coramatch takes 0.5 to 1.4 s for all 32,311 PriceRunner titles, while rapidfuzz needs about 20 s for a random 10,000 of them; on the 6,056 WDC titles it is 0.04 s against about 8 s. Quality on PriceRunner is low for every method, because its groups are single product models whose titles differ mostly in the model number; `idf=True` more than doubles coramatch's F1 there. `idf` lowers scores, so its best threshold is usually lower than without it. The best IDF threshold on WDC was the lowest one tried, so its optimum may be lower still. Thresholds were chosen on the same labels as the scores.

### Choosing a threshold

The default `threshold=0.85` is conservative: at 0.85 the F1 was 0.018 on PriceRunner and 0.055 on WDC multi, against 0.072 and 0.487 at their best thresholds. On all the sets above the best thresholds were between 0.2 and 0.6. Label a few hundred pairs of your own data, sweep the threshold, and try `idf=True`.

### Slot mining

`benchmarks/bench_suggest.py` runs `frequent_tokens` and `suggest_slots` on the synthetic catalog and checks the suggestions against the vocabulary the generator used:

| titles | frequent_tokens | suggest_slots | colours found | category words found | suggested values in vocabulary |
|---|---|---|---|---|---|
| 10,000 | 0.04 s | 0.04 s | 8/8 | 12/14 | 23/23 |
| 100,000 | 0.36 s | 0.68 s | 8/8 | 13/14 | 24/24 |
| 500,000 | 1.8 s | 3.6 s | 8/8 | 14/14 | 25/25 |

Brand and model tokens were never suggested as slot values. This is synthetic data; on real catalogs, review the suggestions before using them.

On real data it needs enough titles: on the small labelled sets (about 1,000 to 2,000 titles) it found almost nothing, while on the 32,311 PriceRunner titles it found colours, appliance types, brands and translations (`schwarz`/`silber`). Used as they come, without aliases or policies, those slots changed F1 by less than 0.005, so the suggestions need a human to say which words are synonyms and which to ignore.

### What the slots change

`tests/test_vs_fuzzy.py` holds hand-picked cases: variants and accessories that a token-set score rates 80 or more but that are different products, aliases and noise that must not break a real match, and one known limit (the same product described with entirely different words is not matched). They illustrate the design; they are not a measurement.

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
uv run python benchmarks/bench_vs_rapidfuzz.py     # speed and quality vs rapidfuzz (--plain: no slots)
uv run python benchmarks/eval_hf.py cameras watches # labelled public benchmarks (downloads from Hugging Face)
uv run python benchmarks/bench_suggest.py          # speed and recovery of slot mining
```

Set `CORAMATCH_PROFILE=1` to print the time spent in each phase of `deduplicate` (analysis, signatures, LSH insert, query and verify) and the number of LSH candidates to stderr.
