"""What the plain-code checks and the search need to know about English: word stems, small words, numbers in words."""
from __future__ import annotations

import re

STOP = frozenset(
    "a an the and or but if then than so of to in on at by for with from into onto over under about as per via is are was were be been being am "
    "it its it's this that these those there here what how when where which who whom whose why do does did done doing have has had having can could "
    "will would shall should may might must i you he she we they me him her us them my your his our their mine yours ours please tell let get got "
    "not no yes any all each every some such own same other another more most less least very just only also too up down out off again still yet".split())
_KEEP = {"us", "bus", "gas", "vat", "its", "this", "news", "series", "status", "access", "process", "address", "business", "wireless", "always", "lens", "canvas", "bonus", "campus", "virus",
         "during", "string", "thing", "something", "anything", "nothing", "everything", "morning", "evening", "king", "ring", "spring", "wing", "bring", "ceiling", "building", "need", "speed", "feed", "seed", "red", "bed",
         "hundred", "used", "united", "limited", "embed", "shed", "is", "as", "was", "has", "does", "yes", "less", "unless", "across", "loss", "class", "press", "pass", "miss", "boss", "cross", "gross", "express", "wage", "analysis", "basis"}
_VOWEL = re.compile(r"[aeiouy]")


def joined(text: str) -> str:
    """Wi-Fi -> WiFi, e-mail -> email: people write both, and they have to count as one word."""
    return re.sub(r"\b(wi|e)-(?=[a-z])", r"\1", text, flags=re.I)


def stem(word: str) -> str:
    """travelled, travelling, travels -> travel; policies -> policy; expenses -> expens. Light on purpose: it only has to be the same for both sides."""
    w = word
    if len(w) < 4 or w in _KEEP or not w.isascii() or not w.isalpha():
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("sses"):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for end in ("ing", "ed"):
        if w.endswith(end) and len(w) - len(end) >= 3 and w not in _KEEP and _VOWEL.search(w[:-len(end)]):
            w = w[:-len(end)]
            if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "sz":        # planned -> plan, but process(ed) and buzz(ed)
                w = w[:-1]
            break
    if w.endswith("ly") and len(w) > 5:
        w = w[:-2]
    if w.endswith("ie"):
        w = w[:-2] + "y"
    return w[:-1] if w.endswith("e") and len(w) > 4 else w        # expense/expens(ing), claim/claim(ed)


SMALL = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_ONE = "|".join([*SMALL, *TENS])
NUMBER_WORDS = re.compile(rf"\b(?P<a>{_ONE}|an?(?=[ -](?:hundred|thousand|dozen|fortnight)))(?:[ -](?P<b>{'|'.join(list(SMALL)[1:10])})\b)?(?:[ -](?P<c>hundred|thousand|dozen))?\b", re.I)
_BIG = {"hundred": 100, "thousand": 1000, "dozen": 12}
UNIT = re.compile(r"(?:[ -](?:working|business|calendar|consecutive|full|whole|clear|more|other|different))?[ -]"
                  r"(?:days?|weeks?|months?|years?|hours?|minutes?|seconds?|nights?|quarters?|people|persons?|staff|members?|employees|pounds?|dollars?|pence|cents?|times|per ?cent|percent|copies|pages|items|characters|digits|miles|km|devices?|quotes?|quotations?|signatures?|approvers?)\b", re.I)


def number_words(text: str) -> list[tuple[str, int, bool]]:
    """(as written, value, whether something is counted with it): "twenty-one days" -> 21, True; "one of them" -> 1, False"""
    out = []
    for m in NUMBER_WORDS.finditer(text):
        a = m["a"].lower()
        n = 1 if a in ("a", "an") else SMALL.get(a, TENS.get(a, 0))
        if m["b"] and a in TENS:
            n += SMALL[m["b"].lower()]
        elif m["b"]:            # "one two": no number at all
            continue
        if m["c"]:
            n *= _BIG[m["c"].lower()]
        out.append((m.group(), n, bool(UNIT.match(text, m.end()))))
    return out


MONTHS = {m: i for i, names in enumerate(("january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul", "august aug", "september sept sep",
                                          "october oct", "november nov", "december dec"), 1) for m in names.split()}
# "may" and "march" are verbs as well: as a month they are written with a capital letter
MONTH = r"(?:(?-i:Jan(?:uary|\.)?|Feb(?:ruary|\.)?|Mar(?:ch|\.)?|Apr(?:il|\.)?|May|June?\.?|July?\.?|Aug(?:ust|\.)?|Sept?(?:ember|\.)?|Oct(?:ober|\.)?|Nov(?:ember|\.)?|Dec(?:ember|\.)?|JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUNE?|JULY?|AUG(?:UST)?|SEPT?(?:EMBER)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?|january|february|april|june|july|august|september|october|november|december))"


def month(name: str) -> int:
    return MONTHS[name.lower().rstrip(".")]


def is_english(text: str, least: int = 1) -> bool:
    """Latin letters and no Japanese or Chinese ones (a stray sign does not count)."""
    latin, cjk = len(re.findall(r"[A-Za-z]", text)), len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff]", text))
    return latin >= least and cjk * 8 < latin


# Everyday words and the words of rules and manuals. One group = the same thing. Used by the search and when an answer is compared with its source.
SAME = """hotel accommodation lodging overnight | flight plane airfare air fly | train rail railway | taxi cab uber | car vehicle | laptop notebook computer pc device | phone mobile smartphone cellphone telephone
wfh home remote homeworking teleworking hybrid | holiday vacation leave | sick sickness illness ill unwell | pay reimburse refund repay repaid paid reimbursement payment claim | cost price expense amount fee charge
limit cap maximum ceiling | boss manager supervisor | buy purchase order procure | deadline due latest | lost lose missing stolen theft loss | meal food breakfast lunch dinner subsistence | trip travel journey business
password passcode passphrase | invoice bill | client customer | staff employee worker colleague | approve approval permission authorise authorize sign-off consent | quit resign leaver leaving notice
maternity paternity parental | wedding marriage married | funeral bereavement compassionate death | hire recruit recruitment | visitor guest | throw dispose disposal shred destroy | keep retain retention store
broken faulty defect repair fix | overtime extra | receipt proof voucher | email e-mail mail | wifi wi-fi wireless | vpn remote | install installation software app application program"""
RELATED: dict[str, frozenset[str]] = {}
for _group in SAME.replace("\n", " | ").split(" | "):
    _stems = {stem(w) for w in _group.split()}
    for _w in _stems:
        RELATED[_w] = RELATED.get(_w, frozenset()) | (_stems - {_w})
