from coramatch import extractors


def test_shopify():
    p = {"products": [{"id": 1, "title": "AirPods Pro 2", "vendor": "Apple", "variants": [{"price": "249.00"}]}]}
    r = extractors.shopify(p)
    assert r[0]["title"] == "Apple AirPods Pro 2" and r[0]["price"] == "249.00"


def test_woocommerce():
    p = [{"id": 2, "name": "Cable &#8211; USB-C &amp; Lightning", "prices": {"price": "1999", "currency_minor_unit": 2}}]
    r = extractors.woocommerce(p)
    assert r[0]["title"] == "Cable – USB-C & Lightning" and r[0]["price"] == 19.99