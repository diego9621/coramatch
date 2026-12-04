"""Shows, for hand-picked title pairs, the rapidfuzz score and whether coramatch matches them.

Usage: python examples/vs_fuzzy.py
"""
from rapidfuzz import fuzz

from coramatch import ProductMatcher

SLOTS = {
    "category": {"phone": ["smartphone", "mobile"], "case": ["cover"], "charger": ["adapter"]},
    "color": ["black", "white", "red"],
    "noise": ["new", "free shipping"],
}
MATCHER = dict(slots=SLOTS, units={"storage": ["gb"]}, policies={"category": "require", "noise": "ignore"}, threshold=0.7)

CASES = [
    ("different products", "Kavo12 Phone Black 128GB", "Kavo12 Phone Black 256GB"),
    ("different products", "Kavo12 Phone Black 128GB", "Kavo12 Phone White 128GB"),
    ("different products", "Kavo12 Black Phone", "Kavo12 Black Case"),
    ("different products", "Kavo12 Phone Black Charger", "Kavo12 Phone Black"),
    ("same product", "Kavo12 Smartphone Black 128GB", "Kavo12 Mobile Black 128 GB"),
    ("same product", "Kavo12 Phone Black 128GB NEW Free Shipping", "Black Kavo12 Phone 128gb"),
    ("same product", "Kavo12 Phone Black 128GB", "Black Kavo 12 128 GB Mobile Handset"),
]

print(f"{'truth':<19} {'rapidfuzz':>9} {'coramatch':>10}   titles")
for truth, a, b in CASES:
    match = bool(ProductMatcher(**MATCHER).deduplicate([{"id": 0, "title": a}, {"id": 1, "title": b}]))
    print(f"{truth:<19} {fuzz.token_set_ratio(a, b):>9.0f} {'match' if match else 'no match':>10}   {a}  |  {b}")
