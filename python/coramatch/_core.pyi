class Core:
    def __init__(
        self,
        anchors: list[tuple[str, float]],
        negatives: list[str],
        noise: list[str],
        threshold: float = 0.85,
        num_perm: int = 128,
        bands: int = 16,
        neg_penalty: float = 0.0,
        spec_penalty: float = 0.0,
        idf: bool = False,
        slots: list[tuple[str, list[tuple[str, list[str]]]]] | None = None,
        units: list[tuple[str, list[str]]] | None = None,
        policies: list[tuple[str, str]] | None = None,
    ) -> None: ...
    def index(self, texts: list[str]) -> None: ...
    def match_batch(self, texts: list[str]) -> list[tuple[int, int, float]]: ...
    def deduplicate(self, texts: list[str]) -> list[tuple[int, int, float]]: ...

class Parser:
    def __init__(
        self,
        slots: list[tuple[str, list[tuple[str, list[str]]]]],
        units: list[tuple[str, list[str]]] = ...,
    ) -> None: ...
    def parse(self, text: str) -> tuple[list[tuple[str, str]], list[str]]: ...
    def parse_batch(self, texts: list[str]) -> list[tuple[list[tuple[str, str]], list[str]]]: ...
