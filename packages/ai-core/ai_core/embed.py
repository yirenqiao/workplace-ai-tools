"""Finding texts by their meaning: 「ホテル代はいくらまで」 finds the clause about 宿泊費.

A second, small llama.cpp process next to the language model (about 0.6 GB of memory). Everything stays on this PC.
Vectors are kept short (Matryoshka: the first 256 numbers) and stored as float32.
"""
from __future__ import annotations

import math
import os
import threading
from array import array
from collections.abc import Iterable

import httpx

from . import catalog
from .errors import AIError
from .runtime import LlamaRuntime, client
from .settings import Settings

BATCH = 16
MAX_CHARS = 1800        # longer texts are cut; the context holds 2,048 tokens
_product = getattr(math, "sumprod", None) or (lambda a, b: sum(x * y for x, y in zip(a, b)))       # sumprod: Python 3.12


class Embedder(LlamaRuntime):
    LOG = "llama-search.log"

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self._begin = threading.Lock()

    @staticmethod
    def _options(mode: str, has_gpu: bool, ctx: int) -> list[str]:
        # Half of the cores, no waiting in a loop, low priority. With the usual settings two llama.cpp processes that work at the
        # same time wait for each other's threads: on 4 cores both fell from 9 tokens a second to almost nothing.
        return ["--embedding", "-c", "2048", "-b", "2048", "-ub", "2048", "-np", "1", "-t", str(max(1, (os.cpu_count() or 2) // 2)), "--poll", "0", "--prio", "-1"]

    def available(self) -> bool:
        """Chosen, on the disk, and AI is not switched off."""
        model = self.settings["search_model"]
        if not model or self.settings["engine"] == "none":
            return False
        try:
            return self.installed() and catalog.installed(catalog.get(model))
        except AIError:
            return False

    def _vectors(self, texts: list[str]) -> list[array]:
        model = self.settings["search_model"]
        with self._begin:
            self.start(model)
        dims, out = catalog.get(model)["dims"], []
        try:
            with client(300) as http:
                for i in range(0, len(texts), BATCH):
                    r = http.post(self._url + "/v1/embeddings", json={"input": texts[i:i + BATCH]}, headers={"Authorization": f"Bearer {self._key}"})
                    if r.status_code != 200:
                        raise AIError("model_error", status=r.status_code)
                    for row in sorted(r.json()["data"], key=lambda x: x["index"]):
                        v = array("f", row["embedding"][:dims])
                        length = math.sqrt(_product(v, v)) or 1.0
                        out.append(array("f", (x / length for x in v)))
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise AIError("model_crashed", model=self.model_id) from exc
        return out

    def documents(self, rows: Iterable[tuple[str, str]]) -> list[array]:
        """rows: (title, text)"""
        shape = catalog.get(self.settings["search_model"])["document"]
        return self._vectors([shape.replace("{title}", t or "none").replace("{text}", x[:MAX_CHARS]) for t, x in rows])

    def query(self, text: str) -> array:
        return self._vectors([catalog.get(self.settings["search_model"])["query"].replace("{text}", text[:MAX_CHARS])])[0]


def similarity(a: array, b: array) -> float:
    return _product(a, b)
