from coramatch import Parser


def test_parse():
    p = Parser(slots={"brand": ["apple"], "color": {"red": ["crimson"]}, "category": {"floor lamp": ["floor lamps"]}},
               units={"length": ["cm"], "storage": ["gb"]})
    assert p.parse("Floor Lamps Aura Crimson 60cm") == {
        "slots": {"category": ["floor lamp"], "color": ["red"], "length": ["60cm"]}, "name": "aura"}
    r = p.parse("Apple iPhone 15 256 GB Crimson - New")
    assert r["slots"] == {"brand": ["apple"], "storage": ["256gb"], "color": ["red"]}
    assert r["name"] == "iphone 15 new"