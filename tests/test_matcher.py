import pytest
from coramatch import ProductMatcher

A = {"id": "a", "title": "Apple AirPods Pro (2nd generation) with MagSafe USB-C - New!"}
B = {"id": "b", "title": "AirPods Pro 2 USB C White | Free Shipping"}
T = {"id": "t", "title": "Apple AirPods Pro 2 Silicone Case - White"}


def mk(**kw):
    return ProductMatcher(
        anchors={"apple": 3.0, "airpods pro": 3.5, "usb-c": 2.0},
        negative_anchors=["case", "cover"],
        noise_words=["new", "free shipping"],
        threshold=0.3, num_perm=128, bands=64, **kw,
    )


def test_match_batch_skips_trap():
    m = mk()
    m.index([A, T])
    assert [(q, i) for q, i, _ in m.match_batch([B])] == [("b", "a")]


def test_deduplicate():
    assert {(a, b) for a, b, _ in mk().deduplicate([A, B, T])} == {("a", "b")}


def test_bad_bands():
    with pytest.raises(ValueError):
        ProductMatcher(num_perm=128, bands=15)

def test_spec_guard():
    items = [{"id": i, "title": t} for i, t in enumerate(["Desk Lamp Aura 50cm", "Desk Lamp Aura 80cm", "Desk Lamp Aura"])]
    m = ProductMatcher(threshold=0.3, num_perm=128, bands=64)
    assert {(a, b) for a, b, _ in m.deduplicate(items)} == {(0, 2), (1, 2)}

def test_auto_bands():
    from coramatch.matcher import _auto_bands
    assert _auto_bands(0.85, 128) == 16
    assert _auto_bands(0.7, 128) == 32
    assert _auto_bands(0.5, 128) == 64
    assert ProductMatcher(threshold=0.7)._cfg["bands"] == 32