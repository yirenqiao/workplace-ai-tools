"""Settings in one JSON file. API keys are never stored here (see keys.py)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .errors import AIError
from .paths import data_dir

DEFAULTS = {
    "engine": "local",           # local = only this PC / auto = split by sensitivity / none = no AI
    "external_max": "public",    # highest level that may leave the PC in "auto": public | internal
    "external_lock": False,      # administrator switch: nothing ever leaves the PC
    "confirm_external": True,    # show the exact text before it is sent outside
    "provider": "",              # anthropic | openai | gemini | compatible
    "provider_model": "",
    "provider_url": "",          # only for "compatible"
    "fast_model": "",
    "deep_model": "",
    "search_model": "",          # finds texts by their meaning; small, works next to any other model
    "currency": "GBP",
    "hourly_wage": 25,
    "fiscal_start": 4,           # first month of the business year
    "minutes": {},               # feature -> minutes saved, overrides the defaults of the app
    "extra_confidential": [],    # company words that are always confidential
    "setup_done": False,
}
_CHOICES = {
    "currency": {"GBP", "USD", "EUR", "JPY", "CNY", "AUD", "CAD", "NZD", "INR", "SGD", "HKD", "CHF"},
    "engine": {"local", "auto", "none"},
    "external_max": {"public", "internal"},
    "provider": {"", "anthropic", "openai", "gemini", "compatible"},
}


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "settings.json"
        self._lock = threading.Lock()
        self._data = dict(DEFAULTS)
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            self._data.update({k: v for k, v in stored.items() if k in DEFAULTS and self._valid(k, v)})
        except (OSError, ValueError, AttributeError):
            pass  # first start, or a damaged file: the safe defaults apply

    @staticmethod
    def _valid(key: str, value) -> bool:
        if key in _CHOICES:
            return value in _CHOICES[key]
        default = DEFAULTS[key]
        if isinstance(default, bool):
            return isinstance(value, bool)
        if key == "hourly_wage":
            return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1_000_000
        if key == "fiscal_start":
            return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 12
        if key == "minutes":
            return isinstance(value, dict) and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1440 for v in value.values())
        if key == "extra_confidential":
            return isinstance(value, list) and all(isinstance(v, str) and 0 < len(v.strip()) <= 100 for v in value)
        return isinstance(value, type(default))

    def __getitem__(self, key: str):
        return self._data[key]

    def all(self) -> dict:
        return dict(self._data)

    def update(self, changes: dict) -> dict:
        for key, value in changes.items():
            if key not in DEFAULTS or not self._valid(key, value):
                raise AIError("bad_setting", name=str(key))
        with self._lock:
            self._data.update(changes)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        return self.all()
