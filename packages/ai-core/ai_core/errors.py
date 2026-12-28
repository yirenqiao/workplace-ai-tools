"""One error type for everything the user may see.

Code raises ``AIError("code", key=value)``. The text itself lives in ``locales/*.json`` under
``error.<code>``, so every message exists in every language.
"""
from __future__ import annotations


class AIError(RuntimeError):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params

    def as_dict(self) -> dict:
        return {"code": self.code, "params": self.params}
