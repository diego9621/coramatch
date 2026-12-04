from coramatch import ProductMatcher

def test_suggest_modifiers():
    models = ["golf", "polo", "passat", "tiguan", "corolla", "yaris"]
    items = [{"id": t, "title": t} for m in models for t in (f"{m} black", f"{m} black floormats")]
    r = ProductMatcher(num_perm=128, bands=64).suggest_modifiers(items)
    assert [(s["token"], s["count"], s["df"]) for s in r] == [("floormats", 6, 6)]
def test_frequent_tokens():
    items = [{"id": i, "title": f"floor lamp v{i}x"} for i in range(5)] + [{"id": 9, "title": "other thing"}]
    r = ProductMatcher().frequent_tokens(items)
    assert [(x["token"], x["df"]) for x in r[:3]] == [("floor", 5), ("floor lamp", 5), ("lamp", 5)]

def test_ranking_is_deterministic():
    items = [{"id": i, "title": t} for i, t in enumerate(["b x", "a x", "c x", "b y", "a y"])]
    r = ProductMatcher().frequent_tokens(items, min_share=0.0)
    assert [x["token"] for x in r][:3] == ["x", "a", "b"]


def _cars():
    models = ["golf", "polo", "passat", "tiguan", "corolla", "yaris"]
    items = [{"id": f"{m}-{c}", "title": f"{m} {c} 150hp"} for m in models for c in ("red", "black", "white")]
    return items + [{"id": f"s{m}", "title": f"sedan {m} 150hp"} for m in models]


def test_suggest_slots():
    r = ProductMatcher().suggest_slots(_cars(), min_edge=3, min_head=3, min_fanout=3)
    assert r["clusters"][0]["values"] == ["black", "red", "white"]
    assert "sedan" in {h["token"] for h in r["heads"]}


def test_suggest_slots_skips_known():
    m = ProductMatcher(slots={"color": ["red", "black", "white"]})
    assert not any("red" in c["values"] for c in m.suggest_slots(_cars(), min_edge=3)["clusters"])
