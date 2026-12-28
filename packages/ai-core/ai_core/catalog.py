"""Model and runtime catalogs (plain JSON files next to this module)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .errors import AIError
from .paths import models_dir

_HERE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads((_HERE / "model_catalog.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def runtime() -> dict:
    return json.loads((_HERE / "runtime_catalog.json").read_text(encoding="utf-8"))


def models() -> list[dict]:
    return load()["models"]


def search_models() -> list[dict]:
    """Small models that turn a text into numbers, so that texts with the same meaning can be found."""
    return load().get("search_models", [])


def get(model_id: str) -> dict:
    for model in (*models(), *search_models()):
        if model["id"] == model_id:
            return model
    raise AIError("unknown_model", model=str(model_id)[:80])


def model_path(model: dict) -> Path:
    """The file llama.cpp has to open (for split models it finds the other parts itself)."""
    return models_dir() / model["files"][0]["name"]


def installed(model: dict) -> bool:
    """Complete on disk. A finished download was hash-checked before it got its final name."""
    folder = models_dir()
    for item in model["files"]:
        try:
            if (folder / item["name"]).stat().st_size != item["size"]:
                return False
        except OSError:
            return False
    return True
