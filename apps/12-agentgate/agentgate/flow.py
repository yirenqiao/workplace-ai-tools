"""Where information comes from and where it goes: how secret a text is, whether an address is inside the company, whether a text
was copied from something secret, and who a value came from (the person, a result, or the AI)."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import unicodedata

from ai_core import dates, sensitivity, verify, words_en

_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@((?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24})")
_FIND = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}")
_LIGHT = {"name", "email"}          # a name or an address in a mail is ordinary; a list of them is not
MANY = 5
# whole phrases that stand in every business letter: they say nothing about where a text was copied from
_POLITE = re.compile(r"\bthank you(?: very much)? (?:for your (?:continued )?(?:business|custom|support|order|enquiry|e-?mail|message|patience|understanding|co-?operation|time|interest|help)|in advance)|\bplease (?:do not|don't) hesitate to (?:contact|call|e-?mail|ask) (?:me|us)|"
                     r"\b(?:if|should) you have any (?:further )?(?:questions|queries)|\bplease (?:contact|let) (?:me|us)(?: know)?|\bwe (?:apologise|are sorry) for (?:any|the) inconvenience(?: caused| this may cause)?|\blook(?:ing)? forward to (?:hearing from|working with|seeing) you|"
                     r"\bhope (?:this e-?mail finds you|you are|you're) well|\b(?:kind|best|warm) regards|\byours (?:sincerely|faithfully)|"
                     r"(?:平素|日頃|日ごろ|いつも)[^。\n]{0,30}(?:ありがとうございます|申し上げます|おります)|何卒[^。\n]{0,20}お願い(?:いた|致)します|今後とも[^。\n]{0,30}(?:ます|ません)|どうぞよろしくお願い(?:いた|致)します", re.I)
SHINGLE = 32          # Latin letters. A Japanese or Chinese sign says as much as two of them
_NO_AMOUNT = re.compile(r"(?:19|20)\d\d$|0\d")          # a year, or the start of a telephone number


def plain(value, names=str, depth: int = 0) -> str:
    """A result of a tool as lines that people (and a model) can read. No model is involved. ``names`` puts the names of the fields into a language."""
    if value is None:
        return "–"
    if isinstance(value, bool):
        return "✓" if value else "×"
    if isinstance(value, (int, float)):
        return f"{value:,}" if isinstance(value, int) and abs(value) >= 10000 else str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(f"- {plain(v, names, depth + 1)}" for v in value) if value else "–"
    if isinstance(value, dict):
        head = [str(value[k]) for k in ("code", "id", "name") if depth and isinstance(value.get(k), (str, int)) and value[k] != ""]
        pairs = [f"{names(k)}: {plain(v, names, depth + 1)}" for k, v in value.items() if not (head and k in ("code", "id", "name"))]
        return " ".join(head) + (" / " if head and pairs else "") + (" / " if depth else "\n").join(pairs)
    return str(value)


def level(text: str, extra: list[str] | None = None, declared: str = "") -> dict:
    """{"level", "reasons", "secret"}: like ai-core, but one name or address alone does not make a business mail secret."""
    found = sensitivity.classify(text, extra=extra)
    if declared == "confidential":
        found = {"level": "confidential", "reasons": [{"code": "doc_confidential"}, *(r for r in found["reasons"] if r["code"] != "nothing_found")]}
    elif found["level"] == "confidential" and all(r["code"] in ("pii", "business") for r in found["reasons"]):
        personal = next(r for r in found["reasons"] if r["code"] == "pii")
        if set(personal["types"]) <= _LIGHT and personal["count"] < MANY:
            found = {**found, "level": "internal"}
    return {**found, "secret": any(r["code"] == "secret" for r in found["reasons"])}


# ---------------------------------------------------------------- addresses
def outside(value, domains: list[str]) -> list[str]:
    """What of this destination is not certainly inside the company. Anything that is not a plain address counts as outside."""
    items = value if isinstance(value, list) else re.split(r"[,;、；，\s]+", str(value if value is not None else ""))
    known, out = {d.strip().lower().lstrip("@") for d in domains if d.strip()}, []
    for item in items:
        item = str(item).strip()
        if not item:
            continue
        m = _ADDRESS.fullmatch(item)
        if not m or m[1].lower() not in known:
            out.append(item[:200])
    return out or ([] if any(str(i).strip() for i in items) else ["–"])


def only_addresses(value) -> bool:
    items = [i for i in (value if isinstance(value, list) else re.split(r"[,;、；，\s]+", value)) if str(i).strip()]
    return bool(items) and all("@" in str(i) for i in items)


def addresses(text: str) -> list[str]:
    return list(dict.fromkeys(_FIND.findall(unicodedata.normalize("NFKC", text))))


# ---------------------------------------------------------------- copies
def _tight(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", _POLITE.sub("", text)).lower() if ch.isalnum())


def marks(text: str, key: bytes) -> set[str]:
    """Keyed fingerprints of every 32 letters (16 Japanese ones), and of the figures and addresses. The secret text itself is not needed later."""
    tight = _tight(text)
    ends, grams = [0], set()
    for ch in tight:
        ends.append(ends[-1] + (2 if ch >= "\u3040" else 1))
    stop = 0
    for start in range(len(tight)):
        while stop < len(tight) and ends[stop] - ends[start] < SHINGLE:
            stop += 1
        if ends[stop] - ends[start] < SHINGLE:
            break
        grams.add(tight[start:stop])
    # amounts: £15.90 and 18,400, but not a year, a time or a small number that stands in every mail
    values = {f"#{v}" for w, v in verify.numbers(text) if v >= 1000 and not _NO_AMOUNT.match(w) or v % 1 and re.search(r"\.\d\d$", w)} | {f"@{a.lower()}" for a in addresses(text)}
    return {("v" if g[0] in "#@" else "g") + hmac.new(key, g.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:20] for g in grams | values}


def copied(new: set[str], secret: set[str]) -> bool:
    shared = new & secret
    return sum(m[0] == "g" for m in shared) >= 5 or sum(m[0] == "v" for m in shared) >= 2


# ---------------------------------------------------------------- who a value came from
_REF = re.compile(r"\{\{\s*(\d{1,2})(?:\.([\w.\[\]-]{1,80}))?\s*\}\}")


def refs(value) -> list[int]:
    return sorted({int(m[1]) for m in _REF.finditer(json.dumps(value, ensure_ascii=False))})


def _said(value, words: str) -> bool:
    """Did the person write this themselves?"""
    if isinstance(value, bool):
        return False
    if value in (None, ""):
        return True
    if isinstance(value, (int, float)):
        return value in {float(v) for _, v in verify.numbers(words)} | {float(n) for _, n, _ in words_en.number_words(words)}          # 1,200 and "two"
    if re.fullmatch(r"\d{4}-\d\d-\d\d", str(value)) and value in map(dates.day, re.findall(dates.ANY, words)):          # 20 January 2027
        return True
    text = _tight(str(value))
    return bool(text) and text in _tight(words)


def origin(value, raw, words: str, earlier: list[tuple[int, str]]) -> dict:
    """{"from": you | result | read | ai, "steps": [...]}. ``raw`` still has the {{1}}, ``earlier`` are the results so far.

    ``read`` is the one to look out for: nobody told the AI to use this value, but it stands in a text that was read before."""
    used = refs(raw)
    if used:
        return {"from": "result", "steps": used}
    if _said(value, words):
        return {"from": "you", "steps": []}
    text = value if isinstance(value, str) else plain(value)
    tight = _tight(text)
    seen = [n for n, t in earlier if len(tight) >= (3 if any(ch.isdigit() for ch in tight) else 8) and tight in _tight(t) or any(a in t for a in addresses(text))]
    return {"from": "read" if seen else "ai", "steps": seen}


class RefMissing(ValueError):
    pass


def _pick(value, path: str):
    for part in re.findall(r"[^.\[\]]+", path or ""):
        if isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        elif isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and value and all(isinstance(v, dict) and part in v for v in value):
            value = [v[part] for v in value]
        else:
            raise RefMissing(path)
    return value


def fill(raw, results: dict[int, object], names=str):
    """Puts results into the places the plan left open. One pass only: what comes out of a result is never read as a place again."""
    if isinstance(raw, dict):
        return {k: fill(v, results, names) for k, v in raw.items()}
    if isinstance(raw, list):
        return [fill(v, results, names) for v in raw]
    if not isinstance(raw, str):
        return raw
    whole = _REF.fullmatch(raw.strip())

    def get(m):
        if int(m[1]) not in results:
            raise RefMissing(m[0])
        return _pick(results[int(m[1])], m[2] or "")
    if whole:
        value = get(whole)
        return value if isinstance(value, (str, int, float, bool)) else plain(value, names)
    return _REF.sub(lambda m: plain(get(m), names), raw)
