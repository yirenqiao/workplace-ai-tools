"""Kinds of weak points, how grave each one usually is, and which rule of ZAP looks for it.

The number is the CVSS v3.1 base score, calculated here from the vector (formula: FIRST, "Common Vulnerability Scoring System v3.1:
Specification Document", section 7.1). The vectors stand for the usual case of a kind; a person who knows the system may see it differently.
"""
from __future__ import annotations

_W = {"AV": {"N": .85, "A": .62, "L": .55, "P": .2}, "AC": {"L": .77, "H": .44}, "UI": {"N": .85, "R": .62}, "C": {"H": .56, "L": .22, "N": 0}, "I": {"H": .56, "L": .22, "N": 0}, "A": {"H": .56, "L": .22, "N": 0}}
_PR = {"U": {"N": .85, "L": .62, "H": .27}, "C": {"N": .85, "L": .68, "H": .5}}


def _up(x: float) -> float:
    """Rounded up to one digit, the way the specification does it (appendix A), so that every computer gets the same."""
    n = round(x * 100000)
    return n / 100000 if n % 10000 == 0 else (n // 10000 + 1) / 10


def cvss(vector: str) -> float:
    v = dict(p.split(":") for p in vector.split("/"))
    loss = 1 - (1 - _W["C"][v["C"]]) * (1 - _W["I"][v["I"]]) * (1 - _W["A"][v["A"]])
    wide = v["S"] == "C"
    impact = 7.52 * (loss - .029) - 3.25 * (loss - .02) ** 15 if wide else 6.42 * loss
    if impact <= 0:
        return 0.
    ease = 8.22 * _W["AV"][v["AV"]] * _W["AC"][v["AC"]] * _PR[v["S"]][v["PR"]] * _W["UI"][v["UI"]]
    return _up(min((1.08 if wide else 1) * (impact + ease), 10))


_EASY = "AV:N/AC:L/PR:N/UI:N/S:U/"
_LURE = "AV:N/AC:L/PR:N/UI:R/S:C/"
_HARD = "AV:N/AC:H/PR:N/UI:R/S:U/"
VECTORS = {
    "command": _EASY + "C:H/I:H/A:H", "sqli": _EASY + "C:H/I:H/A:H", "password": _EASY + "C:H/I:H/A:N", "traversal": _EASY + "C:H/I:N/A:N", "leftover": _EASY + "C:H/I:N/A:N",
    "access": "AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N", "xss": _LURE + "C:L/I:L/A:N", "library": _LURE + "C:L/I:L/A:N", "personal": _EASY + "C:L/I:N/A:N", "error": _EASY + "C:L/I:N/A:N", "listing": _EASY + "C:L/I:N/A:N", "crash": _EASY + "C:N/I:N/A:L",
    "transport": "AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:L/A:N", "redirect": _LURE + "C:N/I:L/A:N", "crlf": _LURE + "C:N/I:L/A:N", "csrf": "AV:N/AC:L/PR:N/UI:R/S:U/C:N/I:L/A:N", "cors": "AV:N/AC:L/PR:N/UI:R/S:U/C:L/I:N/A:N",
    "version": "AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N", "inside": "AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N", "headers": _HARD + "C:N/I:L/A:N", "cookie": _HARD + "C:L/I:N/A:N", "url_secret": _HARD + "C:L/I:N/A:N"}
SCORES = {k: cvss(v) for k, v in VECTORS.items()}
RISK = {3: 7.5, 2: 5.0, 1: 3.0, 0: 0.0}          # a rule of ZAP that this table does not know: the middle of the class that ZAP itself gives
CWE = {"sqli": 89, "command": 78, "password": 521, "traversal": 22, "leftover": 538, "access": 639, "xss": 79, "library": 1395, "personal": 359, "error": 209, "listing": 548, "crash": 248, "transport": 319, "redirect": 601, "crlf": 113, "csrf": 352, "cors": 942, "version": 200, "inside": 200, "headers": 693, "cookie": 1004, "url_secret": 598}

# how sure -> what share of the score counts
SURE = {"sure": 1.0, "likely": .9, "unsure": .6}
BLIND = 1.0          # added when the watch was tried and did not notice: nobody would come and say that it happens


def rank(kind: str, verdict: str, blind: bool = False, risk: int = 0) -> dict:
    """What to do first. Every number that goes into it is given back, so that the page can show the sum."""
    base = SCORES.get(kind, RISK.get(risk, 0.0))
    if verdict not in SURE or not base:
        return {"base": base, "share": 0, "blind": 0, "score": 0.0, "when": "none"}
    score = min(10.0, round(base * SURE[verdict] + (BLIND if blind else 0) + 1e-9, 1))
    return {"base": base, "share": SURE[verdict], "blind": BLIND if blind else 0, "score": score, "when": "now" if score >= 7 else "month" if score >= 4 else "later"}


_RULES = {
    "sqli": (40018, 40019, 40020, 40021, 40022, 40024, 40027, 40033, 90018), "command": (90020, 90019, 90035, 90036, 90037, 40009, 90023, 90017, 7, 20018, 10048, 40043, 40045, 40047, 90021, 90029, 40048), "xss": (40012, 40014, 40016, 40017, 40026, 10031),
    "traversal": (6, 40046, 90034), "redirect": (20019, 10028), "leftover": (40035, 10095, 40028, 40029, 40032, 40034, 40042, 10045, 41, 42, 10099, 90030, 10057, 40044), "listing": (0, 10033), "error": (90022, 10023, 10056, 40008), "inside": (2, 10027, 10039, 10052, 10096, 10094),
    "personal": (10062, 10044, 10050, 10097), "headers": (10038, 10020, 10021, 10055, 10063, 10015, 90003, 90004, 10019, 10017, 90011, 10030, 10098000), "cookie": (10010, 10011, 10054, 10029, 90033, 10012), "csrf": (10202, 20012), "cors": (10098, 40040), "library": (10003, 10115), "crlf": (40003,),
    "crash": (30001, 30002), "version": (10036, 10037, 10061, 10009, 10034), "transport": (10035, 10040, 10041, 10042, 10047, 10106, 10105), "url_secret": (10024, 10025, 3)}
KIND_OF = {str(n): kind for kind, ids in _RULES.items() for n in ids}
# correct as an observation, but nothing that has to be repaired
NOTICES = {"10104", "10109", "10111", "10112", "10113", "10116", "10049", "10094", "10030", "90011", "10031", "10110", "90004", "10063", "50001", "50003", "60000", "60001", "40025", "10017"}
_BY_CWE = {"89": "sqli", "78": "command", "94": "command", "79": "xss", "22": "traversal", "601": "redirect", "538": "leftover", "548": "listing", "209": "error", "550": "error", "693": "headers", "1021": "headers", "1004": "cookie", "614": "cookie", "1275": "cookie", "352": "csrf", "942": "cors", "1104": "library", "1395": "library", "113": "crlf", "319": "transport", "598": "url_secret", "497": "version"}


def kind_of(plugin: str, cwe: str = "") -> str:
    return KIND_OF.get(plugin) or _BY_CWE.get(str(cwe), "other")
