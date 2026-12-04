from coramatch._core import Parser as _Parser


def _slots(slots):
    return [(s, [(c, list(a)) for c, a in vs.items()] if isinstance(vs, dict) else [(v, []) for v in vs])
            for s, vs in slots.items()]

def _units(units):
    return [(s, list(u)) for s, u in (units or {}).items()]

class Parser:
    def __init__(self, slots=None, units=None):
        self._p = _Parser(_slots(slots or {}), [(s, list(u)) for s, u in (units or {}).items()])

    @staticmethod
    def _out(parsed):
        ents, rest = parsed
        slots = {}
        for s, v in ents:
            slots.setdefault(s, []).append(v)
        return {"slots": slots, "name": " ".join(rest)}

    def parse(self, text):
        return self._out(self._p.parse(str(text or "")))

    def parse_batch(self, texts):
        return [self._out(p) for p in self._p.parse_batch([str(t or "") for t in texts])]