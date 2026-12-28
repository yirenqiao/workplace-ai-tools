"""Passwords in the code are never shown and never given to a model. Only the downloaded program keeps them."""
from __future__ import annotations

import re

NAME = re.compile(r"pass(?!ed|age)|pwd|パスワード|暗証", re.I)
STARS = "＊＊＊"
_WAYS = (
    re.compile(r'(\w*(?:pass(?!ed|age)|pwd|パスワード|暗証)\w*(?:\s+As\s+\w+)?\s*:?=\s*)"(?:[^"]|"")+"', re.I),         # PASS = "…", Password:="…"
    re.compile(r'(\b(?:Un)?Protect\b\s*\(?\s*)"(?:[^"]|"")+"', re.I))
_INSIDE = re.compile(r'((?:Pwd|Password)\s*=\s*)[^;"]+', re.I)         # "Driver=…;Pwd=…;" in a connection text


def mask(text: str) -> str:
    for way in _WAYS:
        text = way.sub(rf'\1"{STARS}"', text)
    return re.sub(r'"(?:[^"\n]|"")*"', lambda m: _INSIDE.sub(rf"\1{STARS}", m[0]), text)
