"""Cases a plain fuzzy score gets wrong and slot-aware matching gets right (and one it does not).

The cases are hand-picked illustrations of what the slots are for, not a measurement: see
benchmarks/ for numbers. rapidfuzz is a dev dependency only.
"""
import pytest

from coramatch import ProductMatcher

fuzz = pytest.importorskip("rapidfuzz.fuzz")

SLOTS = {
    "category": {"phone": ["smartphone", "mobile"], "case": ["cover"], "charger": ["adapter"]},
    "color": ["black", "white", "red"],
    "noise": ["new", "free shipping"],
}
CONFIG = dict(slots=SLOTS, units={"storage": ["gb"]}, policies={"category": "require", "noise": "ignore"},
              threshold=0.7)


def coramatch_matches(a, b):
    items = [{"id": 0, "title": a}, {"id": 1, "title": b}]
    return bool(ProductMatcher(**CONFIG).deduplicate(items))


def fuzzy(a, b):
    return fuzz.token_set_ratio(a, b)


@pytest.mark.parametrize("a, b", [
    ("Kavo12 Phone Black 128GB", "Kavo12 Phone Black 256GB"),    # storage differs
    ("Kavo12 Phone Black 128GB", "Kavo12 Phone White 128GB"),    # colour differs
    ("Kavo12 Black Phone", "Kavo12 Black Case"),                 # product vs accessory
    ("Kavo12 Phone Black Charger", "Kavo12 Phone Black"),        # accessory mentioned in title
])
def test_variants_fool_fuzzy_but_not_slots(a, b):
    assert fuzzy(a, b) >= 80
    assert not coramatch_matches(a, b)


@pytest.mark.parametrize("a, b", [
    ("Kavo12 Smartphone Black 128GB", "Kavo12 Mobile Black 128 GB"),            # alias + unit spacing
    ("Kavo12 Phone Black 128GB NEW Free Shipping", "Black Kavo12 Phone 128gb"),  # noise + order
])
def test_aliases_and_noise_do_not_break_matches(a, b):
    assert coramatch_matches(a, b)


def test_known_limit_different_wording_is_not_matched():
    """Same product described with entirely different words is out of reach for token overlap."""
    a, b = "Kavo12 Phone Black 128GB", "Black Kavo 12 128 GB Mobile Handset"
    assert not coramatch_matches(a, b)
