import html

def shopify(payload, vendor_in_title=True):
    items = payload["products"] if isinstance(payload, dict) else payload
    return [
        {
            "id": p["id"],
            "title": " ".join(filter(None, [p.get("vendor") if vendor_in_title else None, p.get("title")])),
            "handle": p.get("handle"),
            "price": next((v.get("price") for v in p.get("variants", [])), None),
        }
        for p in items
    ]

def woocommerce(payload):
    out = []
    for p in payload:
        pr = p.get("prices") or {}
        minor = int(pr.get("currency_minor_unit", 2))
        price = pr.get("price")
        out.append({
            "id": p["id"],
            "title": html.unescape(p.get("name") or ""),
            "url": p.get("permalink"),
            "price": int(price) / 10**minor if price else None,
        })
    return out
    