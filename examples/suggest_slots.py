from coramatch import ProductMatcher

models = ["golf", "polo", "passat", "tiguan", "corolla", "yaris"]
items = [{"id": f"{m}-{c}", "title": f"{m} {c} 150hp"} for m in models for c in ("red", "black", "white")]
items += [{"id": f"sedan-{m}", "title": f"sedan {m} 150hp"} for m in models]

suggestions = ProductMatcher().suggest_slots(items, min_edge=3, min_head=3, min_fanout=3)
print("slot value clusters:", [c["values"] for c in suggestions["clusters"]])
print("category candidates:", [h["token"] for h in suggestions["heads"]])
