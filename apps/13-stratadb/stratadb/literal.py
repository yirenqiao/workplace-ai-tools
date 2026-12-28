"""The letters of a question: when two of them are literally the same, and in which language they are."""
from __future__ import annotations

import re
import unicodedata

_KANA, _HAN = re.compile(r"[ぁ-んァ-ヶ]"), re.compile(r"[一-龥々]")


def normal(text: str) -> str:
    """The form in which two questions count as literally the same: capital letters, spaces and the mark at the end do not matter."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[\s\u3000]+", " ", text).strip()
    text = re.sub(r"(?<=[^\x00-\x7f]) | (?=[^\x00-\x7f])", "", text)
    return re.sub(r"[。．.!?！？、,\s]+$", "", text)


def language(text: str, hint: str = "en") -> str:
    """hint = the language of the screen: Chinese characters alone may be Japanese as well."""
    if _KANA.search(text):
        return "ja"
    if _HAN.search(text):
        return hint if hint in ("ja", "zh") else "zh"
    return "en" if re.search(r"[A-Za-z]{2}", text) else hint
