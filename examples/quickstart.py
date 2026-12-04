from coramatch import Parser, ProductMatcher

matcher = ProductMatcher(
    slots={
        "category": {"phone": ["smartphone", "mobile"], "case": ["cover"]},
        "color": ["black", "white", "red"],
    },
    units={"storage": ["gb", "tb"]},
    policies={"category": "require"},
    threshold=0.7,
)

catalog = [
    {"id": 1, "title": "Samsung Galaxy S24 256GB Black Smartphone"},
    {"id": 2, "title": "Galaxy S24 Samsung 256 GB Black Mobile"},
    {"id": 3, "title": "Samsung Galaxy S24 Black Cover"},
    {"id": 4, "title": "Samsung Galaxy S24 128GB Black Smartphone"},
]

print("duplicates:", matcher.deduplicate(catalog))

matcher.index(catalog[:1])
print("cross-catalog:", matcher.match_batch([{"id": "x", "title": "S24 Samsung Galaxy 256 GB Black Mobile"}]))

print(Parser({"category": {"phone": ["smartphone"]}, "color": ["black"]}, {"storage": ["gb"]}).parse(
    "Samsung Galaxy S24 256 GB Black Smartphone"))
