import re
from collections import Counter, defaultdict
from itertools import combinations

from coramatch._core import Core
from coramatch.parser import _slots, _units

_TOK = re.compile(r"[^\W_]+")
_DIGIT = re.compile(r"\d")


def _tokens(text):
    return _TOK.findall(str(text or "").lower())


def _ranked(counter):
    return sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))

def _auto_bands(threshold, num_perm, target=0.97):
    for r in sorted((d for d in range(1, num_perm + 1) if num_perm % d == 0), reverse=True):
        b = num_perm // r
        if 1 - (1 - threshold ** r) ** b >= target:
            return b
    return num_perm

class ProductMatcher:
    def __init__(self, anchors=None, negative_anchors=(), noise_words=(), threshold=0.85,
                 num_perm=128, bands=None, neg_penalty=0.0, spec_penalty=0.0, idf=False,
                 slots=None, units=None, policies=None):
        if bands is None:
            bands = _auto_bands(threshold, num_perm)
        self._cfg = dict(anchors=anchors, negative_anchors=negative_anchors, noise_words=noise_words,
                         threshold=threshold, num_perm=num_perm, bands=bands, neg_penalty=neg_penalty,
                         spec_penalty=spec_penalty, idf=idf, slots=slots, units=units, policies=policies)
        self._core = Core(list((anchors or {}).items()), list(negative_anchors), list(noise_words),
                          threshold, num_perm, bands, neg_penalty, spec_penalty, idf,
                          _slots(slots) if slots else None, _units(units) if units else None,
                          list((policies or {}).items()) if (slots or units) else None)
        self._ids = []

    @staticmethod
    def _split(items, id_key, text_key):
        return [r[id_key] for r in items], [str(r.get(text_key) or "") for r in items]

    def index(self, items, id_key="id", text_key="title"):
        ids, texts = self._split(items, id_key, text_key)
        self._ids.extend(ids)
        self._core.index(texts)

    def match_batch(self, items, id_key="id", text_key="title"):
        ids, texts = self._split(items, id_key, text_key)
        return [(ids[q], self._ids[i], s) for q, i, s in self._core.match_batch(texts)]

    def deduplicate(self, items, id_key="id", text_key="title"):
        ids, texts = self._split(items, id_key, text_key)
        return [(ids[i], ids[j], s) for i, j, s in self._core.deduplicate(texts)]

    def _known(self):
        c = self._cfg
        phrases = [*(c["anchors"] or {}), *c["negative_anchors"], *c["noise_words"]]
        for vs in (c["slots"] or {}).values():
            for v in vs:
                phrases += [v, *(vs[v] if isinstance(vs, dict) else [])]
        return {g for p in phrases for g in (*_tokens(p), " ".join(_tokens(p)))}

    def frequent_tokens(self, items, id_key="id", text_key="title", min_share=0.01, top=60):
        _, texts = self._split(items, id_key, text_key)
        df, ex = Counter(), {}
        for text in texts:
            w = _tokens(text)
            for g in set(w) | {" ".join(p) for p in zip(w, w[1:])}:
                if not _DIGIT.search(g):
                    df[g] += 1
                    ex.setdefault(g, text)
        known, n = self._known(), len(texts)
        return [{"token": t, "df": c, "share": c / n, "example": ex[t]}
                for t, c in _ranked(df) if c / n >= min_share and t not in known][:top]
    
    
    def suggest_slots(self, items, id_key="id", text_key="title", min_edge=5, max_alt=15,
                      min_head=10, min_fanout=5, top=10):
        _, texts = self._split(items, id_key, text_key)
        uniq = list(dict.fromkeys(texts))
        docs = [w for w in map(_tokens, uniq) if w]
        known = self._known()
        df = Counter(t for w in docs for t in set(w))
        groups = defaultdict(set)
        for w in docs:
            if len(w) > 1:
                for i, t in enumerate(w):
                    if not _DIGIT.search(t):
                        groups[(tuple(w[:i]), tuple(w[i + 1:]))].add(t)
        edge = Counter()
        for g in groups.values():
            if 2 <= len(g) <= max_alt:
                edge.update(combinations(sorted(g), 2))
        parent = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        strong = {e: c for e, c in edge.items() if c >= min_edge and not known.intersection(e)}
        for a, b in strong:
            parent[find(a)] = find(b)
        members, evidence = defaultdict(set), Counter()
        for (a, b), c in strong.items():
            members[find(a)].update((a, b))
            evidence[find(a)] += c
        clusters = [{"values": sorted(m, key=lambda t: (-df[t], t)), "mean_df": sum(df[t] for t in m) / len(m),
                     "evidence": evidence[r]} for r, m in members.items()]
        clusters.sort(key=lambda c: (-c["mean_df"], -c["evidence"], c["values"]))
        clusters = clusters[:top]
        used = set(parent)
        first, nxt = Counter(), defaultdict(set)
        for w in docs:
            first[w[0]] += 1
            if len(w) > 1:
                nxt[w[0]].add(w[1])
        heads = [{"token": t, "count": c, "fanout": len(nxt[t])} for t, c in _ranked(first)
                 if c >= min_head and len(nxt[t]) >= min_fanout
                 and t not in known and t not in used and not _DIGIT.search(t)][:top]
        return {"clusters": clusters, "heads": heads}

    def suggest_modifiers(self, items, id_key="id", text_key="title", threshold=0.5,
                          min_count=3, top=30, examples=2, rare_df=None):
        ids, texts = self._split(items, id_key, text_key)
        toks = dict(zip(ids, map(frozenset, map(_tokens, texts))))
        df = Counter(t for s in toks.values() for t in s)
        rare = rare_df or max(2, len(toks) // 100)
        known = self._known()
        wide = ProductMatcher(**{**self._cfg, "threshold": threshold, "bands": self._cfg["num_perm"] // 2, "idf": False})
        cnt, ex = Counter(), {}
        for a, b, _ in wide.deduplicate(items, id_key, text_key):
            da, db = toks[a] - toks[b], toks[b] - toks[a]
            if bool(da) == bool(db) or len(da | db) > 2:
                continue
            if min((df[t] for t in toks[a] & toks[b]), default=rare + 1) > rare:
                continue
            for t in da | db:
                if t in known or _DIGIT.search(t):
                    continue
                cnt[t] += 1
                ex.setdefault(t, []).append((a, b))
        out = [{"token": t, "count": c, "df": df[t], "examples": ex[t][:examples]}
               for t, c in _ranked(cnt) if c >= min_count]
        return out[:top]