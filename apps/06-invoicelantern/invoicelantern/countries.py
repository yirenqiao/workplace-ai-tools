"""What countries publish about their tax numbers, and how a paper shows where it comes from.

A tax number is only called right or wrong where an official page gives the rule. Elsewhere at most its form is known, and the screen
says "not checked". A country that is not in the table is no error: sums, lines, IBAN, duplicates and bank accounts are checked everywhere.
No check says that a number was really given to this firm: the links lead to the registers where that can be looked up.
Where the rules stand is listed in the README ("Sources").
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass


def _weighted(n: str, weights) -> int:
    return sum(int(d) * w for d, w in zip(n, weights))


def _halves(d: str) -> int:
    """Twice the digit, and the digits of that added up (as in credit card numbers)."""
    return int(d) // 5 + 2 * int(d) % 10


def _gb(n: str) -> bool:
    """Seven digits x 8 ... 2 plus the last two as one number: divisible by 97, for newer numbers after adding 55. Departments (GD) and health authorities (HA) have no check digits."""
    if n[0] in "GH":
        return n[:2] == "GD" and n[2] < "5" or n[:2] == "HA" and n[2] > "4"
    return int(n[:9]) > 0 and (_weighted(n, range(8, 1, -1)) + int(n[7:9])) % 97 in (0, 42)


def _de(n: str) -> bool:
    p = 10
    for d in n[:8]:
        p = 2 * ((int(d) + p) % 10 or 10) % 11
    return n[0] > "0" and (11 - p) % 10 == int(n[8])


def _ie(n: str) -> bool:
    letters = "WABCDEFGHIJKLMNOPQRSTUV"
    if len(n) == 8 and not n[1].isdigit():          # the oldest form: 8Z49289F
        n = "0" + n[2:7] + n[0] + n[7]
    return letters[(_weighted(n, range(8, 1, -1)) + (9 * (ord(n[8]) - 64) if len(n) > 8 else 0)) % 23] == n[7]


def _nl(n: str) -> bool:
    if n[:9].isdigit() and _weighted(n, range(9, 1, -1)) % 11 == int(n[8]):
        return True
    return int("".join(str(int(c, 36)) if c.isalnum() else {"+": "36", "*": "37"}[c] for c in "NL" + n)) % 97 == 1          # given to sole traders since 2020


def _lt(n: str) -> bool:
    for shift in (0, 2):
        r = sum(int(d) * ((i + shift) % 9 + 1) for i, d in enumerate(n[:-1])) % 11
        if r < 10:
            return r == int(n[-1])
    return n[-1] == "0"


def _nz(n: str) -> bool:
    if not 10_000_000 <= int(n) <= 200_000_000:
        return False
    base = n[:-1].rjust(8, "0")
    for weights in ((3, 2, 7, 6, 5, 4, 3, 2), (7, 4, 3, 2, 5, 2, 7, 6)):
        c = -_weighted(base, weights) % 11
        if c < 10:
            return c == int(n[-1])
    return False


@dataclass(frozen=True)
class Country:
    currency: str
    order: str = "dmy"                      # how 03/04/2026 is meant there; "" where both are in use
    number: str = ""                        # the form of the tax number without spaces, dots and the letters of the country
    check: Callable[[str], bool] | None = None
    said: str = ""                          # what stands beside the number, if it is not VAT
    prefix: str = ""                        # the letters before it
    words: str = ""                         # its name in an address, and parts of addresses that only this country has
    phone: str = ""
    look: str = ""                          # where a person can look the number up


VIES = "https://ec.europa.eu/taxation_customs/vies/"
_POST = {"GB": r"\b(?!GIR)[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}(?![A-Z\d])(?<=[A-Z]{2})|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}(?=[A-Z][a-z])", "CA": r"\b[ABCEGHJ-NPRSTVXY]\d[A-Z] ?\d[A-Z]\d\b", "IE": r"\b[AC-FHKNPRTV-Y](?:\d\d|6W) ?[0-9AC-FHKNPRTV-Y]{4}\b",
         "US": r"\b(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]),? +\d{5}(?:-\d{4})?\b", "AU": r"\b(?:NSW|VIC|QLD|SA|WA|TAS|NT|ACT),? +\d{4}\b"}
COUNTRIES: dict[str, Country] = {
    "GB": Country("GBP", number=r"\d{9}(?:\d{3})?|GD\d{3}|HA\d{3}", check=_gb, prefix="GB", words=r"United Kingdom|\bU\.?K\.?$|England|Scotland|Wales|Great Britain|Northern Ireland|" + _POST["GB"], phone="44", look="https://www.gov.uk/check-uk-vat-number"),
    "AT": Country("EUR", number=r"U\d{8}", check=lambda n: (10 - (sum(_halves(d) for d in n[2:8:2]) + sum(int(d) for d in n[1:8:2]) + 4) % 10) % 10 == int(n[8]), prefix="AT", words="Austria|Österreich", phone="43", look=VIES),
    "BE": Country("EUR", number=r"[01]\d{9}", check=lambda n: 97 - int(n[:8]) % 97 == int(n[8:]), prefix="BE", words="Belgium|Belgi[eë]|Belgique", phone="32", look=VIES),
    "BG": Country("EUR", number=r"\d{9,10}", prefix="BG", words="Bulgaria", phone="359", look=VIES),
    "CY": Country("EUR", number=r"\d{8}[A-Z]", prefix="CY", words="Cyprus", phone="357", look=VIES),
    "CZ": Country("CZK", number=r"\d{8,10}", prefix="CZ", words="Czechia|Czech Republic", phone="420", look=VIES),
    "DE": Country("EUR", number=r"\d{9}", check=_de, prefix="DE", words="Germany|Deutschland", phone="49", look=VIES),
    "DK": Country("DKK", number=r"\d{8}", check=lambda n: _weighted(n, (2, 7, 6, 5, 4, 3, 2, 1)) % 11 == 0, prefix="DK", words="Denmark|Danmark", phone="45", look=VIES),
    "EE": Country("EUR", number=r"\d{9}", check=lambda n: -_weighted(n, (3, 7, 1, 3, 7, 1, 3, 7)) % 10 == int(n[8]), prefix="EE", words="Estonia", phone="372", look=VIES),
    "GR": Country("EUR", number=r"\d{9}", prefix="EL", words="Greece", phone="30", look=VIES),
    "ES": Country("EUR", number=r"(?:[A-Z]\d{7}[A-Z\d]|\d{8}[A-Z])", prefix="ES", words="Spain|España", phone="34", look=VIES),
    "FI": Country("EUR", number=r"\d{8}", check=lambda n: -_weighted(n, (7, 9, 10, 5, 8, 4, 2)) % 11 == int(n[7]), prefix="FI", words="Finland|Suomi", phone="358", look=VIES),
    "FR": Country("EUR", number=r"[A-Z\d]{2}\d{9}", prefix="FR", words="France", phone="33", look=VIES),
    "HR": Country("EUR", number=r"\d{11}", prefix="HR", words="Croatia", phone="385", look=VIES),
    "HU": Country("HUF", number=r"\d{8}", check=lambda n: -_weighted(n, (9, 7, 3, 1, 9, 7, 3)) % 10 == int(n[7]), prefix="HU", words="Hungary", phone="36", look=VIES),
    "IE": Country("EUR", number=r"\d[A-Z\d+*]\d{5}[A-W]|\d{7}[A-W][A-I]", check=_ie, prefix="IE", words=r"(?<!Northern )Ireland|\bCo\. ?(?:Dublin|Cork|Galway|Kildare|Meath|Wicklow|Louth|Limerick|Kerry|Mayo|Clare|Donegal|Waterford|Wexford)|" + _POST["IE"], phone="353", look=VIES),
    "IT": Country("EUR", number=r"\d{11}", check=lambda n: (10 - (sum(int(d) for d in n[0:10:2]) + sum(_halves(d) for d in n[1:10:2])) % 10) % 10 == int(n[10]), prefix="IT", words="Italy|Italia", phone="39", look=VIES),
    "LT": Country("EUR", number=r"\d{9}|\d{12}", check=_lt, prefix="LT", words="Lithuania", phone="370", look=VIES),
    "LU": Country("EUR", number=r"\d{8}", check=lambda n: int(n[:6]) % 89 == int(n[6:]), prefix="LU", words="Luxembourg", phone="352", look=VIES),
    "LV": Country("EUR", number=r"\d{11}", prefix="LV", words="Latvia", phone="371", look=VIES),
    "MT": Country("EUR", number=r"\d{8}", prefix="MT", words="Malta", phone="356", look=VIES),
    "NL": Country("EUR", number=r"[A-Z\d+*]{9}B[A-Z\d+*]{2}", check=_nl, prefix="NL", words="Netherlands|Nederland|Holland", phone="31", look=VIES),
    "PL": Country("PLN", number=r"\d{10}", check=lambda n: _weighted(n, (6, 5, 7, 2, 3, 4, 5, 6, 7)) % 11 == int(n[9]), prefix="PL", words="Poland|Polska", phone="48", look=VIES),
    "PT": Country("EUR", number=r"\d{9}", check=lambda n: -_weighted(n, range(9, 1, -1)) % 11 % 10 == int(n[8]), prefix="PT", words="Portugal", phone="351", look=VIES),
    "RO": Country("RON", number=r"\d{2,10}", prefix="RO", words="Romania", phone="40", look=VIES),
    "SE": Country("SEK", number=r"\d{12}", check=lambda n: (sum(_halves(d) for d in n[0:9:2]) + sum(int(d) for d in n[1:10:2])) % 10 == 0 and "01" <= n[10:] <= "94", prefix="SE", words="Sweden|Sverige", phone="46", look=VIES),
    "SI": Country("EUR", number=r"[1-9]\d{7}", check=lambda n: _weighted(n, range(8, 1, -1)) % 11 > 0 and -_weighted(n, range(8, 1, -1)) % 11 % 10 == int(n[7]), prefix="SI", words="Slovenia", phone="386", look=VIES),
    "SK": Country("EUR", number=r"[1-9]\d[2-4789]\d{7}", check=lambda n: int(n) % 11 == 0, prefix="SK", words="Slovakia", phone="421", look=VIES),
    "AU": Country("AUD", number=r"\d{11}", check=lambda n: _weighted(str(int(n) - 10 ** 10).rjust(11, "0"), (10, 1, 3, 5, 7, 9, 11, 13, 15, 17, 19)) % 89 == 0, said=r"\bA\.?B\.?N\.?\b", words="Australia|" + _POST["AU"], phone="61", look="https://abr.business.gov.au/"),
    "NZ": Country("NZD", number=r"\d{8,9}", check=_nz, said=r"\bGST\b|\bIRD\b", words="New Zealand|Aotearoa", phone="64", look=""),
    "CA": Country("CAD", order="", number=r"\d{9}(?:RT\d{4})?", said=r"\b(?:GST|HST)\b|\bBN\b|Business (?:No|Number)", words="Canada|" + _POST["CA"], look="https://www.canada.ca/en/revenue-agency/services/e-services/digital-services-businesses/confirming-a-gst-hst-account-number.html"),
    "SG": Country("SGD", number=r"[A-Z][A-Z\d]\d{7}[A-Z\d]|\d{8,9}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z]", said=r"\bGST\b|\bUEN\b", words=r"Singapore", phone="65", look="https://mytax.iras.gov.sg/"),
    "IN": Country("INR", number=r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]", said=r"\bGST ?IN\b|\bGST\b", words="India", phone="91", look="https://services.gst.gov.in/services/searchtp"),
    "US": Country("USD", order="mdy", words=r"United States|\bU\.?S\.?A\.?\b|" + _POST["US"]),          # there is no tax number that an invoice has to carry
    **{code: Country(currency, words=words, phone=phone) for code, currency, words, phone in (("CH", "CHF", "Switzerland|Schweiz|Suisse", "41"), ("NO", "NOK", "Norway|Norge", "47"), ("ZA", "ZAR", "South Africa", "27"), ("HK", "HKD", "Hong Kong", "852"),
                                                                                                      ("AE", "AED", r"United Arab Emirates|\bU\.?A\.?E\b", "971"), ("TR", "TRY", "Türkiye|Turkey", "90"), ("MY", "MYR", "Malaysia", "60"))},
    "JP": Country("JPY", words="Japan", phone="81"), "CN": Country("CNY", words="China", phone="86"),
}
CURRENCIES = tuple(dict.fromkeys([*(c.currency for c in COUNTRIES.values()), "THB", "PHP", "KES", "NGN", "ILS", "MXN", "BRL"]))
DOLLARS = ("USD", "CAD", "AUD", "NZD", "SGD", "HKD")
_BY_PREFIX = {c.prefix: code for code, c in COUNTRIES.items() if c.prefix} | {"XI": "GB", "GR": "GR"}


def tidy(number) -> str:
    return re.sub(r"[\s.\-/]", "", str(number or "")).upper()


def split(number: str) -> tuple[str | None, str]:
    """IE3628739L -> IE, 3628739L. Only letters that are followed by the right form are the letters of a country."""
    n = tidy(number)
    code = _BY_PREFIX.get(n[:2])
    return (code, n[2:]) if code and re.fullmatch(COUNTRIES[code].number, n[2:]) else (None, n)


def judge_number(number: str, country: str | None) -> str:
    """right: the check digits fit. wrong: they do not, or the form is not the one that this country publishes. form: the form fits, more is not published. unknown: no rule."""
    code, n = split(number)
    code = code or country
    c = COUNTRIES.get(code or "")
    if c is None or not c.number or not n:
        return "unknown"
    if c.prefix and n.startswith(c.prefix) and not re.fullmatch(c.number, n):
        n = n[len(c.prefix):]
    if not re.fullmatch(c.number, n):
        return "wrong"
    return ("right" if c.check(n) else "wrong") if c.check else "form"


# ---------------------------------------------------------------- bank accounts
def good_iban(iban) -> bool:
    """ISO 13616: the first four characters go to the end, letters become numbers, and the whole leaves 1 when divided by 97. The same everywhere."""
    n = tidy(iban)
    return bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z\d]{11,30}", n)) and int("".join(str(int(c, 36)) for c in n[4:] + n[:4])) % 97 == 1


def good_routing(number) -> bool:
    """The nine digits of an American bank x 3, 7, 1, 3, 7, 1 ...: divisible by 10."""
    n = tidy(number)
    return bool(re.fullmatch(r"\d{9}", n)) and int(n) > 0 and _weighted(n, (3, 7, 1) * 3) % 10 == 0
