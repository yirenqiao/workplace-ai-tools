"""The parts that a program needs which was made from an Excel macro. Nothing but openpyxl has to be installed.

VBA and Excel follow a good many rules that Python does not know. They are copied here, so that the results stay the same:
  - an empty cell counts as 0 in a sum and as "" next to a text
  - Round sends exact halves to the even side: Round(2.5) is 2, Round(3.5) is 4
  - a text like "001" or "2026-04-01" that is put into a cell becomes a number or a date, unless the cell has the format "Text"
  - a date is the number of days since 30 December 1899; add 1 and it is the next day
What is not known here is not done "more or less": the program stops with NotSupported.
"""
from __future__ import annotations

import calendar
import copy as _copy
import datetime as _dt
import math
import re
import sys
import unicodedata
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

import openpyxl
from openpyxl.comments import Comment as _Comment
from openpyxl.formula import Tokenizer
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color as _Color
from openpyxl.styles.numbers import is_date_format
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import range_boundaries


# ================================================================ values and errors
class VBAError(Exception):
    """A run-time error of VBA. number is the same as Err.Number."""
    TEXT = {5: "Invalid procedure call or argument", 6: "Overflow", 7: "Out of memory", 9: "Subscript out of range", 11: "Division by zero", 13: "Type mismatch", 53: "File not found",
            91: "Object variable or With block variable not set", 94: "Invalid use of Null", 424: "Object required", 438: "Object doesn't support this property or method",
            457: "This key is already associated with an element of this collection", 1004: "Application-defined or object-defined error"}

    def __init__(self, number: int = 5, text: str = ""):
        self.number, self.description = number, text or self.TEXT.get(number, "")
        super().__init__(f"Run-time error '{number}': {self.description}")


class NotSupported(Exception):
    """Something these parts do not know yet. They stop instead of giving a wrong result."""


class External(NotSupported):
    """A command that touches something outside of the workbook (files, mail, printing). It is never carried out."""


class _Special:
    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return self.name

    def __bool__(self) -> bool:
        return False


Nothing = _Special("Nothing")
Null = _Special("Null")
Missing = _Special("Missing")
Empty = None                    # Empty is None in Python


class CellError(str):
    """An error value such as #N/A"""


_EPOCH = _dt.datetime(1899, 12, 30)
_ZEN = str.maketrans("０１２３４５６７８９．，－＋％＆", "0123456789.,-+%&")
# What VBA takes from the regional settings of Windows: how a date is read and written, the currency, the first day of the week (1 = Sunday), the characters of Chr and Asc.
REGIONS = {
    "en-GB": {"order": "dmy", "currency": "£", "week": 2, "page": "cp1252", "short date": "dd/mm/yyyy", "long date": "dd mmmm yyyy", "medium date": "dd-mmm-yy", "long time": "hh:nn:ss", "medium time": "hh:nn AM/PM", "decimals": 2},
    "en-US": {"order": "mdy", "currency": "$", "week": 1, "page": "cp1252", "short date": "m/d/yyyy", "long date": "dddd, mmmm d, yyyy", "medium date": "dd-mmm-yy", "long time": "h:nn:ss AM/PM", "medium time": "hh:nn AM/PM", "decimals": 2},
    "ja-JP": {"order": "ymd", "currency": "¥", "week": 1, "page": "cp932", "short date": "yyyy/mm/dd", "long date": "yyyy年m月d日", "medium date": "yy-mm-dd", "long time": "h:nn:ss", "medium time": "hh:nn", "decimals": 0}}


def _region(key: str):
    return REGIONS[app.region][key]


def _japan() -> bool:
    return app.region == "ja-JP"


def serial(d) -> float:
    """a date -> the number of days"""
    if isinstance(d, _dt.datetime):
        x = d - _EPOCH
        return x.days + (x.seconds + x.microseconds / 1e6) / 86400
    if isinstance(d, _dt.date):
        return float((_dt.datetime(d.year, d.month, d.day) - _EPOCH).days)
    raise VBAError(13)


def from_serial(n: float) -> _dt.datetime:
    """the number of days -> a date. Anything finer than a second is rounded."""
    try:
        return _EPOCH + _dt.timedelta(seconds=round(n * 86400))
    except OverflowError as exc:
        raise VBAError(6) from exc


def _v(x):
    """Of a Range its value (the default member)"""
    return x.Value if isinstance(x, Range) else x


_NUM = re.compile(r"^[¥\\£$]?\s*([-+]?)\s*[¥\\£$]?\s*(\d[\d,]*(?:\.\d*)?|\.\d+)(?:[eEdD]([-+]?\d+))?\s*(-?)(%?)$")


def _parse_number(s: str, typed: bool = False) -> float | None:
    """typed: as Excel reads it in a cell (5% is a number, 1,23 is none). CDbl and IsNumeric see it the other way round."""
    s = s.translate(_ZEN).strip()
    negative = s.startswith("(") and s.endswith(")")
    m = _NUM.match(s[1:-1] if negative else s)
    signs = set(re.findall(r"[¥\\£$]", s))
    if not m or m[5] and not typed or m[4] and (m[1] or negative) or signs - ({"¥", "\\"} if _japan() else {_region("currency")}) or typed and "," in m[2] and not re.match(r"\d{1,3}(?:,\d{3})+(?:\.|$)", m[2]):
        return float(int(s[2:], 16)) if re.match(r"&[Hh][0-9A-Fa-f]+$", s) else None
    n = float(m[2].replace(",", "")) * 10 ** int(m[3] or 0) / (100 if m[5] else 1)
    return -n if (m[1] == "-" or m[4] == "-") != negative else n


_CLOCK = r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm)?"
_YMD = re.compile(rf"^(\d{{4}})[/\-.年](\d{{1,2}})[/\-.月](\d{{1,2}})日?(?:\s+{_CLOCK})?$", re.I)
_MONTHS = {name.lower()[:n]: i for i, name in enumerate(calendar.month_name) if name for n in (3, 20)}
_ERAS = {"令和": 2018, "R": 2018, "平成": 1988, "H": 1988, "昭和": 1925, "S": 1925}


def _parse_date(s: str, typed: bool = False) -> _dt.datetime | None:
    """typed: a text that a macro puts into a cell. Excel then reads 04/05/2026 month first, even where CDate reads the day first."""
    s = unicodedata.normalize("NFKC", s).strip()
    try:
        if m := _YMD.match(s):
            return _dt.datetime(int(m[1]), int(m[2]), int(m[3])) + _clock(*m.groups()[3:], typed)
        if m := re.match(f"^{_CLOCK}$", s, re.I):
            return _EPOCH + _clock(*m.groups(), typed)
        return _japanese_date(s) if _japan() else _english_date(s, typed)
    except ValueError:
        return None


def _clock(h, m, s, half, typed: bool = False) -> _dt.timedelta:
    h = int(h or 0)
    if half and not 1 <= h <= 12 or int(m or 0) > 59 or int(s or 0) > 59 or h > 23 and not typed:
        raise ValueError("no time")
    return _dt.timedelta(hours=h % 12 + 12 * (half.lower() == "pm") if half else h, minutes=int(m or 0), seconds=int(s or 0))


def _century(y: str) -> int:
    return int(y) + (0 if len(y) > 2 else 2000 if int(y) < 30 else 1900)


def _english_date(s: str, typed: bool) -> _dt.datetime | None:
    if m := re.match(rf"^(.*\d)\s+{_CLOCK}$", s, re.I):
        day = _english_date(m[1], typed)
        return None if day is None else day + _clock(*m.groups()[1:], typed)
    if m := re.match(r"^(\d{1,2})\s*(am|pm)$", s, re.I):
        return _EPOCH + _clock(m[1], 0, 0, m[2])
    if (m := re.match(r"^(\d{1,2})[./-](\d{1,2})(?:[./-](\d{4}|\d{2}))?$", s)) and not ("." in s and typed):
        if "." in s:            # VBA takes 13.50 and 04.28.14 for a time, and 04.28.2014 for nothing (see IsDate in its documentation)
            return _EPOCH + _clock(m[1], m[2], m[3] or 0, "") if len(m[2]) == 2 and len(m[3] or "") < 3 else None
        a, b, y = int(m[1]), int(m[2]), _century(m[3]) if m[3] else app.today().year
        a, b = (b, a) if typed or _region("order") == "mdy" else (a, b)          # day, month
        return _dt.datetime(y, b, a) if b <= 12 else _dt.datetime(y, a, b)           # 25 is no month: the other way round
    if (m := re.match(r"^(\d{1,2})[/-](\d{4})$", s)) and 1 <= int(m[1]) <= 12:
        return _dt.datetime(int(m[2]), int(m[1]), 1)
    word = re.search(r"[A-Za-z]+", s)
    if word is None or word[0].lower() not in _MONTHS:
        if word and word[0].lower() == "sept" and re.search(r"\d", s):
            raise NotSupported(f"reading \u201c{s}\u201d as a date (it depends on the version of Windows)")
        return None
    month = _MONTHS[word[0].lower()]
    if m := re.match(r"^(\d{1,2})[\s/-]*[A-Za-z]+(?:[\s,/-]*(\d{4}|\d{2}))?$", s):
        return _dt.datetime(_century(m[2]) if m[2] else app.today().year, month, int(m[1]))
    if m := re.match(r"^[A-Za-z]+[\s/-]*(\d{1,2})[\s,/-]+(\d{4}|\d{2})$", s):
        return _dt.datetime(_century(m[2]), month, int(m[1]))
    if m := re.match(r"^[A-Za-z]+[\s,/-]*(\d{4}|\d{2})$", s):          # Apr 26 is a day, Apr 32 and Apr 2026 are a month
        return _dt.datetime(app.today().year, month, int(m[1])) if len(m[1]) == 2 and 1 <= int(m[1]) <= calendar.monthrange(app.today().year, month)[1] else _dt.datetime(_century(m[1]), month, 1)
    return None


def _japanese_date(s: str) -> _dt.datetime | None:
    if m := re.match(r"^(令和|平成|昭和|[RHS])\s*(\d{1,2}|元)[年./-](\d{1,2})[月./-](\d{1,2})日?$", s, re.I):
        return _dt.datetime(_ERAS[m[1].upper()] + (1 if m[2] == "元" else int(m[2])), int(m[3]), int(m[4]))
    if m := re.match(r"^(\d{1,2})[/月](\d{1,2})日?$", s):
        return _dt.datetime(app.today().year, int(m[1]), int(m[2]))
    if (m := re.match(r"^(\d{4})[/年](\d{1,2})月?$", s)) and 1 <= int(m[2]) <= 12:
        return _dt.datetime(int(m[1]), int(m[2]), 1)
    return None


def number(x) -> float | int:
    """A number to calculate with. A text only when it reads as a number; otherwise it is a "Type mismatch"."""
    x = _v(x)
    if isinstance(x, bool):
        return -1 if x else 0
    if isinstance(x, (int, float)):
        return x
    if x is None:
        return 0
    if isinstance(x, (_dt.datetime, _dt.date)):
        return serial(x)
    if isinstance(x, str) and not isinstance(x, CellError):
        n = _parse_number(x)
        if n is not None:
            return n
        d = _parse_date(x)
        if d is not None:
            return serial(d)
    if x is Null:
        raise VBAError(94)
    raise VBAError(91 if x is Nothing else 13)


def _digits(x: float) -> str:
    """A Double as text, 15 digits at most."""
    if x != x or x in (math.inf, -math.inf):
        raise VBAError(6)
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    s = f"{x:.15g}"
    if "e" in s:
        a, b = s.split("e")
        return f"{a}E{'+' if int(b) > 0 else '-'}{abs(int(b)):02d}"
    return s


def text(x) -> str:
    """As text (like CStr and &)"""
    x = _v(x)
    if isinstance(x, str):
        return str(x)
    if x is None:
        return ""
    if isinstance(x, bool):
        return "True" if x else "False"
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        return _digits(x)
    if isinstance(x, _dt.datetime):
        day, clock = _format_date(x, _region("short date")), _format_date(x, _region("long time"))
        return clock if x.date() == _EPOCH.date() else day if (x.hour, x.minute, x.second) == (0, 0, 0) else f"{day} {clock}"
    if x is Null:
        raise VBAError(94)
    raise VBAError(91 if x is Nothing else 13)


def cat(*parts) -> str:
    """Joined with &"""
    return "".join("" if _v(p) is Null else text(p) for p in parts)


def truth(x) -> bool:
    """The condition of an If"""
    x = _v(x)
    if isinstance(x, bool):
        return x
    if isinstance(x, str) and x.lower() in ("true", "false"):
        return x.lower() == "true"
    return False if x is Null else number(x) != 0


# ---------------------------------------------------------------- calculating
def _is_date(x) -> bool:
    return isinstance(x, (_dt.datetime, _dt.date))


def plus(a, b):
    a, b = _v(a), _v(b)
    if isinstance(a, str) and isinstance(b, str):
        return a + b
    if isinstance(a, str) and b is None or a is None and isinstance(b, str):
        return a or b or ""
    n = number(a) + number(b)
    return from_serial(n) if _is_date(a) or _is_date(b) else n


def minus(a, b):
    a, b = _v(a), _v(b)
    n = number(a) - number(b)
    return from_serial(n) if _is_date(a) and not _is_date(b) else n


def times(a, b):
    return number(a) * number(b)


def divide(a, b):
    a, b = number(a), number(b)
    if b == 0:
        raise VBAError(6 if a == 0 else 11)
    return a / b


def intdiv(a, b) -> int:
    """\\ (whole-number division; decimals are rounded first)"""
    a, b = _even(number(a)), _even(number(b))
    if b == 0:
        raise VBAError(11)
    return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)


def mod(a, b) -> int:
    a, b = _even(number(a)), _even(number(b))
    if b == 0:
        raise VBAError(11)
    return int(math.fmod(a, b)) if abs(a) < 2 ** 53 else (abs(a) % abs(b)) * (1 if a >= 0 else -1)


def power(a, b):
    try:
        r = number(a) ** number(b)
    except (ZeroDivisionError, OverflowError) as exc:
        raise VBAError(5) from exc
    if isinstance(r, complex):
        raise VBAError(5)
    return float(r)


def negative(a):
    a = _v(a)
    return from_serial(-serial(a)) if _is_date(a) else -number(a)


def _kind(x) -> str:
    return "text" if isinstance(x, str) else "none" if x is None else "number"


def same(a, b) -> bool:
    """= between two values without a declared type"""
    a, b = _v(a), _v(b)
    if a is Null or b is Null:
        return False
    ka, kb = _kind(a), _kind(b)
    if ka == kb == "text":
        return a == b
    if "text" in (ka, kb):
        return (a or "") == (b or "") if "none" in (ka, kb) else False
    return number(a) == number(b)


def less(a, b) -> bool:
    """< between two values without a declared type. A number is always smaller than a text"""
    a, b = _v(a), _v(b)
    ka, kb = _kind(a), _kind(b)
    if ka == kb == "text":
        return a < b
    if "text" in (ka, kb):
        return (a or "") < (b or "") if "none" in (ka, kb) else ka == "number"
    return number(a) < number(b)


def is_same_object(a, b) -> bool:
    """Is"""
    a, b = Nothing if a is None else a, Nothing if b is None else b
    return a is b or isinstance(a, (Range, Sheet, Book)) and type(a) is type(b) and a == b


def like(x, pattern) -> bool:
    p, out, i = text(pattern), "", 0
    while i < len(p):
        c = p[i]
        if c == "*":
            out += ".*"
        elif c == "?":
            out += "."
        elif c == "#":
            out += "[0-9]"
        elif c == "[":
            j = p.find("]", i + 1)
            if j < 0:
                raise VBAError(5)
            body = p[i + 1:j]
            out += "" if not body else "[" + ("^" if body[0] == "!" else "") + re.sub(r"([\\\[\]^])", r"\\\1", body[1:] if body[0] == "!" else body) + "]"
            i = j
        else:
            out += re.escape(c)
        i += 1
    return re.fullmatch(out, text(x), re.S) is not None


def bit_and(a, b):
    a, b = _v(a), _v(b)
    return a and b if isinstance(a, bool) and isinstance(b, bool) else int(number(a)) & int(number(b))


def bit_not(a):
    a = _v(a)
    return not a if isinstance(a, bool) else ~_even(number(a))


def bit_xor(a, b):
    a, b = _v(a), _v(b)
    return a != b if isinstance(a, bool) and isinstance(b, bool) else _even(number(a)) ^ _even(number(b))


def bit_or(a, b):
    a, b = _v(a), _v(b)
    return a or b if isinstance(a, bool) and isinstance(b, bool) else int(number(a)) | int(number(b))


# ---------------------------------------------------------------- values with a declared type
def _even(x) -> int:
    """The nearest whole number; exact halves go to the even side"""
    return x if isinstance(x, int) else round(x)


def CInt(x) -> int:
    n = _even(number(x))
    if not -32768 <= n <= 32767:
        raise VBAError(6)
    return n


def CLng(x) -> int:
    n = _even(number(x))
    if not -2147483648 <= n <= 2147483647:
        raise VBAError(6)
    return n


def CByte(x) -> int:
    n = _even(number(x))
    if not 0 <= n <= 255:
        raise VBAError(6)
    return n


def CDbl(x) -> float:
    return float(number(x))


def CSng(x) -> float:
    import struct
    return struct.unpack("f", struct.pack("f", number(x)))[0]


def CCur(x) -> float:
    return float(Decimal(repr(float(number(x)))).quantize(Decimal("0.0001"), ROUND_HALF_EVEN))


CDec = CDbl
CLngLng = CLng
CStr = text


def CBool(x) -> bool:
    return truth(x)


def CDate(x):
    x = _v(x)
    if _is_date(x):
        return x
    if isinstance(x, str):
        d = _parse_date(x)
        if d is None and (n := _parse_number(x)) is not None:
            return from_serial(n)
        if d is None:
            raise VBAError(13)
        return d
    return from_serial(number(x))


def CVErr(x):
    return CellError({2042: "#N/A", 2007: "#DIV/0!", 2015: "#VALUE!", 2023: "#REF!", 2029: "#NAME?", 2036: "#NUM!", 2000: "#NULL!"}.get(int(number(x)), "#N/A"))


# ================================================================ functions
def Len(x) -> int:
    return len(text(x))


def LenB(x) -> int:
    return len(text(x)) * 2


def Left(x, n) -> str:
    n = CLng(n)
    if n < 0:
        raise VBAError(5)
    return text(x)[:n]


def Right(x, n) -> str:
    n = CLng(n)
    if n < 0:
        raise VBAError(5)
    return text(x)[-n:] if n else ""


def Mid(x, start, length=Missing) -> str:
    s, a = text(x), CLng(start)
    if a < 1 or length is not Missing and CLng(length) < 0:
        raise VBAError(5)
    return s[a - 1:] if length is Missing else s[a - 1:a - 1 + CLng(length)]


def InStr(*args) -> int:
    start, compare = 1, 0
    if len(args) >= 3:
        start, args = CLng(args[0]), args[1:]
    if len(args) == 3:
        compare, args = args[2], args[:2]
    s, find = text(args[0]), text(args[1])
    if compare:
        s, find = _fold(s), _fold(find)
    if start < 1:
        raise VBAError(5)
    return 0 if start > len(s) + (not s) and s else s.find(find, start - 1) + 1


def InStrRev(x, find, start=-1, compare=0) -> int:
    s, f = text(x), text(find)
    if compare:
        s, f = _fold(s), _fold(f)
    return s.rfind(f, 0, len(s) if start == -1 else CLng(start)) + 1


def Replace(x, find, new, start=1, count=-1, compare=0) -> str:
    s, f, n = text(x)[CLng(start) - 1:], text(find), text(new)
    if not f:
        return s
    if compare:
        return re.sub(re.escape(f), lambda _m: n, s, count=0 if count == -1 else CLng(count), flags=re.I)
    return s.replace(f, n) if count == -1 else s.replace(f, n, CLng(count))


def Trim(x) -> str:
    """Only spaces at both ends; the Japanese Excel also takes away the wide space (U+3000)"""
    return text(x).strip(" \u3000" if _japan() else " ")


def LTrim(x) -> str:
    return text(x).lstrip(" \u3000" if _japan() else " ")


def RTrim(x) -> str:
    return text(x).rstrip(" \u3000" if _japan() else " ")


def UCase(x) -> str:
    return text(x).upper()


def LCase(x) -> str:
    return text(x).lower()


def Space(n) -> str:
    return " " * CLng(n)


def String(n, c) -> str:
    c = _v(c)
    return (chr(int(c)) if isinstance(c, (int, float)) else text(c)[:1]) * CLng(n)


def StrReverse(x) -> str:
    return text(x)[::-1]


def Chr(n) -> str:
    n = CLng(n)
    if n > 255 and not _japan():
        raise VBAError(5)
    return chr(n) if 0 <= n < 128 else bytes([n >> 8, n & 255] if n > 255 else [n]).decode(_region("page"), "replace")


def ChrW(n) -> str:
    return chr(CLng(n) & 0xFFFF)


def Asc(x) -> int:
    s = text(x)
    if not s:
        raise VBAError(5)
    b = s[0].encode(_region("page"), "replace")
    n = b[0] if len(b) == 1 else b[0] << 8 | b[1]
    return n - 65536 if n > 32767 else n


def AscW(x) -> int:
    s = text(x)
    if not s:
        raise VBAError(5)
    n = ord(s[0])
    return n - 65536 if n > 32767 else n


_HAN = {chr(0x21 + i): chr(0xFF01 + i) for i in range(94)} | {" ": "\u3000"}
_KANA_HAN = "｡｢｣､･ｦｧｨｩｪｫｬｭｮｯｰｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝﾞﾟ"
_KANA_ZEN = "。「」、・ヲァィゥェォャュョッーアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン゛゜"


def _wide(s: str) -> str:
    out = []
    for c in s:
        if c in "ﾞﾟ" and out and (j := unicodedata.normalize("NFC", out[-1] + ("\u3099" if c == "ﾞ" else "\u309a"))) and len(j) == 1:
            out[-1] = j
        else:
            out.append(_HAN.get(c) or (_KANA_ZEN[_KANA_HAN.index(c)] if c in _KANA_HAN else c))
    return "".join(out)


def _narrow(s: str) -> str:
    back = {v: k for k, v in _HAN.items()}
    out = []
    for c in s:
        if c in back:
            out.append(back[c])
        elif c in _KANA_ZEN:
            out.append(_KANA_HAN[_KANA_ZEN.index(c)])
        elif "ァ" <= c <= "ヴ" and len(d := unicodedata.normalize("NFD", c)) == 2 and d[0] in _KANA_ZEN:
            out.append(_KANA_HAN[_KANA_ZEN.index(d[0])] + ("ﾞ" if d[1] == "\u3099" else "ﾟ"))
        else:
            out.append(c)
    return "".join(out)


vbUpperCase, vbLowerCase, vbProperCase, vbWide, vbNarrow, vbKatakana, vbHiragana, vbUnicode, vbFromUnicode = 1, 2, 3, 4, 8, 16, 32, 64, 128


def StrConv(x, how, _locale=0) -> str:
    s, how = text(x), CLng(how)
    if how & 192:
        raise NotSupported("StrConv with vbUnicode or vbFromUnicode")
    if how & 60 and not _japan():
        raise VBAError(5)
    if how & 3 == 3:
        s = re.sub(r"[^\x00\t-\r \u3000]+", lambda m: m[0][:1].upper() + m[0][1:].lower(), s)          # a new word begins after a space only: O'brien, Smith-jones
    elif how & 1:
        s = s.upper()
    elif how & 2:
        s = s.lower()
    if how & 4:
        s = _wide(s)
    if how & 16:
        s = "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s)
    if how & 32:
        s = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)
    return _narrow(s) if how & 8 else s


def _fold(s: str) -> str:
    """vbTextCompare: capitals do not matter. In Japan neither do full and half width, hiragana and katakana"""
    if not _japan():
        return s.lower()
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def fold(x) -> str:
    return _fold(text(x))


def StrComp(a, b, compare=0) -> int:
    a, b = (fold(a), fold(b)) if compare else (text(a), text(b))
    return (a > b) - (a < b)


def Val(x) -> float:
    m = re.match(r"\s*([-+]?(?:\d[\d ]*\.?[\d ]*|\.[\d ]+)(?:[eE][-+]?\d+)?)", text(x))
    h = re.match(r"\s*&[Hh]([0-9A-Fa-f]+)", text(x))
    return float(int(h[1], 16)) if h else float(m[1].replace(" ", "")) if m else 0.0


def Hex(x) -> str:
    return f"{_even(number(x)) & 0xFFFFFFFF:X}"


def Oct(x) -> str:
    return f"{_even(number(x)) & 0xFFFFFFFF:o}"


def Str(x) -> str:
    n = number(x)
    return (" " if n >= 0 else "") + _digits(float(n))


def Abs(x):
    return abs(number(x))


def Int(x):
    n = number(x)
    return n if isinstance(n, int) else float(math.floor(n))


def Fix(x):
    n = number(x)
    return n if isinstance(n, int) else float(math.trunc(n))


def Sgn(x) -> int:
    n = number(x)
    return (n > 0) - (n < 0)


def Sqr(x) -> float:
    n = number(x)
    if n < 0:
        raise VBAError(5)
    return math.sqrt(n)


def Exp(x) -> float:
    return math.exp(number(x))


def Log(x) -> float:
    n = number(x)
    if n <= 0:
        raise VBAError(5)
    return math.log(n)


def Round(x, digits=0):
    """Round of VBA. Exact halves go to the even side (unlike the ROUND function of Excel)"""
    n, d = number(x), CLng(digits)
    if d < 0:
        raise VBAError(5)
    if isinstance(n, int):
        return n
    p = 10 ** d
    return float(round(n * p)) / p


def Rnd(_x=1):
    raise NotSupported("Rnd (random numbers): every run gives another result, so nothing can be compared")


def Randomize(_x=0):
    return None


# ---------------------------------------------------------------- dates
def Now() -> _dt.datetime:
    return app.now()


def Date() -> _dt.datetime:
    return app.today()


def Time() -> _dt.datetime:
    n = app.now()
    return _EPOCH + _dt.timedelta(hours=n.hour, minutes=n.minute, seconds=n.second)


def Timer() -> float:
    n = app.now()
    return n.hour * 3600 + n.minute * 60 + n.second + 0.0


def DateSerial(y, m, d) -> _dt.datetime:
    y, m, d = CLng(y), CLng(m), CLng(d)
    y += 2000 if 0 <= y < 30 else 1900 if y < 100 else 0
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return _dt.datetime(y, m, 1) + _dt.timedelta(days=d - 1)


def TimeSerial(h, m, s) -> _dt.datetime:
    return _EPOCH + _dt.timedelta(hours=CLng(h), minutes=CLng(m), seconds=CLng(s))


def DateValue(x) -> _dt.datetime:
    d = CDate(x)
    return _dt.datetime(d.year, d.month, d.day)


def TimeValue(x) -> _dt.datetime:
    d = CDate(x)
    return _EPOCH + _dt.timedelta(hours=d.hour, minutes=d.minute, seconds=d.second)


def Year(x) -> int:
    return CDate(x).year


def Month(x) -> int:
    return CDate(x).month


def Day(x) -> int:
    return CDate(x).day


def Hour(x) -> int:
    return CDate(x).hour


def Minute(x) -> int:
    return CDate(x).minute


def Second(x) -> int:
    return CDate(x).second


def _first_day(first) -> int:
    """0 = as Windows has it (vbUseSystemDayOfWeek)"""
    return CLng(first) or _region("week")


def Weekday(x, first=1) -> int:
    return (CDate(x).isoweekday() % 7 + 1 - _first_day(first)) % 7 + 1


def WeekdayName(n, short=False, first=0) -> str:
    """Without a third argument it counts from the first day of the week in Windows, unlike Weekday, which counts from Sunday"""
    if not 1 <= CLng(n) <= 7:
        raise VBAError(5)
    at = (CLng(n) + _first_day(first) - 2) % 7
    if _japan():
        return "日月火水木金土"[at] + ("" if truth(short) else "曜日")
    return (calendar.day_abbr if truth(short) else calendar.day_name)[(at - 1) % 7]


def MonthName(n, short=False) -> str:
    if not 1 <= CLng(n) <= 12:
        raise VBAError(5)
    return f"{CLng(n)}月" if _japan() else (calendar.month_abbr if truth(short) else calendar.month_name)[CLng(n)]


def _add_months(d: _dt.datetime, n: int) -> _dt.datetime:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return d.replace(year=y, month=m + 1, day=min(d.day, calendar.monthrange(y, m + 1)[1]))


def DateAdd(unit, n, x) -> _dt.datetime:
    d, n, u = CDate(x), int(Fix(n)), text(unit).lower()
    if u in ("yyyy", "q", "m"):
        return _add_months(d, n * {"yyyy": 12, "q": 3, "m": 1}[u])
    days = {"d": 1, "y": 1, "w": 1, "ww": 7}
    if u in days:
        return d + _dt.timedelta(days=n * days[u])
    seconds = {"h": 3600, "n": 60, "s": 1}
    if u not in seconds:
        raise VBAError(5)
    return d + _dt.timedelta(seconds=n * seconds[u])


def DateDiff(unit, a, b, first=1, _week=1) -> int:
    a, b, u = CDate(a), CDate(b), text(unit).lower()
    if u == "yyyy":
        return b.year - a.year
    if u == "q":
        return b.year * 4 + (b.month - 1) // 3 - a.year * 4 - (a.month - 1) // 3
    if u == "m":
        return (b.year - a.year) * 12 + b.month - a.month
    days = (b.date() - a.date()).days
    if u in ("d", "y"):
        return days
    if u == "w":
        return int(days / 7)
    if u == "ww":
        start = lambda d: d.toordinal() - Weekday(d, first) + 1            # noqa: E731
        return (start(b) - start(a)) // 7
    seconds = {"h": 3600, "n": 60, "s": 1}
    if u not in seconds:
        raise VBAError(5)
    k = seconds[u]
    return int(math.floor(round(serial(b) * 86400) / k) - math.floor(round(serial(a) * 86400) / k))


def DatePart(unit, x, first=1, week=1) -> int:
    d, u = CDate(x), text(unit).lower()
    if u == "ww":
        return _week_of(d, _first_day(first), CLng(week))
    parts = {"yyyy": d.year, "q": (d.month - 1) // 3 + 1, "m": d.month, "d": d.day, "y": d.timetuple().tm_yday, "w": Weekday(d, first), "h": d.hour, "n": d.minute, "s": d.second}
    if u not in parts:
        raise VBAError(5)
    return parts[u]


def _week_of(d: _dt.datetime, first: int, rule: int) -> int:
    """The number of the week. rule: 1 = week 1 holds 1 January, 2 = it has at least four days of the new year (ISO), 3 = it is the first full week"""
    if rule not in (1, 2, 3):
        raise NotSupported("the first week of the year as it is set in Windows")

    def begin(year: int) -> _dt.date:
        jan = _dt.date(year, 1, 1)
        back = (jan.isoweekday() % 7 + 1 - first) % 7
        return jan - _dt.timedelta(days=back) + _dt.timedelta(days=7 * (rule == 2 and back > 3 or rule == 3 and back > 0))
    day = d.date()
    start = begin(day.year) if day >= begin(day.year) else begin(day.year - 1)
    if rule == 2 and day >= begin(day.year + 1):
        if day == begin(day.year + 1):
            raise NotSupported(f"the week number of {day}: VBA is known to give 53 instead of 1 for some of these days")
        start = begin(day.year + 1)
    return (day - start).days // 7 + 1


# ---------------------------------------------------------------- Format
_NAMED = {"general number": "", "fixed": "0.00", "standard": "#,##0.00", "percent": "0.00%", "scientific": "0.00E+00", "general date": "", "c": "", "short time": "hh:nn"}
_SWITCH = {"yes/no": ("Yes", "No"), "true/false": ("True", "False"), "on/off": ("On", "Off")}


def _money(digits: int) -> str:
    f = _region("currency") + "#,##0" + ("." + "0" * digits if digits > 0 else "")
    return f"{f};({f})" if app.region == "en-US" else f


def _named(f: str) -> str:
    """The formats that have a name, and ddddd, dddddd, ttttt"""
    low = f.lower()
    low = {"ddddd": "short date", "dddddd": "long date", "ttttt": "long time"}.get(low, low)
    return _money(_region("decimals")) if low == "currency" else _region(low) if low in ("short date", "long date", "medium date", "long time", "medium time") else _NAMED.get(low, f)


_DATE_PART = re.compile(r'"[^"]*"|\\.|am/pm|a/p|ampm|ggg|gg|g|ee|e|yyyy|yy|mmmm|mmm|mm|m|dddd|ddd|dd|d|aaaa|aaa|hh|h|nn|n|ss|s|ww|w|q|\[h+\]|.', re.I | re.S)
_ERA = ((_dt.datetime(2019, 5, 1), "令和", "R", 2018), (_dt.datetime(1989, 1, 8), "平成", "H", 1988), (_dt.datetime(1926, 12, 25), "昭和", "S", 1925), (_dt.datetime(1912, 7, 30), "大正", "T", 1911))


def _format_date(d: _dt.datetime, f: str, cell: bool = False, first=1, week=1) -> str:
    parts, out, clock = _DATE_PART.findall(f), [], False
    noon = any(p.lower() in ("am/pm", "a/p", "ampm") for p in parts)
    era = next((e for e in _ERA if d >= e[0]), _ERA[-1])
    half = "AM" if d.hour < 12 else "PM"
    for i, p in enumerate(parts):
        q = p.lower()
        if q[0] == "m" and q != "mmm" and q != "mmmm":       # next to hours or seconds, m means minutes
            after = next((x.lower() for x in parts[i + 1:] if x[0].isalpha()), "")
            if clock or after in ("ss", "s"):
                q = q.replace("m", "n")
        clock = q in ("h", "hh") or q.startswith("[h") or clock and not q[0].isalpha()
        hour = d.hour % 12 or 12 if noon else d.hour
        table = {"yyyy": f"{d.year}", "yy": f"{d.year % 100:02d}", "mmmm": f"{d.month}月" if _japan() and not cell else calendar.month_name[d.month], "mmm": calendar.month_abbr[d.month], "mm": f"{d.month:02d}", "m": f"{d.month}", "dddd": calendar.day_name[d.weekday()], "ddd": calendar.day_abbr[d.weekday()],
                 "dd": f"{d.day:02d}", "d": f"{d.day}", "aaaa": calendar.day_name[d.weekday()], "aaa": calendar.day_abbr[d.weekday()],
                 "hh": f"{hour:02d}", "h": f"{hour}", "nn": f"{d.minute:02d}", "n": f"{d.minute}", "ss": f"{d.second:02d}", "s": f"{d.second}", "q": f"{(d.month - 1) // 3 + 1}", "w": f"{Weekday(d, first)}",
                 "am/pm": half if p.isupper() or cell else half.lower(), "ampm": half, "a/p": half[0] if p.isupper() or cell else half[0].lower()}
        if _japan():
            table |= {"aaaa": "月火水木金土日"[d.weekday()] + "曜日", "aaa": "月火水木金土日"[d.weekday()], "ggg": era[1], "gg": era[1][0], "g": era[2], "e": f"{d.year - era[3]}", "ee": f"{d.year - era[3]:02d}"}
        if q == "ww":
            table[q] = f"{DatePart('ww', d, first, week)}"
        if q.startswith("[h"):
            out.append(str(int(serial(d) * 24 + 1e-9)))
        elif p[0] == '"':
            out.append(p[1:-1])
        elif p[0] == "\\" and len(p) == 2:
            out.append(p[1])
        else:
            out.append(table.get(q, p))
    return "".join(out)


def _format_number(n: float, f: str) -> str:
    sections = re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', f)
    if len(sections) > 1 and n < 0:
        f, n = sections[1] or sections[0], -n if sections[1] else n
    elif len(sections) > 2 and n == 0:
        f = sections[2]
    else:
        f = sections[0]
    f = re.sub(r"\[[^\]]*\]", "", f)
    if m := re.fullmatch(r"([0#.]+)([Ee])([+-])(0+)", f):
        low, _, power = f"{n:.{len(m[1].partition('.')[2])}e}".partition("e")
        return _format_number(float(low), m[1]) + m[2] + ("-" if int(power) < 0 else "+" if m[3] == "+" else "") + f"{abs(int(power)):0{len(m[4])}d}"
    items = re.findall(r'"[^"]*"|\\.|[0#?.,%]|[Ee][+-]0+|_.|\*.|.', f, re.S)
    places = [i for i, p in enumerate(items) if p in ("0", "#", "?")]
    if not places:
        return ("-" if n < 0 else "") + "".join(p[1:-1] if p[0] == '"' else p[1] if p[0] == "\\" and len(p) > 1 else "" if p[0] in "_*" and len(p) > 1 else p for p in items)
    first, last = places[0], places[-1]
    dot = next((i for i, p in enumerate(items) if p == "." and i > 0 and first - 1 <= i <= last + 1), None)
    if "%" in items:
        n *= 100
    trailing = 0
    k = last + 1
    while k < len(items) and items[k] == ",":
        trailing, k = trailing + 1, k + 1
    n /= 1000 ** trailing
    core = items[first:last + 1]
    comma = "," in core
    whole = [i for i in places if dot is None or i < dot]
    part = [i for i in places if dot is not None and i > dot]
    decimals = len(part)
    d = Decimal(repr(float(n))).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    sign, (left, _, right) = d < 0, f"{abs(d):f}".partition(".")
    need = max((len(whole) - j for j, i in enumerate(whole) if items[i] == "0"), default=0)
    left = left.lstrip("0").rjust(need, "0")
    keep = max((j + 1 for j, i in enumerate(part) if items[i] == "0"), default=0)
    while len(right) > keep and right.endswith("0"):
        right = right[:-1]
    if comma:
        left = re.sub(r"(?<=\d)(?=(?:\d{3})+$)", ",", left)
    out, used = [], False
    inner = [i for i in range(first, last + 1) if items[i] not in ("0", "#", "?", ",", ".")]
    if inner and dot is None and not comma:          # a format with characters between the digits, like 00-00-00
        digits, body = list(left.rjust(len(whole), "\0")), []
        extra = digits[:len(digits) - len(whole)]
        digits = digits[len(extra):]
        for i in range(first, last + 1):
            p = items[i]
            if p in ("0", "#", "?"):
                c = digits.pop(0)
                body.append(c if c != "\0" else "")
            else:
                body.append(p[1:-1] if p[0] == '"' else p[-1])
        number_text = "".join(extra) + "".join(body)
    else:
        number_text = left + ("." + right if dot is not None else "")
    for i, p in enumerate(items):
        if first <= i <= last or dot is not None and i == dot:
            if not used:
                out.append(number_text)
                used = True
        elif p == "," and i > last:
            continue
        elif p[0] == '"':
            out.append(p[1:-1])
        elif p[0] == "\\" and len(p) > 1:
            out.append(p[1])
        elif p[0] in "_*" and len(p) > 1:
            out.append(" " if p[0] == "_" else "")
        else:
            out.append(p)
    return ("-" if sign and any(c != "0" for c in left + right if c.isdigit()) else "") + "".join(out)


_DATE_FORMAT = {True: re.compile(r"[ymdhnswqage]", re.I), False: re.compile(r"[ymdhnswq]|ttttt", re.I)}


def _date_like(f: str) -> bool:
    bare = re.sub(r'"[^"]*"|\\.|\[(?!h)[^\]]*\]', "", f)
    return bool(_DATE_FORMAT[_japan()].search(bare)) and not re.search(r"[0#]", re.sub(r"\.0+", "", bare))


def Format(x, f=Missing, first=1, week=1) -> str:
    x = _v(x)
    if f is Missing or f == "":
        return text(x)
    if (switch := _SWITCH.get(text(f).lower())) is not None:
        return switch[number(x) == 0]
    f = _named(text(f))
    if not f:
        return text(x)
    if x is None or isinstance(x, str) and x == "":
        return "" if x == "" or _date_like(f) else _format_number(0.0, f)
    if isinstance(x, str):
        n = _parse_number(x) if not _date_like(f) else None
        d = _parse_date(x) if n is None else None
        if n is None and d is None:
            if set(f) <= set("@&<>!"):
                s = x.upper() if ">" in f else x.lower() if "<" in f else x
                return s.rjust(f.count("@")) if "@" in f else s
            return x
        x = n if n is not None else d
    if set(f) <= set("@&"):
        return text(x).rjust(f.count("@"))
    if _date_like(f):
        return _format_date(x if _is_date(x) else from_serial(number(x)), f, first=first, week=week)
    return _format_number(float(number(x)), f)


def FormatNumber(x, digits=-1, *_a) -> str:
    digits = 2 if CLng(digits) < 0 else CLng(digits)
    return _format_number(float(number(x)), "#,##0" + ("." + "0" * digits if digits > 0 else ""))


def FormatDateTime(x, how=0) -> str:
    d = CDate(x)
    return {0: text(d), 1: _format_date(d, _region("long date")), 2: _format_date(d, _region("short date")), 3: _format_date(d, _region("long time")), 4: _format_date(d, "hh:nn")}[CLng(how)]


def FormatPercent(x, digits=2, *_a) -> str:
    return _format_number(float(number(x)), "0" + ("." + "0" * CLng(digits) if CLng(digits) > 0 else "") + "%")


def FormatCurrency(x, digits=-1, *_a) -> str:
    return _format_number(float(number(x)), _money(_region("decimals") if CLng(digits) < 0 else CLng(digits)))


# ---------------------------------------------------------------- looking at values
def IsNumeric(x) -> bool:
    x = _v(x)
    if x is None or isinstance(x, (bool, int, float)):
        return True
    return isinstance(x, str) and not isinstance(x, CellError) and _parse_number(x) is not None


def IsDate(x) -> bool:
    x = _v(x)
    return _is_date(x) or isinstance(x, str) and _parse_date(x) is not None


def IsEmpty(x) -> bool:
    return _v(x) is None


def IsNull(x) -> bool:
    return _v(x) is Null


def IsError(x) -> bool:
    return isinstance(_v(x), CellError)


def IsArray(x) -> bool:
    return isinstance(_v(x), Array_)


def IsObject(x) -> bool:
    return x is Nothing or isinstance(x, (Range, Sheet, Book, Dictionary, Collection))


def IsMissing(x) -> bool:
    return x is Missing


def TypeName(x) -> str:
    if isinstance(x, Array_):
        return "Variant()"
    for t, n in ((bool, "Boolean"), (int, "Long"), (float, "Double"), (CellError, "Error"), (str, "String"), (_dt.date, "Date"), (Range, "Range"), (Sheet, "Worksheet"), (Book, "Workbook"), (Dictionary, "Dictionary"), (Collection, "Collection")):
        if isinstance(x, t):
            return n
    return "Empty" if x is None else repr(x)


def VarType(x) -> int:
    x = _v(x)
    return {"Empty": 0, "Null": 1, "Integer": 2, "Long": 3, "Double": 5, "Date": 7, "String": 8, "Error": 10, "Boolean": 11, "Nothing": 9}.get(TypeName(x), 8204 if isinstance(x, Array_) else 9)


def IIf(c, a, b):
    return a if truth(c) else b


def Choose(n, *items):
    i = CLng(n)
    return items[i - 1] if 1 <= i <= len(items) else Null


def Switch(*pairs):
    return next((v for c, v in zip(pairs[::2], pairs[1::2]) if truth(c)), Null)


def RGB(r, g, b) -> int:
    return min(CLng(r), 255) + min(CLng(g), 255) * 256 + min(CLng(b), 255) * 65536


def QBColor(n) -> int:
    return (0, 0x800000, 0x8000, 0x808000, 0x80, 0x800080, 0x8080, 0xC0C0C0, 0x808080, 0xFF0000, 0xFF00, 0xFFFF00, 0xFF, 0xFF00FF, 0xFFFF, 0xFFFFFF)[CLng(n)]


# ================================================================ arrays, Dictionary, Collection
class Array_:
    """An array of VBA. It knows its first index (0, 1 or any other)"""

    def __init__(self, bounds: list[tuple[int, int]], fill=None, items: list | None = None):
        self.bounds, self.fill = [(CLng(a), CLng(b)) for a, b in bounds], fill
        for a, b in self.bounds:
            if b < a - 1:
                raise VBAError(9)
        self.items = items if items is not None else [fill() if callable(fill) else fill] * self._size() if not callable(fill) else [fill() for _ in range(self._size())]

    def _size(self) -> int:
        return math.prod(b - a + 1 for a, b in self.bounds)

    def _at(self, key) -> int:
        key = key if isinstance(key, tuple) else (key,)
        if len(key) != len(self.bounds):
            raise VBAError(9)
        n = 0
        for k, (a, b) in zip(key, self.bounds):
            k = _even(number(k))
            if not a <= k <= b:
                raise VBAError(9)
            n = n * (b - a + 1) + k - a
        return n

    def __getitem__(self, key):
        return self.items[self._at(key)]

    def __setitem__(self, key, value):
        self.items[self._at(key)] = value

    def __iter__(self):
        if len(self.bounds) == 1:
            return iter(list(self.items))
        # For Each moves the first index first
        a = [b - s + 1 for s, b in self.bounds]
        order = [()]
        for n in reversed(a):
            order = [(*x, i) for x in order for i in range(n)]
        return iter([self[tuple(i + s for i, (s, _) in zip(reversed(k), self.bounds))] for k in order])

    def copy(self) -> "Array_":
        return Array_(self.bounds, self.fill, list(self.items))

    def resized(self, bounds, keep: bool) -> "Array_":
        """ReDim [Preserve]"""
        new = Array_(bounds, self.fill)
        if keep and self.items:
            if len(new.bounds) != len(self.bounds) or new.bounds[:-1] != self.bounds[:-1] or new.bounds[-1][0] != self.bounds[-1][0]:
                raise VBAError(9)
            width, old = new.bounds[-1][1] - new.bounds[-1][0] + 1, self.bounds[-1][1] - self.bounds[-1][0] + 1
            for row in range(len(self.items) // old if old else 0):
                for i in range(min(width, old)):
                    new.items[row * width + i] = self.items[row * old + i]
        return new


def new_array(*bounds, fill=None) -> Array_:
    """Dim a(0 To 9)"""
    return Array_(list(bounds), fill)


def redim(old, *bounds, keep=False, fill=None) -> Array_:
    return old.resized(list(bounds), keep) if isinstance(old, Array_) and (old.items or not keep) else Array_(list(bounds), fill if fill is not None or not isinstance(old, Array_) else old.fill)


def Array(*items, base=0) -> Array_:
    return Array_([(base, base + len(items) - 1)], None, [_v(i) if isinstance(i, Range) else i for i in items])


def LBound(a, dim=1) -> int:
    return _bounds(a, dim)[0]


def UBound(a, dim=1) -> int:
    return _bounds(a, dim)[1]


def _bounds(a, dim):
    a = _v(a)
    if not isinstance(a, Array_):
        raise VBAError(13)
    if not 1 <= CLng(dim) <= len(a.bounds) or not a.items and a.bounds == [(0, -1)] and a.fill == "unset":
        raise VBAError(9)
    return a.bounds[CLng(dim) - 1]


def Split(x, sep=" ", limit=-1, compare=0) -> Array_:
    s = text(x)
    if s == "":
        return Array_([(0, -1)], None, [])
    parts = s.split(text(sep)) if limit == -1 else s.split(text(sep), CLng(limit) - 1)
    return Array_([(0, len(parts) - 1)], None, list(parts))


def Join(a, sep=" ") -> str:
    return text(sep).join(text(x) for x in _v(a))


def Filter(a, find, include=True, compare=0) -> Array_:
    f = fold if compare else text
    out = [x for x in _v(a) if (f(find) in f(x)) == truth(include)]
    return Array_([(0, len(out) - 1)], None, out)


class Dictionary:
    """Scripting.Dictionary"""

    def __init__(self):
        self.d: dict = {}
        self.CompareMode = 0

    def _k(self, k):
        if isinstance(k, Range):
            return ("range", id(k), k)         # without .Value the cell itself becomes the key, as in VBA
        if isinstance(k, (_dt.datetime, _dt.date)):
            return ("date", serial(k), k)
        if isinstance(k, bool):
            k = -1 if k else 0
        if isinstance(k, str):
            return ("text", _fold(k) if self.CompareMode else k, k)
        return ("number", k, k)

    def _find(self, k):
        t = self._k(k)
        return t[:2]

    def Exists(self, k) -> bool:
        return self._find(k) in self.d

    def Add(self, k, v) -> None:
        if self._find(k) in self.d:
            raise VBAError(457)
        self.d[self._find(k)] = [k, v]

    def __getitem__(self, k):
        t = self._find(k)
        if t not in self.d:         # reading a missing key adds an empty entry, as in VBA
            self.d[t] = [k, None]
        return self.d[t][1]

    def __setitem__(self, k, v) -> None:
        t = self._find(k)
        self.d[t] = [self.d[t][0] if t in self.d else k, v]

    @property
    def Count(self) -> int:
        return len(self.d)

    @property
    def Keys(self) -> Array_:
        return Array_([(0, len(self.d) - 1)], None, [k for k, _ in self.d.values()])

    @property
    def Items(self) -> Array_:
        return Array_([(0, len(self.d) - 1)], None, [v for _, v in self.d.values()])

    def Remove(self, k) -> None:
        if self._find(k) not in self.d:
            raise VBAError(32811, "Element not found")
        del self.d[self._find(k)]

    def RemoveAll(self) -> None:
        self.d.clear()

    def __iter__(self):
        return iter([k for k, _ in self.d.values()])


class Collection:
    def __init__(self):
        self.items: list[tuple[str | None, object]] = []

    def Add(self, item, Key=Missing, Before=Missing, After=Missing) -> None:
        key = None if Key is Missing else text(Key).lower()
        if key is not None and any(k == key for k, _ in self.items):
            raise VBAError(457)
        at = len(self.items) if Before is Missing and After is Missing else self._at(Before) if Before is not Missing else self._at(After) + 1
        self.items.insert(at, (key, item))

    def _at(self, k) -> int:
        k = _v(k)
        if isinstance(k, str):
            for i, (key, _) in enumerate(self.items):
                if key == k.lower():
                    return i
            raise VBAError(5)
        i = CLng(k)
        if not 1 <= i <= len(self.items):
            raise VBAError(9)
        return i - 1

    def Item(self, k):
        return self.items[self._at(k)][1]

    __getitem__ = Item

    def Remove(self, k) -> None:
        del self.items[self._at(k)]

    @property
    def Count(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter([v for _, v in self.items])


# ================================================================ handling of errors
class _Err:
    def __init__(self):
        self.Clear()

    def Clear(self) -> None:
        self.Number, self.Description, self.Source, self.Line = 0, "", "", 0

    def set(self, exc: BaseException) -> None:
        e = as_vba_error(exc)
        self.Number, self.Description, self.Source = e.number, e.description, "VBAProject"

    def Raise(self, Number, Source="", Description="", *_a) -> None:
        raise VBAError(CLng(Number), text(Description))


def as_vba_error(exc: BaseException) -> VBAError:
    if isinstance(exc, VBAError):
        return exc
    if isinstance(exc, ZeroDivisionError):
        return VBAError(11)
    if isinstance(exc, (OverflowError, RecursionError)):
        return VBAError(6)
    if isinstance(exc, AttributeError):
        return VBAError(91 if any(f"'{n}'" in str(exc) for n in ("_Special", "NoneType")) else 438)
    return VBAError(13)


Err = _Err()
CATCH = (VBAError, ZeroDivisionError, OverflowError, AttributeError, TypeError, ValueError)


class ignoring:
    """On Error Resume Next: after an error it goes on with the next line. A handler, if there is one, runs before"""

    def __init__(self, handler=None):
        self.handler = handler

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, _tb) -> bool:
        if exc is None or not isinstance(exc, CATCH):
            return False
        Err.set(exc)
        if self.handler is not None:
            self.handler()
        return True


def attempt(f, otherwise=True):
    """An If under On Error Resume Next. When its condition fails, VBA goes on with the lines inside"""
    try:
        return truth(f())
    except CATCH as exc:
        Err.set(exc)
        return otherwise


class Jump(Exception):
    """GoTo a label"""


class label:
    """raise Jump("name") inside this block jumps to its end, where the label stands"""

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, _tb) -> bool:
        return isinstance(exc, Jump) and exc.args == (self.name,)


class StopMacro(Exception):
    """End: the whole macro is over"""


def set_mid(x, start, length, new) -> str:
    """Mid(x, start, length) = text"""
    s, a, n = text(x), CLng(start), text(new)
    k = min(len(n), len(s) - a + 1, len(n) if length is Missing else CLng(length))
    if not 1 <= a <= len(s):
        raise VBAError(5)
    return s[:a - 1] + n[:k] + s[a - 1 + k:]


class ExitLoop(Exception):
    """An Exit inside an inner loop that leaves the outer one"""


def steps(start, stop, step=1):
    """For i = start To stop Step step"""
    start, stop, step = number(start), number(stop), number(step)
    if step == 0:
        raise NotSupported("Step 0")
    i = start
    while i <= stop if step > 0 else i >= stop:
        yield i
        i += step


def after_steps(start, stop, step=1):
    """The value of the loop variable after the last turn"""
    start, stop, step = number(start), number(stop), number(step)
    return start + step * max(0, math.floor((stop - start) / step + 1e-9) + 1)


# ================================================================ constants of Excel
xlUp, xlDown, xlToLeft, xlToRight = -4162, -4121, -4159, -4161
xlAscending, xlDescending, xlYes, xlNo, xlGuess = 1, 2, 1, 2, 0
xlValues, xlFormulas, xlComments, xlWhole, xlPart, xlByRows, xlByColumns, xlNext, xlPrevious = -4163, -4123, -4144, 1, 2, 1, 2, 1, 2
xlThemeColorDark1, xlThemeColorLight1, xlThemeColorDark2, xlThemeColorLight2, xlThemeColorAccent1, xlThemeColorAccent2, xlThemeColorAccent3, xlThemeColorAccent4, xlThemeColorAccent5, xlThemeColorAccent6 = range(1, 11)
xlValidateInputOnly, xlValidateWholeNumber, xlValidateDecimal, xlValidateList, xlValidateDate, xlValidateTime, xlValidateTextLength, xlValidateCustom = range(8)
xlValidAlertStop, xlValidAlertWarning, xlValidAlertInformation = 1, 2, 3
xlBetween, xlNotBetween, xlEqual, xlNotEqual, xlGreater, xlLess, xlGreaterEqual, xlLessEqual = range(1, 9)
xlNone, xlContinuous, xlDash, xlDot, xlDouble, xlLineStyleNone, xlDashDot = -4142, 1, -4115, -4118, -4119, -4142, 4
xlHairline, xlThin, xlMedium, xlThick = 1, 2, -4138, 4
xlDiagonalDown, xlDiagonalUp, xlEdgeLeft, xlEdgeTop, xlEdgeBottom, xlEdgeRight, xlInsideVertical, xlInsideHorizontal = 5, 6, 7, 8, 9, 10, 11, 12
xlLeft, xlCenter, xlRight, xlTop, xlBottom, xlGeneral, xlJustify, xlDistributed, xlCenterAcrossSelection, xlFill = -4131, -4108, -4152, -4160, -4107, 1, -4130, -4117, 7, 5
xlPasteAll, xlPasteValues, xlPasteFormats, xlPasteFormulas, xlPasteColumnWidths, xlPasteValuesAndNumberFormats, xlPasteAllExceptBorders = -4104, -4163, -4122, -4123, 8, 12, 7
xlShiftDown, xlShiftUp, xlShiftToRight, xlShiftToLeft = -4121, -4162, -4161, -4159
xlSolid, xlAutomatic, xlColorIndexNone, xlColorIndexAutomatic, xlPatternNone = 1, -4105, -4142, -4105, -4142
xlCellTypeBlanks, xlCellTypeConstants, xlCellTypeFormulas, xlCellTypeVisible, xlCellTypeLastCell = 4, 2, -4123, 12, 11
xlNumbers, xlTextValues, xlLogical, xlErrors = 1, 2, 4, 16
xlSheetVisible, xlSheetHidden, xlSheetVeryHidden, xlVeryHidden = -1, 0, 2, 2
xlDelimited, xlFixedWidth, xlDoubleQuote, xlTextQualifierDoubleQuote = 1, 2, 1, 1
xlGeneralFormat, xlTextFormat, xlMDYFormat, xlDMYFormat, xlYMDFormat, xlSkipColumn = 1, 2, 3, 4, 5, 9
xlAdd, xlSubtract, xlMultiply, xlDivide, xlPasteSpecialOperationAdd, xlPasteSpecialOperationSubtract, xlPasteSpecialOperationMultiply, xlPasteSpecialOperationDivide, xlPasteSpecialOperationNone = 2, 3, 4, 5, 2, 3, 4, 5, -4142
xlCalculationAutomatic, xlCalculationManual, xlCalculationSemiautomatic = -4105, -4135, 2
xlSortNormal, xlSortTextAsNumbers, xlSortOnValues, xlTopToBottom, xlLeftToRight, xlPinYin, xlStroke, xlSortColumns, xlSortRows = 0, 1, 0, 1, 2, 1, 2, 1, 2
xlAnd, xlOr, xlFilterValues, xlTop10Items, xlFilterCopy, xlFilterInPlace = 1, 2, 7, 3, 2, 1
xlContext, xlLTR, xlRTL, xlUnderlineStyleNone, xlUnderlineStyleSingle, xlUnderlineStyleDouble = -5002, -5003, -5004, -4142, 2, -4119
xlFillDefault, xlFillCopy, xlFillSeries, xlFillFormats, xlFillValues, xlFillDays, xlFillWeekdays, xlFillMonths, xlFillYears = range(9)
xlA1, xlR1C1, xlPortrait, xlLandscape, xlPaperA4, xlPaperA3, xlWBATWorksheet, xlCopy, xlCut, xlNormal, xlThemeColorDark1, xlThemeColorLight1, xlMaximized, xlMinimized = 1, -4150, 1, 2, 9, 8, -4167, 1, 2, -4143, 1, 2, -4137, -4140
xlOpenXMLWorkbook, xlOpenXMLWorkbookMacroEnabled, xlExcel8, xlCSV, xlWorkbookDefault, xlTypePDF, xlWorkbookNormal = 51, 52, 56, 6, 51, 0, -4143
vbCrLf, vbCr, vbLf, vbNewLine, vbTab, vbNullString, vbNullChar = "\r\n", "\r", "\n", "\r\n", "\t", "", "\0"
vbOKOnly, vbOKCancel, vbAbortRetryIgnore, vbYesNoCancel, vbYesNo, vbRetryCancel, vbCritical, vbQuestion, vbExclamation, vbInformation, vbDefaultButton1, vbDefaultButton2, vbDefaultButton3, vbApplicationModal, vbSystemModal = 0, 1, 2, 3, 4, 5, 16, 32, 48, 64, 0, 256, 512, 0, 4096
vbOK, vbCancel, vbAbort, vbRetry, vbIgnore, vbYes, vbNo = 1, 2, 3, 4, 5, 6, 7
vbBinaryCompare, vbTextCompare, vbDatabaseCompare, BinaryCompare, TextCompare = 0, 1, 2, 0, 1
vbUseSystemDayOfWeek, vbSunday, vbMonday, vbTuesday, vbWednesday, vbThursday, vbFriday, vbSaturday = 0, 1, 2, 3, 4, 5, 6, 7
vbEmpty, vbNull, vbInteger, vbLong, vbSingle, vbDouble, vbCurrency, vbDate, vbString, vbObject, vbError, vbBoolean, vbVariant, vbArray = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 8192
vbBlack, vbRed, vbGreen, vbYellow, vbBlue, vbMagenta, vbCyan, vbWhite = 0, 0xFF, 0xFF00, 0xFFFF, 0xFF0000, 0xFF00FF, 0xFFFF00, 0xFFFFFF
vbGeneralDate, vbLongDate, vbShortDate, vbLongTime, vbShortTime, vbUseSystem, vbFirstJan1, vbFirstFourDays, vbFirstFullWeek = 0, 1, 2, 3, 4, 0, 1, 2, 3

_PALETTE = [0, 0xFFFFFF, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00, 0xFF00FF, 0x00FFFF, 0x800000, 0x008000, 0x000080, 0x808000, 0x800080, 0x008080, 0xC0C0C0, 0x808080, 0x9999FF, 0x993366, 0xFFFFCC, 0xCCFFFF, 0x660066, 0xFF8080, 0x0066CC, 0xCCCCFF,
            0x000080, 0xFF00FF, 0xFFFF00, 0x00FFFF, 0x800080, 0x800000, 0x008080, 0x0000FF, 0x00CCFF, 0xCCFFFF, 0xCCFFCC, 0xFFFF99, 0x99CCFF, 0xFF99CC, 0xCC99FF, 0xFFCC99, 0x3366FF, 0x33CCCC, 0x99CC00, 0xFFCC00, 0xFF9900, 0xFF6600, 0x666699, 0x969696,
            0x003366, 0x339966, 0x003300, 0x333300, 0x993300, 0x993366, 0x333399, 0x333333]


def _argb(bgr: int) -> str:
    n = int(number(bgr))
    return f"FF{n & 255:02X}{n >> 8 & 255:02X}{n >> 16 & 255:02X}"


def _bgr(color) -> int | None:
    rgb = getattr(color, "rgb", None)
    if color is None or color.type != "rgb" or not isinstance(rgb, str):
        return None
    return int(rgb[-2:] + rgb[-4:-2] + rgb[-6:-4], 16)


# ================================================================ formulas (the common functions only)
class _Formula:
    """Works out a formula of a sheet. An unknown function gives NotSupported"""
    PREC = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}

    def __init__(self, sheet: "Sheet", formula: str, depth: int):
        if depth > 60:
            raise NotSupported("formulas that refer to each other too deeply")
        self.sheet, self.depth = sheet, depth
        self.items = [t for t in Tokenizer(formula).items if t.type != "WHITE-SPACE"]
        self.i = 0

    def value(self):
        x = self._expr(0)
        if self.i < len(self.items):
            raise NotSupported("this kind of formula")
        if isinstance(x, Range):
            x = x._first_value(self.depth)
        return 0.0 if x is None else x

    def _next(self):
        return self.items[self.i] if self.i < len(self.items) else None

    def _scalar(self, x):
        return x._first_value(self.depth) if isinstance(x, Range) else x

    def _expr(self, level: int):
        t = self._next()
        if t is None:
            raise NotSupported("this kind of formula")
        if t.type == "OPERATOR-PREFIX":
            self.i += 1
            x = self._scalar(self._expr(5))
            a = -_calc(x) if t.value == "-" else _calc(x)
        else:
            a = self._operand()
        while (t := self._next()) is not None and t.type in ("OPERATOR-INFIX", "OPERATOR-POSTFIX"):
            if t.type == "OPERATOR-POSTFIX":
                self.i += 1
                a = _calc(self._scalar(a)) / 100
                continue
            p = self.PREC.get(t.value)
            if p is None:
                raise NotSupported(f"{t.value} in a formula")
            if p <= level:
                break
            self.i += 1
            b = self._scalar(self._expr(p))
            a = self._apply(t.value, self._scalar(a), b)
        return a

    @staticmethod
    def _apply(op: str, a, b):
        for x in (a, b):
            if isinstance(x, CellError):
                return x
        if op == "&":
            return _formula_text(a) + _formula_text(b)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            c = _compare_cells(a, b)
            return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]
        a, b = _calc(a), _calc(b)
        if isinstance(a, CellError) or isinstance(b, CellError):
            return a if isinstance(a, CellError) else b
        if op == "/":
            return a / b if b else CellError("#DIV/0!")
        return a + b if op == "+" else a - b if op == "-" else a * b if op == "*" else float(a) ** b

    def _operand(self):
        t = self._next()
        self.i += 1
        if t.type == "OPERAND":
            if t.subtype == "NUMBER":
                return float(t.value)
            if t.subtype == "TEXT":
                return t.value[1:-1].replace('""', '"')
            if t.subtype == "LOGICAL":
                return t.value.upper() == "TRUE"
            if t.subtype == "ERROR":
                return CellError(t.value)
            return self._reference(t.value)
        if t.type == "PAREN" and t.subtype == "OPEN":
            x = self._expr(0)
            self.i += 1
            return x
        if t.type == "FUNC" and t.subtype == "OPEN":
            name, args = t.value[:-1].upper().removeprefix("_XLFN."), []
            lazy = {"IF": _f_if, "IFERROR": _f_iferror}
            while True:
                n = self._next()
                if n is None:
                    raise NotSupported("this kind of formula")
                if n.type == "FUNC" and n.subtype == "CLOSE":
                    self.i += 1
                    break
                if n.type == "SEP":
                    self.i += 1
                    if (m := self._next()) is not None and (m.type == "SEP" or m.type == "FUNC" and m.subtype == "CLOSE"):
                        args.append(None)
                    continue
                args.append(self._expr(0))
            if name in lazy:
                return lazy[name](*[self._scalar(a) for a in args])
            return _call_function(name, args, self)
        raise NotSupported("this kind of formula")

    def _reference(self, ref: str):
        book, sheet, m = self.sheet.Parent, self.sheet, re.match(r"^(?:'((?:[^']|'')+)'|([^!']+))!(.+)$", ref)
        if m:
            name, ref = (m[1] or m[2]).replace("''", "'"), m[3]
            if "[" in name:
                raise NotSupported("a formula that looks into another workbook")
            sheet = book.Sheets(name)
        if re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?|\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|\$?\d+:\$?\d+", ref):
            return sheet.Range(ref)
        d = next((d for k, d in book.wb.defined_names.items() if k.lower() == ref.lower()), None)
        if d is not None and d.attr_text and not re.search(r"![$A-Za-z0-9:,]+$", d.attr_text):          # a name for a value: VATRate = 0.2
            return _Formula(self.sheet, "=" + d.attr_text, self.depth + 1).value()
        return book._named(ref)


def _calc(x):
    if x is None:
        return 0.0
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, CellError):
        return x
    if isinstance(x, str):
        n = _parse_number(x, True)
        return CellError("#VALUE!") if n is None else n
    return float(serial(x)) if _is_date(x) else float(x)


def _formula_text(x) -> str:
    return "TRUE" if x is True else "FALSE" if x is False else _digits(serial(x)) if _is_date(x) else text(x)


def _f_if(c, a=True, b=False):
    if isinstance(c, CellError):
        return c
    return (0.0 if a is None else a) if _calc(c) else 0.0 if b is None else b


def _f_iferror(a, b):
    return b if isinstance(a, CellError) else a


def _compare_cells(a, b) -> int:
    """The order of Excel: numbers < texts < TRUE/FALSE"""
    if a is None:
        a = "" if isinstance(b, str) else False if isinstance(b, bool) else 0.0
    if b is None:
        b = "" if isinstance(a, str) else False if isinstance(a, bool) else 0.0
    order = lambda x: 2 if isinstance(x, bool) else 1 if isinstance(x, str) else 0       # noqa: E731
    if order(a) != order(b):
        return (order(a) > order(b)) - (order(a) < order(b))
    if order(a) == 1:
        a, b = _sort_text(a), _sort_text(b)
    elif order(a) == 0:
        a, b = _calc(a), _calc(b)
    return (a > b) - (a < b)


_ORDER = {c: i for i, c in enumerate(" _,;:!?.\"()[]{}@*/\\&#%`^+<=>|~$£€0123456789")}


def _sort_text(s: str):
    """The order of a sort. British and American Excel: signs, digits, letters without regard to capitals and accents; an apostrophe or a hyphen only counts between words that are otherwise equal.
    Japanese Excel: by the reading of the characters, which the file does not tell, so they are put in the order of their Shift JIS codes"""
    if not _japan():
        plain = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))
        bare = [(_ORDER[c], "") if c in _ORDER else (99, c) for c in plain if c not in "'\u2019-"]
        return bare, len(plain) - len(bare), s.lower()
    n = unicodedata.normalize("NFKC", s).lower()
    n = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in n)
    return [tuple(c.encode("cp932", "replace").rjust(2, b"\0")) for c in n]


def _flat(args, depth=0, cells=True):
    """The arguments of a function one value at a time, with the note whether it came from a cell"""
    for a in args:
        if isinstance(a, Range):
            for v in a._values(depth):
                yield v, True
        elif isinstance(a, Array_):
            for v in a:
                yield v, True
        else:
            yield a, False


def _numbers(args, depth=0) -> list[float]:
    out = []
    for v, cell in _flat(args, depth):
        if isinstance(v, CellError):
            raise _FormulaError(v)
        if cell:
            if not isinstance(v, (str, bool)) and v is not None:
                out.append(float(number(v)))
        elif v is not None:
            n = _calc(v)
            if isinstance(n, CellError):
                raise _FormulaError(n)
            out.append(n)
    return out


class _FormulaError(Exception):
    def __init__(self, value):
        self.value = value


def _criteria(c, typed: bool = False):
    """A condition like >=100 or Smith*"""
    if isinstance(c, Range):
        c = c._first_value()
    if not isinstance(c, str):
        c = 0 if c is None else c
        if isinstance(c, bool):
            return lambda v: v is c
        # 2005 stored as text counts like the number 2005, as in COUNTIF
        return lambda v: v is not None and not isinstance(v, bool) and (_parse_number(v) if isinstance(v, str) else number(v)) == number(c)
    m = re.match(r"(<=|>=|<>|=|<|>)?(.*)", c, re.S)
    op, body = m[1] or "=", m[2]
    n = _parse_number(body, True)
    if n is None and (d := _parse_date(body, typed)) is not None:
        n = serial(d)
    if n is not None:
        test = {"=": lambda x: x == n, "<>": lambda x: x != n, "<": lambda x: x < n, ">": lambda x: x > n, "<=": lambda x: x <= n, ">=": lambda x: x >= n}[op]

        def by_number(v) -> bool:
            if isinstance(v, str) and op in ("=", "<>"):
                v = _parse_number(v)
            if v is None or isinstance(v, (str, bool)):
                return op == "<>"
            return test(number(v))
        return by_number
    if op in ("=", "<>"):
        if body == "" and m[1]:
            return lambda v: (v is None) == (op == "=")
        p = re.compile("".join(".*" if x == "*" else "." if x == "?" else re.escape(x[-1]) for x in re.findall(r"~[*?~]|.", _fold(body), re.S)), re.S)
        return lambda v: (isinstance(v, str) and p.fullmatch(_fold(v)) is not None or body == "" and v is None) == (op == "=")
    sign = {"<": (-1,), ">": (1,), "<=": (-1, 0), ">=": (1, 0)}[op]
    return lambda v: isinstance(v, str) and _compare_cells(v, body) in sign


def _round_half_up(x: float, digits: int, how=ROUND_HALF_UP) -> float:
    return float(Decimal(f"{x:.15g}").quantize(Decimal(1).scaleb(-digits), how))


class _Functions:
    """WorksheetFunction, and the functions of formulas"""

    def __init__(self, strict: bool):
        self.strict = strict        # WorksheetFunction.X stops with an error, Application.X returns an error value

    def _go(self, name: str, args):
        r = _call_function(name.upper().replace("_", "."), [a for a in args if a is not Missing], None)
        if isinstance(r, CellError) and self.strict:
            raise VBAError(1004, f"Unable to get the {name} property of the WorksheetFunction class")
        return r

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        if name.upper().replace("_", ".") not in _TABLE:
            raise NotSupported(f"WorksheetFunction.{name}")
        return lambda *args: self._go(name, args)


def _call_function(name: str, args: list, formula: _Formula | None):
    f = _TABLE.get(name)
    if f is None:
        raise NotSupported(f"the function {name}")
    depth = formula.depth if formula else 0
    try:
        return f(args, depth)
    except _FormulaError as exc:
        return exc.value
    except VBAError as exc:
        if exc.number == 13:
            return CellError("#VALUE!")
        raise


def _one(x, depth=0):
    return x._first_value(depth) if isinstance(x, Range) else x


def _n(x, depth=0) -> float:
    r = _calc(_one(x, depth))
    if isinstance(r, CellError):
        raise _FormulaError(r)
    return r


def _grid(x) -> tuple[int, int, object]:
    """(rows, columns, function that takes a value out), for a range and an array alike"""
    if isinstance(x, Range):
        return x._rows, x._cols, lambda r, c: x._at(r, c)
    if isinstance(x, Array_):
        if len(x.bounds) == 1:
            s, e = x.bounds[0]
            return 1, e - s + 1, lambda r, c: x[s + c - 1]
        (a, b), (c0, d) = x.bounds
        return b - a + 1, d - c0 + 1, lambda r, c: x[a + r - 1, c0 + c - 1]
    return 1, 1, lambda r, c: x


def _f_vlookup(a, depth, across=False):
    key, table, col = _one(a[0], depth), a[1], int(_n(a[2], depth))
    near = len(a) < 4 or a[3] is None or bool(_n(a[3], depth))
    rows, cols, get = _grid(table)
    pick = (lambda i, k: get(k, i)) if across else get
    count, width = (cols, rows) if across else (rows, cols)
    if col < 1 or col > width:
        return CellError("#REF!" if col > width else "#VALUE!")
    found = _lookup(key, count, lambda i: pick(i, 1), 1 if near else 0)
    if not found:
        return CellError("#N/A")
    v = pick(found, col)
    return 0.0 if v is None else v


def _lookup(key, count: int, get, mode: int) -> int:
    if key is None:
        key = 0.0
    if mode == 0:
        test = _criteria("=" + key) if isinstance(key, str) and key and any(c in key for c in "*?~") else (lambda v: v is not None and _compare_cells(v, key) == 0 and isinstance(v, str) == isinstance(key, str))
        return next((i for i in range(1, count + 1) if test(get(i))), 0)
    best = 0
    for i in range(1, count + 1):
        v = get(i)
        if v is None or isinstance(v, str) != isinstance(key, str):
            continue
        c = _compare_cells(v, key) * (1 if mode > 0 else -1)
        if c <= 0:
            best = i
        else:
            break
    return best


def _f_match(a, depth):
    mode = 1 if len(a) < 3 or a[2] is None else int(_n(a[2], depth))
    rows, cols, get = _grid(a[1])
    if rows > 1 and cols > 1:
        return CellError("#N/A")
    i = _lookup(_one(a[0], depth), max(rows, cols), (lambda i: get(i, 1)) if rows > 1 else (lambda i: get(1, i)), (mode > 0) - (mode < 0))
    return float(i) if i else CellError("#N/A")


def _f_index(a, depth):
    rows, cols, get = _grid(a[0])
    r = int(_n(a[1], depth)) if len(a) > 1 and a[1] is not None else 0
    c = int(_n(a[2], depth)) if len(a) > 2 and a[2] is not None else 0
    if len(a) < 3 and rows == 1:
        r, c = 1, r
    c = c or (1 if cols == 1 else 0)
    r = r or (1 if rows == 1 else 0)
    if r > rows or c > cols:
        return CellError("#REF!")
    if not r or not c:
        if isinstance(a[0], Array_):
            items = [get(i, c) for i in range(1, rows + 1)] if c else [get(r, i) for i in range(1, cols + 1)]
            return Array_([(1, len(items))], None, items)
        raise NotSupported("INDEX that returns a whole row or column")
    return get(r, c)


def _ifs(a, depth, pairs_from: int):
    pairs = a[pairs_from:]
    grids = [(_grid(pairs[i]), _criteria(pairs[i + 1])) for i in range(0, len(pairs), 2)]
    rows, cols, _ = grids[0][0]
    if isinstance(pairs[0], Range):     # of whole columns only the part in use
        rows = max(min(p._rows, p._used_rows()) for p in pairs[::2] if isinstance(p, Range))
        cols = min(cols, max(p._used_cols() for p in pairs[::2] if isinstance(p, Range)))
    for r in range(1, rows + 1):
        for c in range(1, cols + 1):
            if all(test(get(r, c)) for (_, _, get), test in grids):
                yield r, c


def _f_sumifs(a, depth):
    get = _grid(a[0])[2]
    return math.fsum(float(number(v)) for r, c in _ifs(a, depth, 1) if (v := get(r, c)) is not None and not isinstance(v, (str, bool)))


def _f_sumif(a, depth):
    return _f_sumifs([a[2] if len(a) > 2 and a[2] is not None else a[0], a[0], a[1]], depth)


def _f_averageifs(a, depth):
    get = _grid(a[0])[2]
    v = [float(number(x)) for r, c in _ifs(a, depth, 1) if (x := get(r, c)) is not None and not isinstance(x, (str, bool))]
    return math.fsum(v) / len(v) if v else CellError("#DIV/0!")


def _f_average(a, depth):
    v = _numbers(a, depth)
    return math.fsum(v) / len(v) if v else CellError("#DIV/0!")


def _f_sumproduct(a, depth):
    grids = [_grid(x) for x in a]
    rows, cols, _ = grids[0]
    return math.fsum(math.prod(float(number(v)) if (v := g(r, c)) is not None and not isinstance(v, (str, bool)) else 0.0 for _, _, g in grids) for r in range(1, rows + 1) for c in range(1, cols + 1))


def _nth(a, depth, largest: bool):
    v, k = sorted(_numbers(a[:1], depth), reverse=largest), int(_n(a[1], depth))
    return v[k - 1] if 1 <= k <= len(v) else CellError("#NUM!")


def _f_rank(a, depth):
    x, v, up = _n(a[0], depth), _numbers([a[1]], depth), len(a) > 2 and a[2] is not None and bool(_n(a[2], depth))
    return float(1 + sum(n < x if up else n > x for n in v)) if x in v else CellError("#N/A")


def _f_find(a, depth, exact: bool):
    f, s, start = _formula_text(_one(a[0], depth)), _formula_text(_one(a[1], depth)), int(_n(a[2], depth)) if len(a) > 2 else 1
    i = s.find(f, start - 1) if exact else _fold(s).find(_fold(f), start - 1)
    return float(i + 1) if i >= 0 else CellError("#VALUE!")


def _f_text(a, depth):
    x, f = _one(a[0], depth), _formula_text(_one(a[1], depth))
    if isinstance(x, str):
        n = _parse_number(x, True)
        if n is None:
            return x
        x = n
    if _date_like(f):
        return _format_date(x if _is_date(x) else from_serial(_calc(x)), f, True)
    return _format_number(_calc(x), f)


def _f_networkdays(a, depth):
    s, e = (int(_n(x, depth)) for x in a[:2])
    off = {int(n) for n in _numbers(a[2:3], depth)} if len(a) > 2 else set()
    sign, (s, e) = (1, (s, e)) if s <= e else (-1, (e, s))
    return float(sign * sum(1 for d in range(s, e + 1) if from_serial(d).weekday() < 5 and d not in off))


def _f_workday(a, depth):
    d, n = int(_n(a[0], depth)), int(_n(a[1], depth))
    off = {int(x) for x in _numbers(a[2:3], depth)} if len(a) > 2 else set()
    step = 1 if n >= 0 else -1
    while n:
        d += step
        if from_serial(d).weekday() < 5 and d not in off:
            n -= step
    return float(d)


def _f_transpose(a, depth):
    rows, cols, get = _grid(a[0])
    return Array_([(1, cols), (1, rows)], None, [get(r, c) for c in range(1, cols + 1) for r in range(1, rows + 1)]) if cols > 1 or not isinstance(a[0], (Range, Array_)) else Array_([(1, rows)], None, [get(r, 1) for r in range(1, rows + 1)])


def _f_weeknum(day, kind: int) -> float:
    if kind == 21:
        return float(day.isocalendar()[1])
    first = {1: 1, 2: 2, **{10 + i: i % 7 + 1 for i in range(1, 8)}}.get(kind)
    return CellError("#NUM!") if first is None else float(_week_of(day, first, 1))


def _dt_of(x, depth=0):
    v = _one(x, depth)
    return v if _is_date(v) else from_serial(_n(v, depth))


def _multiple(a, depth, up: bool):
    x, m = _n(a[0], depth), _n(a[1], depth) if len(a) > 1 else 1.0
    if not m:
        return 0.0
    q = Decimal(f"{x:.15g}") / Decimal(f"{m:.15g}")
    return float(Decimal(math.ceil(q) if up else math.floor(q)) * Decimal(f"{m:.15g}"))


_TABLE = {
    "SUM": lambda a, d: math.fsum(_numbers(a, d)), "SUMIF": _f_sumif, "SUMIFS": _f_sumifs, "SUMPRODUCT": _f_sumproduct, "PRODUCT": lambda a, d: math.prod(_numbers(a, d)),
    "COUNT": lambda a, d: float(sum(1 for v, cell in _flat(a, d) if v is not None and not isinstance(v, (str, bool)))), "COUNTA": lambda a, d: float(sum(v is not None for v, _ in _flat(a, d))),
    "COUNTBLANK": lambda a, d: float(sum(v is None or v == "" for x in a for v, _ in ((x._at(r, c), 0) for r in range(1, x._rows + 1) for c in range(1, x._cols + 1)))),
    "COUNTIF": lambda a, d: float(sum(1 for _ in _ifs(a, d, 0))), "COUNTIFS": lambda a, d: float(sum(1 for _ in _ifs(a, d, 0))), "AVERAGE": _f_average, "AVERAGEIF": lambda a, d: _f_averageifs([a[2] if len(a) > 2 else a[0], a[0], a[1]], d), "AVERAGEIFS": _f_averageifs,
    "MAX": lambda a, d: max(_numbers(a, d), default=0.0), "MIN": lambda a, d: min(_numbers(a, d), default=0.0), "LARGE": lambda a, d: _nth(a, d, True), "SMALL": lambda a, d: _nth(a, d, False), "RANK": _f_rank, "RANK.EQ": _f_rank,
    "MEDIAN": lambda a, d: (lambda v: (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2)(sorted(_numbers(a, d))),
    "ROUND": lambda a, d: _round_half_up(_n(a[0], d), int(_n(a[1], d)) if len(a) > 1 else 0), "ROUNDUP": lambda a, d: _round_half_up(_n(a[0], d), int(_n(a[1], d)), "ROUND_UP"), "ROUNDDOWN": lambda a, d: _round_half_up(_n(a[0], d), int(_n(a[1], d)), "ROUND_DOWN"),
    "INT": lambda a, d: float(math.floor(_n(a[0], d))), "TRUNC": lambda a, d: _round_half_up(_n(a[0], d), int(_n(a[1], d)) if len(a) > 1 else 0, "ROUND_DOWN"), "ABS": lambda a, d: abs(_n(a[0], d)), "MOD": lambda a, d: math.fmod(_n(a[0], d), _n(a[1], d)) if (_n(a[0], d) < 0) == (_n(a[1], d) < 0) else _n(a[0], d) - _n(a[1], d) * math.floor(_n(a[0], d) / _n(a[1], d)),
    "SQRT": lambda a, d: math.sqrt(_n(a[0], d)), "POWER": lambda a, d: _n(a[0], d) ** _n(a[1], d), "SIGN": lambda a, d: float((_n(a[0], d) > 0) - (_n(a[0], d) < 0)), "CEILING": lambda a, d: _multiple(a, d, True), "FLOOR": lambda a, d: _multiple(a, d, False),
    "VLOOKUP": _f_vlookup, "HLOOKUP": lambda a, d: _f_vlookup(a, d, True), "MATCH": _f_match, "INDEX": _f_index, "TRANSPOSE": _f_transpose,
    "AND": lambda a, d: all(bool(_calc(v)) for v, _ in _flat(a, d) if v is not None), "OR": lambda a, d: any(bool(_calc(v)) for v, _ in _flat(a, d) if v is not None), "IFERROR": lambda a, d: _f_iferror(_one(a[0], d), _one(a[1], d)), "IFNA": lambda a, d: _one(a[1], d) if _one(a[0], d) == "#N/A" and isinstance(_one(a[0], d), CellError) else _one(a[0], d), "NOT": lambda a, d: not _n(a[0], d), "TRUE": lambda a, d: True, "FALSE": lambda a, d: False,
    "ISERROR": lambda a, d: isinstance(_one(a[0], d), CellError), "ISNA": lambda a, d: _one(a[0], d) == "#N/A" and isinstance(_one(a[0], d), CellError), "ISBLANK": lambda a, d: _one(a[0], d) is None, "ISNUMBER": lambda a, d: _one(a[0], d) is not None and not isinstance(_one(a[0], d), (str, bool)), "ISTEXT": lambda a, d: isinstance(_one(a[0], d), str) and not isinstance(_one(a[0], d), CellError), "NA": lambda a, d: CellError("#N/A"),
    "LEN": lambda a, d: float(len(_formula_text(_one(a[0], d)))), "LEFT": lambda a, d: _formula_text(_one(a[0], d))[:int(_n(a[1], d)) if len(a) > 1 else 1], "RIGHT": lambda a, d: (lambda s, n: s[-n:] if n else "")(_formula_text(_one(a[0], d)), int(_n(a[1], d)) if len(a) > 1 else 1),
    "MID": lambda a, d: _formula_text(_one(a[0], d))[int(_n(a[1], d)) - 1:int(_n(a[1], d)) - 1 + int(_n(a[2], d))], "TRIM": lambda a, d: re.sub(r"([ \u3000])[ \u3000]+", r"\1", _formula_text(_one(a[0], d)).strip(" \u3000")), "UPPER": lambda a, d: _formula_text(_one(a[0], d)).upper(), "LOWER": lambda a, d: _formula_text(_one(a[0], d)).lower(),
    "PROPER": lambda a, d: _formula_text(_one(a[0], d)).title(), "SUBSTITUTE": lambda a, d: _formula_text(_one(a[0], d)).replace(_formula_text(_one(a[1], d)), _formula_text(_one(a[2], d))), "CONCATENATE": lambda a, d: "".join(_formula_text(_one(x, d)) for x in a), "CONCAT": lambda a, d: "".join(_formula_text(v) for v, _ in _flat(a, d)), "REPLACE": lambda a, d: (lambda s, i, n, new: s[:i - 1] + new + s[i - 1 + n:])(_formula_text(_one(a[0], d)), int(_n(a[1], d)), int(_n(a[2], d)), _formula_text(_one(a[3], d))), "REPT": lambda a, d: _formula_text(_one(a[0], d)) * int(_n(a[1], d)),
    "TEXT": _f_text, "VALUE": lambda a, d: _n(a[0], d), "FIND": lambda a, d: _f_find(a, d, True), "SEARCH": lambda a, d: _f_find(a, d, False), "EXACT": lambda a, d: _formula_text(_one(a[0], d)) == _formula_text(_one(a[1], d)), "CLEAN": lambda a, d: re.sub(r"[\x00-\x1f]", "", _formula_text(_one(a[0], d))),
    "ASC": lambda a, d: _narrow(_formula_text(_one(a[0], d))), "JIS": lambda a, d: _wide(_formula_text(_one(a[0], d))), "DBCS": lambda a, d: _wide(_formula_text(_one(a[0], d))),
    "TODAY": lambda a, d: app.today(), "NOW": lambda a, d: app.now(), "DATE": lambda a, d: DateSerial(_n(a[0], d), _n(a[1], d), _n(a[2], d)), "YEAR": lambda a, d: float(_dt_of(a[0], d).year), "MONTH": lambda a, d: float(_dt_of(a[0], d).month), "DAY": lambda a, d: float(_dt_of(a[0], d).day),
    "HOUR": lambda a, d: float(_dt_of(a[0], d).hour), "MINUTE": lambda a, d: float(_dt_of(a[0], d).minute), "SECOND": lambda a, d: float(_dt_of(a[0], d).second), "TIME": lambda a, d: (_n(a[0], d) * 3600 + _n(a[1], d) * 60 + _n(a[2], d)) / 86400,
    "WEEKDAY": lambda a, d: float({1: _dt_of(a[0], d).isoweekday() % 7 + 1, 2: _dt_of(a[0], d).isoweekday(), 3: _dt_of(a[0], d).weekday()}[int(_n(a[1], d)) if len(a) > 1 else 1]), "EOMONTH": lambda a, d: serial((lambda x: x.replace(day=calendar.monthrange(x.year, x.month)[1], hour=0, minute=0, second=0))(_add_months(_dt_of(a[0], d).replace(day=1), int(_n(a[1], d))))), "EDATE": lambda a, d: serial(_add_months(_dt_of(a[0], d), int(_n(a[1], d)))),
    "NETWORKDAYS": _f_networkdays, "WORKDAY": _f_workday, "DATEDIF": lambda a, d: (lambda s, e, u: float({"D": (e - s).days, "M": (e.year - s.year) * 12 + e.month - s.month - (e.day < s.day), "Y": e.year - s.year - ((e.month, e.day) < (s.month, s.day))}[u]))(_dt_of(a[0], d), _dt_of(a[1], d), str(_one(a[2], d)).upper()),
    "WEEKNUM": lambda a, d: _f_weeknum(_dt_of(a[0], d), int(_n(a[1], d)) if len(a) > 1 else 1), "ISOWEEKNUM": lambda a, d: float(_dt_of(a[0], d).isocalendar()[1]),
    "ROW": lambda a, d: float(a[0].Row), "COLUMN": lambda a, d: float(a[0].Column), "ROWS": lambda a, d: float(a[0]._rows), "COLUMNS": lambda a, d: float(a[0]._cols), "SUBTOTAL": lambda a, d: _f_subtotal(a, d), "CHAR": lambda a, d: Chr(_n(a[0], d)), "CODE": lambda a, d: float(Asc(_one(a[0], d))), "STDEV": lambda a, d: _stdev(_numbers(a, d)),
}


def _stdev(v):
    if len(v) < 2:
        return CellError("#DIV/0!")
    m = math.fsum(v) / len(v)
    return math.sqrt(math.fsum((x - m) ** 2 for x in v) / (len(v) - 1))


def _f_subtotal(a, depth):
    how = int(_n(a[0], depth))
    name = {1: "AVERAGE", 2: "COUNT", 3: "COUNTA", 4: "MAX", 5: "MIN", 6: "PRODUCT", 9: "SUM"}.get(how % 100)
    if name is None:
        raise NotSupported(f"SUBTOTAL({how})")
    cells = []
    for x in a[1:]:
        for r in range(1, min(x._rows, x._used_rows()) + 1):
            if x.sheet._row_hidden(x.r1 + r - 1, filtered=how < 100):
                continue
            cells += [x._at(r, c) for c in range(1, min(x._cols, x._used_cols()) + 1) if "SUBTOTAL(" not in str(x.sheet._raw(x.r1 + r - 1, x.c1 + c - 1) or "").upper()]
    return _TABLE[name]([Array_([(1, len(cells))], None, cells)], depth)


# ================================================================ workbook, sheet, cell
ROWS, COLS = 1048576, 16384
_REF = re.compile(r"(?P<sheet>(?:'(?:[^']|'')+'|[^\s'!,()+\-*/&=<>^:;\"]+)!)?(?P<a>\$?[A-Za-z]{1,3}\$?\d+)(?::(?P<b>\$?[A-Za-z]{1,3}\$?\d+))?(?![\w(])|(?P<cols>\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3})(?![\w(])|(?P<rows>\$?\d+:\$?\d+)")


def _split_ref(ref: str) -> tuple[bool, int, bool, int]:
    m = re.fullmatch(r"(\$?)([A-Za-z]{1,3})(\$?)(\d+)", ref)
    return bool(m[1]), column_index_from_string(m[2].upper()), bool(m[3]), int(m[4])


def _join_ref(ca: bool, c: int, ra: bool, r: int) -> str:
    return f"{'$' if ca else ''}{get_column_letter(c)}{'$' if ra else ''}{r}"


def _map_formula(formula: str, change) -> str:
    """Changes the addresses in a formula one by one. change(sheet, address 1, address 2) -> new address, or None (#REF!)"""
    if not isinstance(formula, str) or not formula.startswith("="):
        return formula
    out = ["="]
    for t in Tokenizer(formula).items:
        if t.type == "OPERAND" and t.subtype == "RANGE" and (m := _REF.fullmatch(t.value)) and m["a"]:
            sheet = (m["sheet"] or "")[:-1].strip("'").replace("''", "'")
            new = change(sheet, _split_ref(m["a"]), _split_ref(m["b"]) if m["b"] else None)
            out.append("#REF!" if new is None else (m["sheet"] or "") + ":".join(_join_ref(*x) for x in new))
        else:
            out.append(t.value)
    return "".join(out)


def _moved(formula: str, dr: int, dc: int) -> str:
    """The formula after copying (only addresses without $ move)"""
    def change(_s, a, b):
        out = []
        for ca, c, ra, r in (x for x in (a, b) if x):
            r, c = r if ra else r + dr, c if ca else c + dc
            if not (1 <= r <= ROWS and 1 <= c <= COLS):
                return None
            out.append((ca, c, ra, r))
        return out
    return _map_formula(formula, change)


def _to_r1c1(formula: str, row: int, col: int) -> str:
    def change(_s, a, b):
        return [a, b] if b else [a]
    if not isinstance(formula, str) or not formula.startswith("="):
        return formula
    out = ["="]
    for t in Tokenizer(formula).items:
        if t.type == "OPERAND" and t.subtype == "RANGE" and (m := _REF.fullmatch(t.value)) and m["a"]:
            def one(x):
                ca, c, ra, r = _split_ref(x)
                return ("R" + (str(r) if ra else f"[{r - row}]" if r != row else "")) + ("C" + (str(c) if ca else f"[{c - col}]" if c != col else ""))
            out.append((m["sheet"] or "") + one(m["a"]) + (":" + one(m["b"]) if m["b"] else ""))
        else:
            out.append(t.value)
    return "".join(out)


def _from_r1c1(formula: str, row: int, col: int) -> str:
    if not isinstance(formula, str) or not formula.startswith("="):
        return formula

    def line(rel, fix, here, column: bool) -> str:
        n = here if rel is None and fix is None else here + int(rel) if rel is not None else int(fix)
        return ("$" if fix is not None else "") + (get_column_letter(n) if column else str(n))

    def one(m):
        if m[5] is not None:            # whole columns or rows, like C1:C3 or R[1]
            column, parts = m[5][0] in "Cc", re.findall(r"[RCrc](?:\[(-?\d+)\]|(\d+))?", m[5])
            ends = [line(a or None, b or None, col if column else row, column) for a, b in parts]
            return f"{ends[0]}:{ends[-1]}"
        r = row if m[1] is None and m[2] is None else row + int(m[1]) if m[1] is not None else int(m[2])
        c = col if m[3] is None and m[4] is None else col + int(m[3]) if m[3] is not None else int(m[4])
        return _join_ref(m[4] is not None, c, m[2] is not None, r)
    parts = re.split(r'("(?:[^"]|"")*")', formula)
    return "".join(p if i % 2 else re.sub(r"(?<![A-Za-z0-9_.])R(?:\[(-?\d+)\]|(\d+))?C(?:\[(-?\d+)\]|(\d+))?(?![A-Za-z0-9_(\[])|(?<![A-Za-z0-9_.:$])(C(?:\[-?\d+\]|\d+)?(?::C(?:\[-?\d+\]|\d+)?)?|R(?:\[-?\d+\]|\d+)?(?::R(?:\[-?\d+\]|\d+)?)?)(?![A-Za-z0-9_(\[:!])", one, p) for i, p in enumerate(parts))


_DAY, _DAY_TIME = "mm-dd-yy", "m/d/yy h:mm"            # numbers 14 and 22 of the built-in formats: every Excel shows them in the way of its Windows
_BUILT_IN = {_DAY: "m/d/yyyy", _DAY_TIME: "m/d/yyyy h:mm"}         # what VBA calls them


def _typed_format(v: str, day) -> str:
    """The format that Excel gives a cell when something like 5%, 1,200, £12.50, 9:30 or 5 Apr 2026 is entered"""
    if day is None:
        money = _region("currency")
        if "%" in v:
            return "0.00%" if "." in v else "0%"
        if re.match(r"\s*[-+(]?[¥\\£$]", v):
            f = f'"{money}"#,##0' + (".00" if "." in v and not _japan() else "")
            return f'{f};[Red]"{money}"-#,##0' if _japan() else f"{f};[Red]\\-{f}"
        return ("#,##0.00" if "." in v else "#,##0") if "," in v else "General"
    if day.year < 1900:
        return "[h]:mm:ss" if day.date() != _EPOCH.date() else "h:mm" + (":ss" if v.count(":") > 1 else "") + (" AM/PM" if v.strip().lower().endswith("m") else "")
    if _japan() or ":" in v:
        return _DAY if ":" not in v else _DAY_TIME
    if re.search("[A-Za-z]", v):
        return "d-mmm-yy" if re.search(r"\d+\D+\d+", v) else "mmm-yy" if re.search(r"\d{4}", v) else "d-mmm"
    return _DAY if len(re.findall(r"\d+", v)) == 3 else "mmm-yy" if re.search(r"\d{4}", v) else "d-mmm"


class Sheet:
    """Worksheet"""

    def __init__(self, book: "Book", ws):
        self.__dict__.update(Parent=book, ws=ws, AutoFilterMode=ws.auto_filter.ref is not None, FilterMode=False, _filtered=set(), _sort=None, _looks={})

    def __eq__(self, other) -> bool:
        return isinstance(other, Sheet) and other.ws is self.ws

    def __hash__(self) -> int:
        return id(self.ws)

    @property
    def Tab(self) -> "Tab_":
        return Tab_(self)

    # -- values inside -------------------------------------------------------------------------------------
    def _cell(self, r: int, c: int):
        """A cell. A new one takes over the format that was given to its column, its row or the whole sheet"""
        cell = self.ws._cells.get((r, c))
        if cell is None:
            cell = self.ws.cell(r, c)
            d = self._looks.get(("row", r)) or self._looks.get(("col", c)) or self._looks.get("all")
            letter = get_column_letter(c)
            if d is None and letter in self.ws.column_dimensions and self.ws.column_dimensions[letter].has_style:
                d = self.ws.column_dimensions[letter]
            if d is not None:
                cell._style = _copy.copy(d._style)
        return cell

    def _raw(self, r: int, c: int):
        cell = self.ws._cells.get((r, c))
        return None if cell is None else cell.value

    def _get(self, r: int, c: int, depth: int = 0):
        """The value of a cell. A formula is worked out with the values of this moment"""
        cell = self.ws._cells.get((r, c))
        if cell is None or cell.value is None:
            return None
        v = cell.value
        if cell.data_type == "f" or isinstance(v, str) and v.startswith("=") and cell.data_type != "s":
            return self._calculate(r, c, v, depth)
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, _dt.datetime):
            return v
        if isinstance(v, _dt.date):
            return _dt.datetime(v.year, v.month, v.day)
        if isinstance(v, _dt.time):
            return _EPOCH + _dt.timedelta(hours=v.hour, minutes=v.minute, seconds=v.second)
        if isinstance(v, _dt.timedelta):
            return from_serial(v.total_seconds() / 86400)
        if cell.data_type == "e":
            return CellError(v)
        return str(v)

    def _calculate(self, r: int, c: int, formula, depth: int):
        if not isinstance(formula, str):
            raise NotSupported("using the value of an array formula")
        key = (r, c)
        cache = self.Parent._cache.setdefault(id(self.ws), {})
        if key in cache:
            return cache[key]
        try:
            v = _Formula(self, formula, depth + 1).value()
            if is_date_format(self.ws.cell(r, c).number_format) and isinstance(v, float):
                v = from_serial(v)
        except NotSupported:
            old = self.Parent._saved_value(self, r, c)
            if self.Parent._changed or old is None:
                raise
            v = old
        cache[key] = v
        return v

    def _put(self, r: int, c: int, v) -> None:
        """Puts a value into a cell. A text is read the way Excel reads it when it is typed in"""
        v = _v(v)
        if not (1 <= r <= ROWS and 1 <= c <= COLS):
            raise VBAError(1004)
        if v is Null or v is Nothing or isinstance(v, (Array_, Dictionary, Collection)):
            raise VBAError(13)
        cell = self._cell(r, c)
        if cell.__class__.__name__ == "MergedCell":
            return
        style = cell.number_format
        if isinstance(v, str) and not isinstance(v, CellError):
            if v == "":
                v = None
            elif style == "@":
                pass
            elif v.startswith("=") and len(v) > 1:
                self._set(cell, r, c, v, "f")
                return
            elif v.startswith("'"):
                self._set(cell, r, c, v[1:], "s")
                return
            else:
                n, d = _parse_number(v, True), None
                if n is None:
                    d = _parse_date(v, True)
                if (n is not None or d is not None) and style == "General":
                    cell.number_format = _typed_format(v.translate(_ZEN), d)
                if n is not None:
                    v = n
                elif d is not None:
                    v = d
                elif v.upper() in ("TRUE", "FALSE"):
                    v = v.upper() == "TRUE"
                elif v in ("#N/A", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!"):
                    self._set(cell, r, c, v, "e")
                    return
        if isinstance(v, CellError):
            self._set(cell, r, c, str(v), "e")
            return
        if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
            v = int(v)
        if isinstance(v, (_dt.datetime, _dt.date)):
            if style == "General":
                cell.number_format = "h:mm:ss" if v.year < 1900 else _DAY if (v.hour, v.minute, v.second) == (0, 0, 0) else _DAY_TIME
            elif style == "@":
                v = text(v)
            elif not is_date_format(style):
                v = serial(v)
                v = int(v) if v == int(v) else v
            if isinstance(v, _dt.datetime) and v.year < 1900:
                v = v.time() if v.date() == _EPOCH.date() else v - _EPOCH
        self._set(cell, r, c, v, "s" if isinstance(v, str) else None)

    def _set(self, cell, r: int, c: int, v, kind: str | None) -> None:
        cell.value = None
        if v is not None:
            if kind == "s":
                cell._value, cell.data_type = v, "s"
            elif kind in ("f", "e"):
                cell._value, cell.data_type = v, kind
            else:
                fmt = cell.number_format
                cell.value = v
                cell.number_format = fmt
        self.Parent._touch(self, r, c)

    def _bounds(self) -> tuple[int, int, int, int]:
        """The part in use (cells with values)"""
        keys = [k for k, x in self.ws._cells.items() if x.value is not None]
        if not keys:
            return 1, 1, 1, 1
        return min(r for r, _ in keys), min(c for _, c in keys), max(r for r, _ in keys), max(c for _, c in keys)

    def _row_hidden(self, r: int, filtered: bool = False) -> bool:
        if filtered:
            return r in self._filtered
        d = self.ws.row_dimensions
        return r in d and bool(d[r].hidden)

    # -- what VBA sees ------------------------------------------------------------------------------
    @property
    def Name(self) -> str:
        return self.ws.title

    @Name.setter
    def Name(self, v) -> None:
        new, old = text(v), self.ws.title
        if not new or len(new) > 31 or re.search(r"[:\\/?*\[\]]", new) or any(s.title.lower() == new.lower() for s in self.Parent.wb.worksheets if s is not self.ws):
            raise VBAError(1004, "That name is already taken. Try a different one.")
        self.ws.title = new
        quoted = lambda n: "'" + n.replace("'", "''") + "'" if re.search(r"[^\w\u3040-\u9fff]|^\d", n) else n        # noqa: E731
        for s in self.Parent.wb.worksheets:         # the formulas of the other sheets follow the new name
            for cell in list(s._cells.values()):
                if cell.data_type == "f" and isinstance(cell.value, str) and old in cell.value:
                    cell._value = re.sub(rf"(?:'{re.escape(old)}'|(?<![\w']){re.escape(old)})!", lambda _m: quoted(new) + "!", cell.value)

    @property
    def CodeName(self) -> str:
        return self.ws.sheet_properties.codeName or f"Sheet{self.Index}"

    @property
    def Index(self) -> int:
        return self.Parent.wb.worksheets.index(self.ws) + 1

    @property
    def Next(self):
        s = self.Parent.wb.worksheets
        return self.Parent._sheet(s[self.Index]) if self.Index < len(s) else Nothing

    @property
    def Previous(self):
        return self.Parent._sheet(self.Parent.wb.worksheets[self.Index - 2]) if self.Index > 1 else Nothing

    @property
    def Visible(self) -> int:
        return {"visible": -1, "hidden": 0, "veryHidden": 2}[self.ws.sheet_state]

    @Visible.setter
    def Visible(self, v) -> None:
        self.ws.sheet_state = {0: "hidden", 2: "veryHidden"}.get(int(number(v)), "visible")

    def Range(self, a, b=None) -> "Range":
        if isinstance(a, Range):
            b = a if b is None else b if isinstance(b, Range) else self.Range(b)
            return Range(a.sheet if a.sheet == b.sheet else self, [(min(a.r1, b.r1), min(a.c1, b.c1), max(a.r2, b.r2), max(a.c2, b.c2))])
        first = self._address(text(a))
        return first if b is None else self.Range(first, b)

    def _address(self, s: str) -> "Range":
        s, sheet = s.strip(), self
        m = re.match(r"^(?:'((?:[^']|'')+)'|([^!']+))!(.+)$", s)
        if m:
            sheet, s = self.Parent.Sheets((m[1] or m[2]).replace("''", "'")), m[3]
        areas = []
        for part in s.split(","):
            part = part.strip().replace("$", "")
            if re.fullmatch(r"[A-Za-z]{1,3}\d+(:[A-Za-z]{1,3}\d+)?|[A-Za-z]{1,3}:[A-Za-z]{1,3}|\d+:\d+", part):
                c1, r1, c2, r2 = range_boundaries(part.upper())
                r1, r2, c1, c2 = r1 or 1, r2 or ROWS, c1 or 1, c2 or COLS
                areas.append((min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)))
            else:
                named = self.Parent._named(part, self)
                sheet = named.sheet
                areas += named.areas
        if not areas:
            raise VBAError(1004)
        return Range(sheet, areas)

    def Cells(self, r=None, c=None) -> "Range":
        return Range(self, [(1, 1, ROWS, COLS)]) if r is None else Range(self, [(1, 1, ROWS, COLS)])(r, c)

    def Rows(self, r=None) -> "Range":
        return Range(self, [(1, 1, ROWS, COLS)], "row") if r is None else self._address(text(r) if isinstance(_v(r), str) and ":" in text(r) else f"{CLng(r)}:{CLng(r)}")._as("row")

    def Columns(self, c=None) -> "Range":
        if c is None:
            return Range(self, [(1, 1, ROWS, COLS)], "col")
        c = _v(c)
        name = c if isinstance(c, str) else get_column_letter(CLng(c))
        return self._address(name if ":" in name else f"{name}:{name}")._as("col")

    @property
    def UsedRange(self) -> "Range":
        """Cells that only have a format belong to it too, as in Excel"""
        keys = [k for k, x in self.ws._cells.items() if x.value is not None or x.has_style]
        if not keys:
            return Range(self, [(1, 1, 1, 1)])
        return Range(self, [(min(r for r, _ in keys), min(c for _, c in keys), max(r for r, _ in keys), max(c for _, c in keys))])

    def Paste(self, Destination=None, Link=False) -> None:
        if app._clip is None:
            raise VBAError(1004, "Paste method of Worksheet class failed")
        if Link is not Missing and truth(Link):
            raise NotSupported("Paste Link")
        source, cut = app._clip
        to = Destination if isinstance(Destination, Range) else app.Selection if app.Selection.sheet == self else self.Range("A1")
        if cut:
            source._move_to(to)
            app._clip = None
        else:
            source._paste_to(to, xlPasteAll, False, False)

    def Activate(self) -> None:
        self.Parent.wb.active = self.Parent.wb.worksheets.index(self.ws)
        app.book = self.Parent

    def Select(self, _replace=True) -> None:
        self.Activate()

    def Calculate(self) -> None:
        self.Parent._cache.clear()

    def Delete(self) -> None:
        if len(self.Parent.wb.worksheets) == 1:
            raise VBAError(1004)
        active = self.Parent.wb.active is self.ws
        i = self.Index - 1
        self.Parent.wb.remove(self.ws)
        self.Parent._touch(self, 0, 0)
        if active:
            self.Parent.wb.active = min(i, len(self.Parent.wb.worksheets) - 1)

    def Copy(self, Before=Missing, After=Missing) -> None:
        if Before is Missing and After is Missing:
            raise External("copying a sheet to a new workbook")
        new = self.Parent.wb.copy_worksheet(self.ws)
        n, names = 2, {s.title.lower() for s in self.Parent.wb.worksheets if s is not new}
        while f"{self.ws.title} ({n})".lower() in names:
            n += 1
        new.title = f"{self.ws.title} ({n})"
        self.Parent._place(new, Before, After)
        for r, c in list(new._cells):
            self.Parent._touch(self.Parent._sheet(new), r, c)
        self.Parent.wb.active = self.Parent.wb.worksheets.index(new)

    def Move(self, Before=Missing, After=Missing) -> None:
        self.Parent._place(self.ws, Before, After)
        self.Activate()

    def Protect(self, Password="", DrawingObjects=True, Contents=True, Scenarios=True, UserInterfaceOnly=False, AllowFormattingCells=False, AllowFormattingColumns=False, AllowFormattingRows=False, AllowInsertingColumns=False,
                AllowInsertingRows=False, AllowInsertingHyperlinks=False, AllowDeletingColumns=False, AllowDeletingRows=False, AllowSorting=False, AllowFiltering=False, AllowUsingPivotTables=False) -> None:
        self.ws.protection.sheet = True
        if text(Password):
            self.ws.protection.password = text(Password)

    def Unprotect(self, _password="") -> None:
        self.ws.protection.sheet = False

    def ShowAllData(self) -> None:
        if not self._filtered:
            raise VBAError(1004)
        self._show_all()

    def _show_all(self) -> None:
        for r in self._filtered:
            self.ws.row_dimensions[r].hidden = False
        self._filtered.clear()
        self.__dict__["FilterMode"] = False

    def _end_filter(self) -> None:
        self._show_all()
        self.ws.auto_filter.ref = None
        self.ws.auto_filter.filterColumn = []
        self.__dict__["AutoFilterMode"] = False

    def __setattr__(self, name, value):
        if name == "AutoFilterMode":
            if not truth(value):
                self._end_filter()
            return
        if name in ("Name", "Visible"):
            object.__setattr__(self, name, value)
            return
        if name == "DisplayPageBreaks":
            return
        raise NotSupported(f"Worksheet.{name}")

    @property
    def PageSetup(self) -> "_Accept":
        return _Accept("PageSetup")

    @property
    def Sort(self) -> "_SheetSort":
        if self._sort is None:
            self.__dict__["_sort"] = _SheetSort(self)
        return self._sort

    def PrintOut(self, *_a, **_k):
        raise External("printing")

    PrintPreview = PrintOut

    def ExportAsFixedFormat(self, *_a, **_k):
        raise External("saving as PDF")

    def SaveAs(self, *_a, **_k):
        raise External("saving under a name")


class _Accept:
    """Settings that change no cell, such as those for printing. They are accepted and nothing happens"""

    def __init__(self, name: str):
        self.__dict__["name"] = name

    def __setattr__(self, _name, _value) -> None:
        pass

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        raise NotSupported(f"reading {self.name}.{name}")


class _Paint:
    """Interior, Font"""

    def __init__(self, target: "Range"):
        self.__dict__["target"] = target

    def _cells(self):
        return self.target._paintable()

    def _first(self):
        t = self.target
        return t.sheet._cell(t.r1, t.c1)

    def _touch(self) -> None:
        self.target.sheet.Parent._paint(self.target)


class Tab_:
    """The colour of a sheet tab"""

    def __init__(self, sheet):
        self.__dict__["sheet"] = sheet

    def __setattr__(self, name, value) -> None:
        v = int(number(value))
        color = {"Color": lambda: _argb(v), "ColorIndex": lambda: None if v in (xlNone, xlAutomatic, 0) else f"FF{_PALETTE[v - 1]:06X}", "ThemeColor": lambda: _Color(theme=v - 1)}.get(name)
        if color is not None:
            self.sheet.ws.sheet_properties.tabColor = color()


class Validation_:
    """Data validation"""
    TYPES = {1: "whole", 2: "decimal", 3: "list", 4: "date", 5: "time", 6: "textLength", 7: "custom"}
    SIGNS = {1: "between", 2: "notBetween", 3: "equal", 4: "notEqual", 5: "greaterThan", 6: "lessThan", 7: "greaterThanOrEqual", 8: "lessThanOrEqual"}

    def __init__(self, rng):
        self.__dict__["rng"], self.__dict__["rule"] = rng, None

    def Delete(self) -> None:
        from openpyxl.worksheet.cell_range import CellRange, MultiCellRange
        ws = self.rng.sheet.ws
        for old in list(ws.data_validations.dataValidation):
            left = []
            for part in old.sqref.ranges:
                pieces = [part.bounds]
                for r1, c1, r2, c2 in self.rng.areas:
                    pieces = [q for a1, b1, a2, b2 in pieces for q in ([(a1, b1, a2, b2)] if a2 < c1 or a1 > c2 or b2 < r1 or b1 > r2 else
                              [z for z in ((a1, b1, a2, r1 - 1), (a1, r2 + 1, a2, b2), (a1, max(b1, r1), c1 - 1, min(b2, r2)), (c2 + 1, max(b1, r1), a2, min(b2, r2))) if z[0] <= z[2] and z[1] <= z[3]])]
                left += [CellRange(min_col=p[0], min_row=p[1], max_col=p[2], max_row=p[3]) for p in pieces]
            if left:
                old.sqref = MultiCellRange(left)
            else:
                ws.data_validations.dataValidation.remove(old)

    def Add(self, Type=0, AlertStyle=1, Operator=1, Formula1=None, Formula2=None) -> None:
        from openpyxl.worksheet.datavalidation import DataValidation
        kind = self.TYPES.get(CLng(Type))
        if kind is None:
            return
        def formula(f):
            if f is None or f is Missing:
                return None
            f = text(f)
            return f[1:] if f.startswith("=") else f'"{f}"' if kind == "list" else f
        rule = DataValidation(type=kind, operator=None if kind in ("list", "custom") else self.SIGNS[CLng(Operator)], formula1=formula(Formula1), formula2=formula(Formula2), showErrorMessage=True, allow_blank=True)
        for r1, c1, r2, c2 in self.rng.areas:
            rule.add(f"{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r2}" if (r1, c1) != (r2, c2) else f"{get_column_letter(c1)}{r1}")
        self.rng.sheet.ws.add_data_validation(rule)
        self.__dict__["rule"] = rule

    def __setattr__(self, name, value) -> None:
        low = {"ErrorTitle": "errorTitle", "ErrorMessage": "error", "InputTitle": "promptTitle", "InputMessage": "prompt"}.get(name)
        for rule in self.rng.sheet.ws.data_validations.dataValidation:
            if low and any(f"{get_column_letter(self.rng.c1)}{self.rng.r1}" in p for p in rule.sqref.ranges):
                setattr(rule, low, text(value))


class Interior(_Paint):
    def _fill(self, color: str | None) -> None:
        for cell in self._cells():
            cell.fill = PatternFill(fill_type=None) if color is None else PatternFill("solid", start_color=color, end_color=color)
        self._touch()

    def __setattr__(self, name, value) -> None:
        v = int(number(value))
        if name == "Color":
            self._fill(_argb(v))
        elif name == "ColorIndex":
            self._fill(None if v in (xlNone, xlAutomatic, 0) else f"FF{_PALETTE[v - 1]:06X}")
        elif name == "Pattern":
            if v == xlNone:
                self._fill(None)
        elif name == "ThemeColor":
            for cell in self._cells():
                cell.fill = PatternFill("solid", start_color=_Color(theme=v - 1), end_color=_Color(indexed=64))
            self._touch()
        elif name == "TintAndShade":
            for cell in list(self._cells()):
                c = cell.fill.start_color if cell.fill is not None and cell.fill.fill_type == "solid" else None
                if c is not None and (c.type == "theme" or number(value)):
                    cell.fill = PatternFill("solid", start_color=_Color(theme=c.theme, tint=float(number(value))) if c.type == "theme" else _Color(rgb=c.rgb, tint=float(number(value))), end_color=_Color(indexed=64))
        elif name in ("PatternColorIndex", "PatternTintAndShade", "PatternColor"):
            pass
        else:
            raise NotSupported(f"Interior.{name}")

    @property
    def Color(self) -> int:
        f = self._first().fill
        return 0xFFFFFF if f is None or f.fill_type is None else _bgr(f.start_color) if _bgr(f.start_color) is not None else 0xFFFFFF

    @property
    def ColorIndex(self) -> int:
        f = self._first().fill
        if f is None or f.fill_type is None:
            return xlNone
        c = _bgr(f.start_color)
        rgb = None if c is None else (c & 255) << 16 | c & 0xFF00 | c >> 16
        return _PALETTE.index(rgb) + 1 if rgb in _PALETTE else 2


class Font_(_Paint):
    NAMES = {"ThemeColor": "color", "Bold": "b", "Italic": "i", "Size": "sz", "Name": "name", "Strikethrough": "strike", "Color": "color", "Underline": "u", "ColorIndex": "color"}

    def __setattr__(self, name, value) -> None:
        if name in ("TintAndShade", "FontStyle", "Superscript", "Subscript", "ThemeFont", "OutlineFont", "Shadow"):
            if name == "FontStyle":
                self.Bold = bool({"bold", "太字"} & set(re.split(r"[ ,]", text(value).lower())))
            return
        if name not in self.NAMES:
            raise NotSupported(f"Font.{name}")
        if name in ("Bold", "Italic", "Strikethrough"):
            new = truth(value)
        elif name == "Size":
            new = float(number(value))
        elif name == "Name":
            new = text(value)
        elif name == "Color":
            new = _argb(value)
        elif name == "ThemeColor":
            new = _Color(theme=int(number(value)) - 1)
        elif name == "ColorIndex":
            v = int(number(value))
            new = None if v in (xlAutomatic, xlNone, 0) else f"FF{_PALETTE[v - 1]:06X}"
        else:
            v = value if isinstance(value, bool) else int(number(value))
            new = "single" if v is True or v == 2 else "double" if v == xlDouble else None
        for cell in list(self._cells()):
            f = _copy.copy(cell.font)
            args = {k: getattr(f, k) for k in ("name", "sz", "b", "i", "color", "u", "strike", "vertAlign", "charset", "family")}
            args[self.NAMES[name]] = new
            cell.font = Font(**args)
        self._touch()

    def _get(self, name: str):
        return getattr(self._first().font, name)

    Bold = property(lambda s: bool(s._get("b")))
    Italic = property(lambda s: bool(s._get("i")))
    Size = property(lambda s: float(s._get("sz") or 11))
    Name = property(lambda s: s._get("name"))
    Strikethrough = property(lambda s: bool(s._get("strike")))
    Color = property(lambda s: _bgr(s._get("color")) or 0)

    @property
    def ColorIndex(self) -> int:
        c = _bgr(self._get("color"))
        rgb = None if c is None else (c & 255) << 16 | c & 0xFF00 | c >> 16
        return xlAutomatic if rgb is None else _PALETTE.index(rgb) + 1 if rgb in _PALETTE else 1


_LINE = {(1, 1): "hair", (1, 2): "thin", (1, -4138): "medium", (1, 4): "thick", (-4115, 2): "dashed", (-4115, -4138): "mediumDashed", (-4118, 2): "dotted", (-4118, 1): "dotted", (4, 2): "dashDot", (4, -4138): "mediumDashDot"}


class Borders(_Paint):
    def __init__(self, target: "Range", which: int | None = None):
        super().__init__(target)
        self.__dict__["which"] = which

    def __call__(self, which) -> "Borders":
        return Borders(self.target, int(number(which)))

    def _sides(self):
        """(cell, name of the side)"""
        for r1, c1, r2, c2 in (self.target._limited(a) for a in self.target.areas):
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    cell = self.target.sheet._cell(r, c)
                    w = self.which
                    sides = {None: ("left", "right", "top", "bottom"), 1: ("left",), 2: ("right",), 3: ("top",), 4: ("bottom",), 5: (), 6: (), 7: ("left",) if c == c1 else (), 8: ("top",) if r == r1 else (), 9: ("bottom",) if r == r2 else (), 10: ("right",) if c == c2 else (),
                             11: (("left",) if c > c1 else ()) + (("right",) if c < c2 else ()), 12: (("top",) if r > r1 else ()) + (("bottom",) if r < r2 else ())}.get(w)
                    if sides is None:
                        raise VBAError(1004)
                    for s in sides:
                        yield cell, s

    def _apply(self, change) -> None:
        for cell, side in self._sides():
            if cell.__class__.__name__ == "MergedCell":
                continue
            b = cell.border
            old = {k: getattr(b, k) or Side() for k in ("left", "right", "top", "bottom")}
            old[side] = change(old[side])
            cell.border = Border(**old)
        self._touch()

    def __setattr__(self, name, value) -> None:
        if name in ("TintAndShade", "ThemeColor"):
            return
        v = int(number(value))
        if name == "LineStyle":
            self._apply(lambda s: Side() if v == xlNone else Side(style="double" if v == xlDouble else _LINE.get((v, 2), "thin"), color=s.color))
        elif name == "Weight":
            self._apply(lambda s: Side(style=_LINE.get((1, v), "thin"), color=s.color))
        elif name == "Color":
            self._apply(lambda s: Side(style=s.style or "thin", color=_argb(v)))
        elif name == "ColorIndex":
            self._apply(lambda s: Side(style=s.style or "thin", color=None if v in (xlAutomatic, 0) else f"FF{_PALETTE[v - 1]:06X}"))
        else:
            raise NotSupported(f"Borders.{name}")

    @property
    def LineStyle(self) -> int:
        styles = {getattr(cell.border, side).style if getattr(cell.border, side) else None for cell, side in self._sides()}
        return xlNone if styles <= {None} else xlDouble if styles == {"double"} else xlContinuous


_ALIGN = {-4131: "left", -4108: "center", -4152: "right", 1: "general", -4130: "justify", -4117: "distributed", 7: "centerContinuous", 5: "fill", -4160: "top", -4107: "bottom"}


_LISTS = [[x.lower() for x in names if x] for names in (calendar.day_abbr, calendar.day_name, calendar.month_abbr, calendar.month_name)]          # the lists of AutoFill that every Excel has


def _month_step(days: list, kind: int) -> int:
    """How many months from one date to the next, when AutoFill goes on by months or years; 0 = it goes on by days"""
    if kind in (xlFillMonths, xlFillYears) and len(days) == 1:
        return 1 if kind == xlFillMonths else 12
    steps = {(b.year - a.year) * 12 + b.month - a.month for a, b in zip(days, days[1:])}
    return steps.pop() if len(steps) == 1 and len({d.day for d in days}) == 1 else 0


class Range:
    """A range of cells. areas is a list of (top, left, bottom, right)"""

    def __init__(self, sheet: Sheet, areas: list[tuple[int, int, int, int]], unit: str = "cell"):
        self.__dict__.update(sheet=sheet, areas=areas, unit=unit)

    def _as(self, unit: str) -> "Range":
        return Range(self.sheet, self.areas, unit)

    def __eq__(self, other) -> bool:
        return isinstance(other, Range) and self.sheet == other.sheet and self.areas == other.areas

    def __hash__(self) -> int:
        return hash((id(self.sheet.ws), tuple(self.areas)))

    r1 = property(lambda s: s.areas[0][0])
    c1 = property(lambda s: s.areas[0][1])
    r2 = property(lambda s: s.areas[0][2])
    c2 = property(lambda s: s.areas[0][3])
    _rows = property(lambda s: s.r2 - s.r1 + 1)
    _cols = property(lambda s: s.c2 - s.c1 + 1)
    Row = property(lambda s: s.r1)
    Column = property(lambda s: s.c1)
    Worksheet = property(lambda s: s.sheet)
    Parent = property(lambda s: s.sheet)

    def _at(self, r: int, c: int):
        return self.sheet._get(self.r1 + r - 1, self.c1 + c - 1)

    def _used_rows(self) -> int:
        return max(0, self.sheet._bounds()[2] - self.r1 + 1)

    def _used_cols(self) -> int:
        return max(0, self.sheet._bounds()[3] - self.c1 + 1)

    def _limited(self, area):
        """Of whole columns or rows only the part in use"""
        r1, c1, r2, c2 = area
        if r2 - r1 + 1 >= ROWS or c2 - c1 + 1 >= COLS:
            keys = self.sheet.ws._cells
            r2 = min(r2, max((r for r, _ in keys), default=1)) if r2 - r1 + 1 >= ROWS else r2
            c2 = min(c2, max((c for _, c in keys), default=1)) if c2 - c1 + 1 >= COLS else c2
        return r1, c1, r2, c2

    def _positions(self):
        for a in self.areas:
            r1, c1, r2, c2 = self._limited(a)
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    yield r, c

    def _whole(self):
        """Remembers the format of whole columns and rows. Cells that are filled later take it over"""
        ws, looks = self.sheet.ws, self.sheet._looks
        new = lambda: openpyxl.cell.cell.Cell(ws, 1, 1)         # noqa: E731
        for r1, c1, r2, c2 in self.areas:
            if r2 - r1 + 1 >= ROWS and c2 - c1 + 1 >= COLS:
                yield looks.setdefault("all", new())
                yield from (d for k, d in looks.items() if k != "all")
            elif r2 - r1 + 1 >= ROWS:
                for c in range(c1, c2 + 1):
                    if ("col", c) not in looks:
                        looks["col", c] = new()
                        old = looks.get("all") or ws.column_dimensions.get(get_column_letter(c))
                        if old is not None:
                            looks["col", c]._style = _copy.copy(old._style)
                    yield looks["col", c]
            elif c2 - c1 + 1 >= COLS and r2 - r1 < 1000:
                for r in range(r1, r2 + 1):
                    if ("row", r) not in looks:
                        looks["row", r] = new()
                    yield looks["row", r]

    def _paintable(self):
        yield from self._whole()
        for r, c in self._positions():
            cell = self.sheet._cell(r, c)
            if cell.__class__.__name__ != "MergedCell":
                yield cell

    def _values(self, depth: int = 0):
        for r1, c1, r2, c2 in self.areas:
            cells = self.sheet.ws._cells
            if (r2 - r1 + 1) * (c2 - c1 + 1) > 4 * len(cells) + 64:
                keys = sorted(k for k, x in cells.items() if x.value is not None and r1 <= k[0] <= r2 and c1 <= k[1] <= c2)
            else:
                keys = [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
            for r, c in keys:
                yield self.sheet._get(r, c, depth)

    def _first_value(self, depth: int = 0):
        return self.sheet._get(self.r1, self.c1, depth)

    # -- values ------------------------------------------------------------------------------------------------
    @property
    def Value(self):
        if self.r1 == self.r2 and self.c1 == self.c2:
            return self.sheet._get(self.r1, self.c1)
        if self._rows * self._cols > 3_000_000:
            raise VBAError(7)
        return Array_([(1, self._rows), (1, self._cols)], None, [self.sheet._get(r, c) for r in range(self.r1, self.r2 + 1) for c in range(self.c1, self.c2 + 1)])

    @Value.setter
    def Value(self, v) -> None:
        v = _v(v)
        if isinstance(v, str) and v.startswith("=") and self.Count > 1:          # in the cells below and to the right the addresses of a formula move
            self.Formula = v
            return
        for r1, c1, r2, c2 in self.areas:
            if not isinstance(v, Array_):
                if (r2 - r1 + 1) * (c2 - c1 + 1) > 3_000_000:
                    if v is not None and v != "":
                        raise NotSupported("putting a value into a whole column or row")
                    r1, c1, r2, c2 = self._limited((r1, c1, r2, c2))
                for r in range(r1, r2 + 1):
                    for c in range(c1, c2 + 1):
                        self.sheet._put(r, c, v)
                continue
            rows, cols, get = _grid(v)
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    i, j = r - r1 + 1, c - c1 + 1
                    i, j = 1 if rows == 1 else i, 1 if cols == 1 else j
                    self.sheet._put(r, c, get(i, j) if i <= rows and j <= cols else CellError("#N/A"))

    @property
    def Value2(self):
        v = self.Value
        if isinstance(v, Array_):
            return Array_(v.bounds, None, [serial(x) if _is_date(x) else x for x in v.items])
        return serial(v) if _is_date(v) else v

    @Value2.setter
    def Value2(self, v) -> None:
        self.Value = v

    @property
    def Formula(self):
        if self.r1 == self.r2 and self.c1 == self.c2:
            raw = self.sheet._raw(self.r1, self.c1)
            return raw if isinstance(raw, str) else text(self.Value2)
        return Array_([(1, self._rows), (1, self._cols)], None, [Range(self.sheet, [(r, c, r, c)]).Formula for r in range(self.r1, self.r2 + 1) for c in range(self.c1, self.c2 + 1)])

    @Formula.setter
    def Formula(self, v) -> None:
        v = _v(v)
        if not (isinstance(v, str) and v.startswith("=")):
            self.Value = v
            return
        for r, c in self._positions():
            self.sheet._put(r, c, _moved(v, r - self.r1, c - self.c1))

    FormulaLocal = Formula

    @property
    def FormulaR1C1(self):
        return _to_r1c1(self.Formula, self.r1, self.c1)

    @FormulaR1C1.setter
    def FormulaR1C1(self, v) -> None:
        v = _v(v)
        for r, c in self._positions():
            self.sheet._put(r, c, _from_r1c1(v, r, c) if isinstance(v, str) else v)

    FormulaR1C1Local = FormulaR1C1

    @property
    def Text(self) -> str:
        """The text as it is seen on the screen"""
        v, f = self.sheet._get(self.r1, self.c1), self.sheet._cell(self.r1, self.c1).number_format
        f = {_DAY: _region("short date"), _DAY_TIME: _region("short date") + " hh:mm"}.get(f, f)
        if v is None:
            return ""
        if isinstance(v, (str, bool)) or f == "General":
            return _formula_text(v)
        return _format_date(v if _is_date(v) else from_serial(number(v)), f.split(";")[0], True) if _date_like(f.split(";")[0]) else _format_number(float(number(v)), f)

    @property
    def HasFormula(self) -> bool:
        return all(isinstance(x := self.sheet._raw(r, c), str) and x.startswith("=") for r, c in self._positions())

    @property
    def Validation(self) -> Validation_:
        return Validation_(self)

    # -- places ----------------------------------------------------------------------------------------------
    @property
    def Count(self) -> int:
        if self.unit == "row":
            return sum(a[2] - a[0] + 1 for a in self.areas)
        if self.unit == "col":
            return sum(a[3] - a[1] + 1 for a in self.areas)
        n = sum((a[2] - a[0] + 1) * (a[3] - a[1] + 1) for a in self.areas)
        if n > 2147483647:
            raise VBAError(6)
        return n

    CountLarge = Count

    def __call__(self, r=None, c=None) -> "Range":
        """rng(2, 3), rng.Cells(2, 3), rng.Item(5)"""
        if r is None:
            return self
        r = _v(r)
        if isinstance(r, str):
            if c is None:
                return self.Range(r)
            raise VBAError(13)
        r = CLng(r)
        if self.unit == "row" and c is None:
            return Range(self.sheet, [(self.r1 + r - 1, self.c1, self.r1 + r - 1, self.c2)], "row")
        if self.unit == "col" and c is None:
            return Range(self.sheet, [(self.r1, self.c1 + r - 1, self.r2, self.c1 + r - 1)], "col")
        if c is None:
            r, c = (r - 1) // self._cols + 1, (r - 1) % self._cols + 1
        else:
            c = _v(c)
            c = column_index_from_string(c.upper()) if isinstance(c, str) else CLng(c)
        row, col = self.r1 + r - 1, self.c1 + c - 1
        if not (1 <= row <= ROWS and 1 <= col <= COLS):
            raise VBAError(1004)
        return Range(self.sheet, [(row, col, row, col)])

    Item = __call__

    def Cells(self, r=None, c=None) -> "Range":
        return self._as("cell")(r, c)

    def Rows(self, r=None) -> "Range":
        if isinstance(_v(r), str) and ":" in _v(r):
            a, b = (CLng(z) for z in _v(r).split(":"))
            return Range(self.sheet, [(self.r1 + min(a, b) - 1, self.c1, self.r1 + max(a, b) - 1, self.c2)], "row")
        return self._as("row") if r is None else Range(self.sheet, [(self.r1 + CLng(r) - 1, self.c1, self.r1 + CLng(r) - 1, self.c2)], "row")

    def Columns(self, c=None) -> "Range":
        if c is None:
            return self._as("col")
        c = _v(c)
        if isinstance(c, str) and ":" in c:
            a, b = (column_index_from_string(z.strip("$ ").upper()) for z in c.split(":"))
            return Range(self.sheet, [(self.r1, self.c1 + min(a, b) - 1, self.r2, self.c1 + max(a, b) - 1)], "col")
        n = column_index_from_string(c.upper()) if isinstance(c, str) else CLng(c)
        return Range(self.sheet, [(self.r1, self.c1 + n - 1, self.r2, self.c1 + n - 1)], "col")

    def Range(self, a, b=None) -> "Range":
        """An address inside the range (its top left cell is A1)"""
        if isinstance(a, Range):
            return self.sheet.Range(a, b)
        x = self.sheet.Range(a, b)
        return Range(self.sheet, [(p[0] + self.r1 - 1, p[1] + self.c1 - 1, p[2] + self.r1 - 1, p[3] + self.c1 - 1) for p in x.areas])

    def __iter__(self):
        for a in self.areas:
            r1, c1, r2, c2 = a
            if self.unit == "row":
                yield from (Range(self.sheet, [(r, c1, r, c2)], "row") for r in range(r1, r2 + 1))
            elif self.unit == "col":
                yield from (Range(self.sheet, [(r1, c, r2, c)], "col") for c in range(c1, c2 + 1))
            else:
                if (r2 - r1 + 1) * (c2 - c1 + 1) > 5_000_000:
                    raise NotSupported("going through a whole column or row cell by cell")
                yield from (Range(self.sheet, [(r, c, r, c)]) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1))

    @property
    def Areas(self) -> "_List":
        return _List([Range(self.sheet, [a]) for a in self.areas])

    def Offset(self, rows=0, cols=0) -> "Range":
        dr, dc = 0 if rows is Missing else CLng(rows), 0 if cols is Missing else CLng(cols)
        out = [(a + dr, b + dc, c + dr, d + dc) for a, b, c, d in self.areas]
        if any(a < 1 or b < 1 or c > ROWS or d > COLS for a, b, c, d in out):
            raise VBAError(1004)
        return Range(self.sheet, out, self.unit)

    def Resize(self, rows=Missing, cols=Missing) -> "Range":
        h, w = self._rows if rows is Missing else CLng(rows), self._cols if cols is Missing else CLng(cols)
        if h < 1 or w < 1:
            raise VBAError(1004)
        return Range(self.sheet, [(self.r1, self.c1, self.r1 + h - 1, self.c1 + w - 1)])

    def End(self, direction) -> "Range":
        """Ctrl + arrow key"""
        d = int(number(direction))
        dr, dc = {xlUp: (-1, 0), xlDown: (1, 0), xlToLeft: (0, -1), xlToRight: (0, 1)}[d]
        r, c = self.r1, self.c1
        line = sorted(k[0] if dr else k[1] for k, x in self.sheet.ws._cells.items() if x.value is not None and (k[1] == c if dr else k[0] == r))
        at, sign, last = (r, dr, ROWS) if dr else (c, dc, COLS)
        full = set(line)
        if at in full and at + sign in full:        # to the end of the block
            while at + sign in full:
                at += sign
        else:
            ahead = [x for x in line if (x - at) * sign > 0]
            at = (min(ahead) if sign > 0 else max(ahead)) if ahead else (last if sign > 0 else 1)
        return Range(self.sheet, [(at, c, at, c) if dr else (r, at, r, at)])

    @property
    def CurrentRegion(self) -> "Range":
        """The block that is surrounded by empty rows and columns"""
        full = {k for k, x in self.sheet.ws._cells.items() if x.value is not None}
        r1, c1, r2, c2 = self.r1, self.c1, self.r2, self.c2
        while True:
            near = [(r, c) for r, c in full if r1 - 1 <= r <= r2 + 1 and c1 - 1 <= c <= c2 + 1]
            new = (min([r1, *(r for r, _ in near)]), min([c1, *(c for _, c in near)]), max([r2, *(r for r, _ in near)]), max([c2, *(c for _, c in near)]))
            if new == (r1, c1, r2, c2):
                break
            r1, c1, r2, c2 = new
        while r1 < r2 and not any(r == r1 and c1 <= c <= c2 for r, c in full):
            r1 += 1
        while c1 < c2 and not any(c == c1 and r1 <= r <= r2 for r, c in full):
            c1 += 1
        return Range(self.sheet, [(r1, c1, r2, c2)])

    @property
    def EntireRow(self) -> "Range":
        return Range(self.sheet, [(a[0], 1, a[2], COLS) for a in self.areas], "row")

    @property
    def EntireColumn(self) -> "Range":
        return Range(self.sheet, [(1, a[1], ROWS, a[3]) for a in self.areas], "col")

    def Address(self, RowAbsolute=True, ColumnAbsolute=True, ReferenceStyle=1, External=False, *_a) -> str:
        ra, ca = truth(RowAbsolute) if RowAbsolute is not Missing else True, truth(ColumnAbsolute) if ColumnAbsolute is not Missing else True
        out = []
        for r1, c1, r2, c2 in self.areas:
            if c1 == 1 and c2 == COLS:
                out.append(f"{'$' * ra}{r1}:{'$' * ra}{r2}")
            elif r1 == 1 and r2 == ROWS:
                out.append(f"{'$' * ca}{get_column_letter(c1)}:{'$' * ca}{get_column_letter(c2)}")
            else:
                a, b = _join_ref(ca, c1, ra, r1), _join_ref(ca, c2, ra, r2)
                out.append(a if a == b else f"{a}:{b}")
        return ",".join(out)

    # -- selecting ----------------------------------------------------------------------------------------------
    def Select(self) -> None:
        if self.sheet.ws is not self.sheet.Parent.wb.active:
            raise VBAError(1004, "Select method of Range class failed")
        self.sheet.Parent._selection[id(self.sheet.ws)] = self

    Activate = Select

    # -- clearing and copying ---------------------------------------------------------------------------------------------
    def _wipe(self, value: bool, style: bool) -> None:
        cells = self.sheet.ws._cells
        for r1, c1, r2, c2 in self.areas:
            for r, c in [k for k in cells if r1 <= k[0] <= r2 and c1 <= k[1] <= c2]:
                cell = cells[r, c]
                if cell.__class__.__name__ == "MergedCell":
                    continue
                if value and cell.value is not None:
                    cell.value = None
                    self.sheet.Parent._touch(self.sheet, r, c)
                if style:
                    cell._style = _copy.copy(openpyxl.cell.cell.Cell(self.sheet.ws, 1, 1)._style)
        if style:
            self.sheet.Parent._paint(self)

    def ClearContents(self) -> None:
        self._wipe(True, False)

    def Clear(self) -> None:
        self.UnMerge()
        self._wipe(True, True)
        self.ClearComments()

    def ClearFormats(self) -> None:
        self.UnMerge()
        self._wipe(False, True)

    def ClearComments(self) -> None:
        for r1, c1, r2, c2 in self.areas:
            for (r, c), cell in self.sheet.ws._cells.items():
                if r1 <= r <= r2 and c1 <= c <= c2 and getattr(cell, "comment", None):
                    cell.comment = None

    def Copy(self, Destination=None) -> None:
        if Destination is None:
            app._clip = (self, False)
            return
        self._paste_to(Destination, -4104)

    def Cut(self, Destination=None) -> None:
        if Destination is None:
            app._clip = (self, True)
            return
        self._move_to(Destination)

    def _snapshot(self):
        ws, out = self.sheet.ws, {}
        r1, c1, r2, c2 = self._limited(self.areas[0])
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                x = ws._cells.get((r, c))
                out[r - r1, c - c1] = None if x is None or x.__class__.__name__ == "MergedCell" else (x.value, x.data_type, _copy.copy(x._style), r, c, self.sheet._get(r, c) if x.data_type == "f" else None, x.comment)
        return out, r2 - r1 + 1, c2 - c1 + 1

    def _paste_to(self, dest: "Range", what: int, skip_blanks: bool = False, transpose: bool = False) -> None:
        if len(self.areas) > 1:
            return self._paste_areas(dest, what)
        visible = None
        if self.sheet._filtered and any(self.r1 <= r <= self.r2 for r in self.sheet._filtered):      # while a filter is on, only the rows that can be seen are copied
            visible = [r for r in range(self.r1, self._limited(self.areas[0])[2] + 1) if r not in self.sheet._filtered]
        snap, h, w = self._snapshot()
        if visible is not None:
            snap = {(i, c): snap[r - self.r1, c] for i, r in enumerate(visible) for c in range(w)}
            h = len(visible)
        if transpose:
            snap, h, w = {(c, r): x for (r, c), x in snap.items()}, w, h
        r0, c0 = dest.r1, dest.c1
        th, tw = dest._rows, dest._cols
        whole = self._rows >= ROWS or self._cols >= COLS
        reps_r = th // h if not whole and th > h and th % h == 0 else 1
        reps_c = tw // w if not whole and tw > w and tw % w == 0 else 1
        for i in range(h * reps_r):
            for j in range(w * reps_c):
                x = snap.get((i % h, j % w))
                r, c = r0 + i, c0 + j
                if x is None or x[0] is None and skip_blanks:
                    if not skip_blanks:
                        self._paste_one(dest.sheet, r, c, (None, "n", _copy.copy(openpyxl.cell.cell.Cell(self.sheet.ws, 1, 1)._style), r, c, None, None), what)
                    continue
                self._paste_one(dest.sheet, r, c, x, what)
        if what in (xlPasteColumnWidths,) or what == xlPasteAll and self._rows >= ROWS:
            for j in range(w):
                a, b = get_column_letter(self.c1 + j), get_column_letter(c0 + j)
                if a in self.sheet.ws.column_dimensions:
                    dest.sheet.ws.column_dimensions[b].width = self.sheet.ws.column_dimensions[a].width
        if what in (xlPasteAll, xlPasteFormats):
            for m in list(self.sheet.ws.merged_cells.ranges):
                if self.r1 <= m.min_row and m.max_row <= self.r2 and self.c1 <= m.min_col and m.max_col <= self.c2 and visible is None and not transpose:
                    dest.sheet.ws.merge_cells(start_row=m.min_row - self.r1 + r0, end_row=m.max_row - self.r1 + r0, start_column=m.min_col - self.c1 + c0, end_column=m.max_col - self.c1 + c0)

    def _paste_areas(self, dest: "Range", what: int) -> None:
        rows = {(a[0], a[2]) for a in self.areas}
        if len(rows) == 1:
            c = dest.c1
            for a in sorted(self.areas, key=lambda a: a[1]):
                Range(self.sheet, [a])._paste_to(Range(dest.sheet, [(dest.r1, c, dest.r1, c)]), what)
                c += a[3] - a[1] + 1
        elif len({(a[1], a[3]) for a in self.areas}) == 1:
            r = dest.r1
            for a in self.areas:
                Range(self.sheet, [a])._paste_to(Range(dest.sheet, [(r, dest.c1, r, dest.c1)]), what)
                r += a[2] - a[0] + 1
        else:
            raise VBAError(1004)

    def _paste_one(self, sheet: Sheet, r: int, c: int, x, what: int) -> None:
        value, kind, style, sr, sc, result, comment = x
        cell = sheet._cell(r, c)
        if cell.__class__.__name__ == "MergedCell":
            return
        if what in (xlPasteAll, xlPasteFormats, xlPasteAllExceptBorders):
            border = cell.border
            cell._style = _copy.copy(style)
            if what == xlPasteAllExceptBorders:
                cell.border = _copy.copy(border)
            sheet.Parent._paint(Range(sheet, [(r, c, r, c)]))
        elif what == xlPasteValuesAndNumberFormats:
            cell.number_format = openpyxl.cell.cell.Cell(self.sheet.ws, 1, 1).number_format if value is None else self.sheet._cell(sr, sc).number_format
        if what in (xlPasteFormats, xlPasteColumnWidths):
            return
        if kind == "f":
            if what in (xlPasteValues, xlPasteValuesAndNumberFormats):
                value, kind = result, "s" if isinstance(result, str) else None
                if _is_date(value) and not is_date_format(cell.number_format):
                    value = serial(value)
                if isinstance(value, float) and value == int(value):
                    value = int(value)
            else:
                value = _moved(value, r - sr, c - sc)
        elif what in (xlPasteValues,) and isinstance(value, (_dt.datetime, _dt.date)) and not is_date_format(cell.number_format):
            value = serial(value)
            value = int(value) if value == int(value) else value
        sheet._set(cell, r, c, value, kind if kind in ("f", "e", "s") else None)
        if what == xlPasteAll and comment is not None:
            cell.comment = _Comment(comment.text, comment.author)

    def _move_to(self, dest: "Range") -> None:
        snap, h, w = self._snapshot()
        self._wipe(True, True)
        for (i, j), x in snap.items():
            if x is None:
                continue
            cell = dest.sheet._cell(dest.r1 + i, dest.c1 + j)
            cell._style = x[2]
            dest.sheet._set(cell, dest.r1 + i, dest.c1 + j, x[0], x[1] if x[1] in ("f", "e", "s") else None)

    def PasteSpecial(self, Paste=xlPasteAll, Operation=xlNone, SkipBlanks=False, Transpose=False) -> None:
        if app._clip is None:
            raise VBAError(1004, "PasteSpecial method of Range class failed")
        if Operation is not Missing and int(number(Operation)) != xlNone:
            self._paste_sum(app._clip[0], int(number(Operation)))
            return
        app._clip[0]._paste_to(self, xlPasteAll if Paste is Missing else int(number(Paste)), truth(SkipBlanks), truth(Transpose))

    def _paste_sum(self, src: "Range", how: int) -> None:
        """Paste Special with Add, Subtract, Multiply or Divide: often used to turn numbers stored as text into numbers"""
        rows, cols = (self._rows, self._cols) if src.Count == 1 else (src._rows, src._cols)
        if rows >= ROWS or cols >= COLS:
            raise NotSupported("PasteSpecial with an Operation on a whole column or row")
        for i in range(rows):
            for j in range(cols):
                a, b = self.sheet._get(self.r1 + i, self.c1 + j), src._at(1 if src.Count == 1 else i + 1, 1 if src.Count == 1 else j + 1)
                a, b = (_parse_number(x) if isinstance(x, str) else number(x) for x in (a, b))
                if a is None or b is None:          # a word stays as it is
                    continue
                self.sheet._put(self.r1 + i, self.c1 + j, CellError("#DIV/0!") if how == xlDivide and not b else {xlAdd: a + b, xlSubtract: a - b, xlMultiply: a * b, xlDivide: a / (b or 1)}[how])

    def Insert(self, Shift=Missing, CopyOrigin=Missing) -> None:
        clip = app._clip
        for r1, c1, r2, c2 in sorted(self.areas, reverse=True):
            rows = c2 - c1 + 1 >= COLS
            cols = r2 - r1 + 1 >= ROWS
            down = rows or not cols and (Shift is Missing and c2 - c1 >= r2 - r1 or Shift is not Missing and int(number(Shift)) == xlShiftDown)
            if clip is not None and (clip[0]._cols >= COLS or clip[0]._rows >= ROWS):
                n = clip[0]._rows if down else clip[0]._cols
                src, _h, _w = clip[0]._snapshot()
            else:
                n, src = (r2 - r1 + 1 if down else c2 - c1 + 1), None
            _shift(self.sheet, r1, c1, r2, c2, n if down else 0, 0 if down else n)
            if src is None:
                self._inherit(r1, c1, r2, c2, down)
            else:
                for (i, j), x in src.items():
                    if x is not None:
                        clip[0]._paste_one(self.sheet, (r1 + i) if down else i + 1, (j + 1) if down else c1 + j, x, xlPasteAll)
        app._clip = None

    def _inherit(self, r1, c1, r2, c2, down: bool) -> None:
        """New rows take over the format of the row above"""
        ws = self.sheet.ws
        if (r1 if down else c1) <= 1:
            return
        for (r, c), x in list(ws._cells.items()):
            if down and r == r1 - 1 and c1 <= c <= c2 and x.has_style and x.__class__.__name__ != "MergedCell":
                for i in range(r1, r2 + 1):
                    ws.cell(i, c)._style = _copy.copy(x._style)
            elif not down and c == c1 - 1 and r1 <= r <= r2 and x.has_style and x.__class__.__name__ != "MergedCell":
                for i in range(c1, c2 + 1):
                    ws.cell(r, i)._style = _copy.copy(x._style)

    def Delete(self, Shift=Missing) -> None:
        for r1, c1, r2, c2 in sorted(set(self.areas), reverse=True):
            rows, cols = c2 - c1 + 1 >= COLS, r2 - r1 + 1 >= ROWS
            up = rows or not cols and (Shift is Missing and c2 - c1 >= r2 - r1 or Shift is not Missing and int(number(Shift)) == xlShiftUp)
            _shift(self.sheet, r1, c1, r2, c2, -(r2 - r1 + 1) if up else 0, 0 if up else -(c2 - c1 + 1))

    # -- sort, filter, find --------------------------------------------------------------------------------------
    def Sort(self, Key1=Missing, Order1=1, Key2=Missing, Type=Missing, Order2=1, Key3=Missing, Order3=1, Header=2, OrderCustom=1, MatchCase=False, Orientation=1, SortMethod=1, DataOption1=0, DataOption2=0, DataOption3=0) -> None:
        if Orientation is not Missing and int(number(Orientation)) == 2:
            raise NotSupported("sorting from left to right")
        if OrderCustom is not Missing and int(number(OrderCustom)) > 1:
            raise NotSupported("sorting by a custom list")
        keys = [(k if isinstance(k, Range) else self.sheet.Range(k), 1 if o is Missing else int(number(o))) for k, o in ((Key1, Order1), (Key2, Order2), (Key3, Order3)) if k is not Missing and k is not Nothing]
        target = self.CurrentRegion if self.Count == 1 else self
        target._sort([(k.c1, o) for k, o in keys] or [(target.c1, 1)], 2 if Header is Missing else int(number(Header)), truth(MatchCase) if MatchCase is not Missing else False)

    def _sort(self, keys: list[tuple[int, int]], header: int, match_case: bool = False) -> None:
        r1, c1, r2, c2 = self._limited(self.areas[0])
        if header == xlGuess:
            first, second = [self.sheet._get(r1, c) for c in range(c1, c2 + 1)], [self.sheet._get(r1 + 1, c) for c in range(c1, c2 + 1)]
            header = xlYes if any(isinstance(a, str) and b is not None and not isinstance(b, str) for a, b in zip(first, second)) else xlNo
        if header == xlYes:
            r1 += 1
        ws, rows = self.sheet.ws, []
        for r in range(r1, r2 + 1):
            if r in self.sheet._filtered:
                raise NotSupported("sorting while a filter is on")
            cells = []
            for c in range(c1, c2 + 1):
                x = ws._cells.get((r, c))
                cells.append(None if x is None or x.__class__.__name__ == "MergedCell" else (x.value, x.data_type, _copy.copy(x._style), r, c))
            rows.append((r, [self.sheet._get(r, k) for k, _ in keys], cells))
        for i in reversed(range(len(keys))):       # the last key first; rows with equal values keep their order
            down = keys[i][1] == xlDescending

            def rank(row):
                v = row[1][i]
                if v is None:
                    return (9,)
                if isinstance(v, CellError):
                    return (3, 0)
                if isinstance(v, bool):
                    return (2, v)
                return (1, _sort_text(v), "") if isinstance(v, str) else (0, float(number(v)))
            full, blank = [x for x in rows if x[1][i] is not None], [x for x in rows if x[1][i] is None]
            rows = sorted(full, key=rank, reverse=down) if not down else _stable_desc(full, rank)
            rows += blank           # empty cells always come last
        writes, sheet_id = self.sheet.Parent.writes, id(ws)
        written = {k: w for k, w in writes.items() if k[0] == sheet_id}          # the line that wrote a value stays the same after sorting
        for i, (old, _k, cells) in enumerate(rows):
            r = r1 + i
            for j, x in enumerate(cells):
                c = c1 + j
                if r == old:
                    continue
                cell = self.sheet._cell(r, c)
                if x is None:
                    if cell.value is not None or cell.has_style:
                        cell._style = _copy.copy(openpyxl.cell.cell.Cell(ws, 1, 1)._style)
                        self.sheet._set(cell, r, c, None, None)
                    continue
                cell._style = x[2]
                value = _moved(x[0], r - old, 0) if x[1] == "f" else x[0]
                self.sheet._set(cell, r, c, value, x[1] if x[1] in ("f", "e", "s") else None)
                if (sheet_id, old, c) in written:
                    writes[sheet_id, r, c] = written[sheet_id, old, c]
        self.sheet.Parent._paint(self)

    def AutoFilter(self, Field=Missing, Criteria1=Missing, Operator=1, Criteria2=Missing, VisibleDropDown=True) -> None:
        s = self.sheet
        if Field is Missing:
            if s.AutoFilterMode:
                s._end_filter()
                return
        area = self.CurrentRegion if self.Count == 1 else self
        if s.ws.auto_filter.ref is None:
            r1, c1, r2, c2 = area._limited(area.areas[0])
            s.ws.auto_filter.ref = f"{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r2}"
            s.__dict__["AutoFilterMode"] = True
            s.__dict__["_criteria"] = {}
        if Field is Missing:
            return
        op = 1 if Operator is Missing else int(number(Operator))
        tests = s.__dict__.setdefault("_criteria", {})
        if Criteria1 is Missing:
            tests.pop(CLng(Field), None)
        elif op == xlFilterValues:
            wanted = {fold(x).lstrip("=") for x in _v(Criteria1)}
            tests[CLng(Field)] = lambda v, shown: _fold(shown) in wanted
        elif op in (xlAnd, xlOr):
            a = _filter_test(Criteria1)
            b = None if Criteria2 is Missing else _filter_test(Criteria2)
            tests[CLng(Field)] = (lambda v, shown, a=a, b=b: a(v, shown)) if b is None else (lambda v, shown, a=a, b=b: a(v, shown) and b(v, shown)) if op == xlAnd else (lambda v, shown, a=a, b=b: a(v, shown) or b(v, shown))
        else:
            raise NotSupported("special conditions of AutoFilter (colour, top 10 ...)")
        c1, r1, c2, r2 = range_boundaries(s.ws.auto_filter.ref)
        s._show_all()
        for r in range(r1 + 1, r2 + 1):
            if not all(t(s._get(r, c1 + f - 1), Range(s, [(r, c1 + f - 1, r, c1 + f - 1)]).Text) for f, t in tests.items()):
                s._filtered.add(r)
                s.ws.row_dimensions[r].hidden = True
        s.__dict__["FilterMode"] = bool(tests)

    def SpecialCells(self, Type, Value=23) -> "Range":
        t, s = int(number(Type)), self.sheet
        if t == xlCellTypeLastCell:
            u = s.UsedRange
            return Range(s, [(u.r2, u.c2, u.r2, u.c2)])
        if t == xlCellTypeVisible:
            out = []
            for a in self.areas:
                r1, c1, r2, c2 = self._limited(a)
                r = r1
                while r <= r2:
                    if s._row_hidden(r):
                        r += 1
                        continue
                    e = r
                    while e < r2 and not s._row_hidden(e + 1):
                        e += 1
                    out.append((r, a[1], e, a[3]))
                    r = e + 1
        else:
            u = s.UsedRange if self.Count == 1 else self
            box, limit = u.areas, s.UsedRange
            out = []
            for a in box:
                r1, c1, r2, c2 = max(a[0], limit.r1), max(a[1], limit.c1), min(a[2], limit.r2), min(a[3], limit.c2)
                for c in range(c1, c2 + 1):
                    for r in range(r1, r2 + 1):
                        raw = s._raw(r, c)
                        formula = isinstance(raw, str) and raw.startswith("=")
                        kinds = int(number(Value))
                        ok = raw is None if t == xlCellTypeBlanks else formula if t == xlCellTypeFormulas else raw is not None and not formula and (kinds & 2 if isinstance(raw, str) else kinds & 4 if isinstance(raw, bool) else kinds & 1)
                        if ok:
                            if out and out[-1][3] == c and out[-1][1] == c and out[-1][2] == r - 1:
                                out[-1] = (out[-1][0], c, r, c)
                            else:
                                out.append((r, c, r, c))
        if not out:
            raise VBAError(1004, "No cells were found.")
        return Range(s, out)

    def Find(self, What, After=Missing, LookIn=xlFormulas, LookAt=2, SearchOrder=1, SearchDirection=1, MatchCase=False, MatchByte=False, SearchFormat=False):
        what = What
        look_in = xlFormulas if LookIn is Missing else int(number(LookIn))
        whole = LookAt is not Missing and int(number(LookAt)) == xlWhole
        case = MatchCase is not Missing and truth(MatchCase)
        backwards = SearchDirection is not Missing and int(number(SearchDirection)) == xlPrevious
        s = text(what)
        pattern = re.compile("".join(".*" if x == "*" else "." if x == "?" else re.escape(x[-1]) for x in re.findall(r"~[*?~]|.", s if case else s.lower(), re.S)), re.S)
        r1, c1, r2, c2 = self._limited(self.areas[0])
        by_col = SearchOrder is not Missing and int(number(SearchOrder)) == xlByColumns
        cells = [(r, c) for c in range(c1, c2 + 1) for r in range(r1, r2 + 1)] if by_col else [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
        after = (After.r1, After.c1) if isinstance(After, Range) else (r1, c1)
        if after in cells:
            i = cells.index(after)
            cells = cells[i + 1:] + cells[:i + 1] if not backwards else cells[i:] + cells[:i]
        if backwards:
            cells.reverse()
        for r, c in cells:
            raw = self.sheet._raw(r, c)
            if raw is None:
                continue
            shown = Range(self.sheet, [(r, c, r, c)]).Text if look_in == xlValues else raw if isinstance(raw, str) else text(self.sheet._get(r, c))
            shown = shown if case else shown.lower()
            if (pattern.fullmatch(shown) if whole else pattern.search(shown)) is not None:
                app._find = (self, dict(What=what, LookIn=LookIn, LookAt=LookAt, SearchOrder=SearchOrder, SearchDirection=SearchDirection, MatchCase=MatchCase))
                return Range(self.sheet, [(r, c, r, c)])
        return Nothing

    def FindNext(self, After=Missing):
        if app._find is None:
            raise VBAError(1004)
        return app._find[0].Find(After=After, **app._find[1])

    def Replace(self, What, Replacement, LookAt=2, SearchOrder=1, MatchCase=False, MatchByte=False, *_a, **_k) -> bool:
        s, new, whole = text(What), text(Replacement), LookAt is not Missing and int(number(LookAt)) == xlWhole
        flags = re.S | (0 if MatchCase is not Missing and truth(MatchCase) else re.I)
        pattern = re.compile("".join(".*" if x == "*" else "." if x == "?" else re.escape(x[-1]) for x in re.findall(r"~[*?~]|.", s, re.S)), flags)
        for r, c in list(self._positions()):
            raw = self.sheet._raw(r, c)
            if raw is None:
                continue
            old = raw if isinstance(raw, str) else text(self.sheet._get(r, c))
            if whole:
                if pattern.fullmatch(old):
                    self.sheet._put(r, c, new)
            elif pattern.search(old) and s:
                self.sheet._put(r, c, pattern.sub(lambda _m: new, old))
        return True

    def RemoveDuplicates(self, Columns=Missing, Header=2) -> None:
        r1, c1, r2, c2 = self._limited(self.areas[0])
        if Header is not Missing and int(number(Header)) == xlYes:
            r1 += 1
        cols = list(range(c1, c2 + 1)) if Columns is Missing else [c1 + CLng(x) - 1 for x in (_v(Columns) if isinstance(_v(Columns), Array_) else [Columns])]
        seen, keep, ws = set(), [], self.sheet.ws
        for r in range(r1, r2 + 1):
            key = tuple(_fold_key(self.sheet._get(r, c)) for c in cols)
            if key in seen:
                continue
            seen.add(key)
            keep.append([(x.value, x.data_type, r) if (x := ws._cells.get((r, c))) is not None else (None, None, r) for c in range(c1, c2 + 1)])
        for i, r in enumerate(range(r1, r2 + 1)):
            for j, c in enumerate(range(c1, c2 + 1)):
                v, kind, old = keep[i][j] if i < len(keep) else (None, None, r)
                if old == r and i < len(keep):
                    continue
                self.sheet._set(self.sheet._cell(r, c), r, c, _moved(v, r - old, 0) if kind == "f" else v, kind if kind in ("f", "e", "s") else None)

    # -- looks -------------------------------------------------------------------------------------------------
    @property
    def Interior(self) -> Interior:
        return Interior(self)

    @property
    def Font(self) -> Font_:
        return Font_(self)

    def Borders(self, which=None) -> Borders:
        return Borders(self, None if which is None else int(number(which)))

    def BorderAround(self, LineStyle=1, Weight=2, ColorIndex=-4105, Color=Missing, *_a) -> None:
        for side in (xlEdgeLeft, xlEdgeTop, xlEdgeBottom, xlEdgeRight):
            b = Borders(self, side)
            b.LineStyle = 1 if LineStyle is Missing else LineStyle
            if Weight is not Missing:
                b.Weight = Weight
            if Color is not Missing:
                b.Color = Color

    @property
    def NumberFormat(self) -> str:
        f = self.sheet._cell(self.r1, self.c1).number_format
        return _BUILT_IN.get(f, f)

    @NumberFormat.setter
    def NumberFormat(self, v) -> None:
        f = text(v)
        f = "General" if f in ("G/標準", "General", "") else next((k for k, name in _BUILT_IN.items() if f.lower() == name), f)
        for cell in list(self._paintable()):
            old, kind = cell.value, cell.data_type
            cell.number_format = f
            if isinstance(old, (_dt.datetime, _dt.date, _dt.time, _dt.timedelta)) and not is_date_format(f):
                n = self.sheet._get(cell.row, cell.column)
                n = serial(n) if _is_date(n) else n
                cell.value = int(n) if n == int(n) else n
                cell.number_format = f
            elif is_date_format(f) and isinstance(old, (int, float)) and not isinstance(old, bool) and kind == "n":
                cell.value = from_serial(old) if old >= 1 else (_EPOCH + _dt.timedelta(seconds=round(old * 86400))).time() if 0 <= old < 1 else old
                cell.number_format = f
        self.sheet.Parent._cache.clear()
        self.sheet.Parent._paint(self)

    NumberFormatLocal = NumberFormat

    @property
    def Style(self) -> str:
        raise NotSupported("reading Range.Style")

    @Style.setter
    def Style(self, v) -> None:
        """The buttons for currency, comma and percent; only the number format of these styles matters"""
        money = '"' + _region("currency") + '"* '
        formats = {f"{name}{end}": f"_-{sign}#,##0{places}_-;\\-{sign}#,##0{places}_-;_-{sign}\"-\"{gap}_-;_-@_-" for name, sign in (("currency", money.replace('"', "")), ("comma", "* ")) for end, places, gap in (("", ".00", "??"), (" [0]", "", ""))} | {"percent": "0%"}
        f = formats.get(text(v).lower())
        if f is None or app.region != "en-GB" and text(v).lower() != "percent":
            raise NotSupported(f"the cell style {text(v)}")
        self.NumberFormat = f

    def _align(self, **change) -> None:
        for cell in self._paintable():
            a = cell.alignment
            old = {k: getattr(a, k) for k in ("horizontal", "vertical", "wrap_text", "shrink_to_fit", "indent", "text_rotation")}
            cell.alignment = Alignment(**(old | change))
        self.sheet.Parent._paint(self)

    def _alignment(self, name: str, table: dict | None = None, default=None):
        v = getattr(self.sheet._cell(self.r1, self.c1).alignment, name)
        return next((k for k, x in table.items() if x == v), default) if table else v

    HorizontalAlignment = property(lambda s: s._alignment("horizontal", _ALIGN, 1), lambda s, v: s._align(horizontal=_ALIGN.get(int(number(v)))))
    VerticalAlignment = property(lambda s: s._alignment("vertical", _ALIGN, -4107), lambda s, v: s._align(vertical=_ALIGN.get(int(number(v)))))
    WrapText = property(lambda s: bool(s._alignment("wrap_text")), lambda s, v: s._align(wrap_text=truth(v)))
    ShrinkToFit = property(lambda s: bool(s._alignment("shrink_to_fit")), lambda s, v: s._align(shrink_to_fit=truth(v)))
    IndentLevel = property(lambda s: int(s._alignment("indent") or 0), lambda s, v: s._align(indent=CLng(v)))
    Orientation = property(lambda s: int(s._alignment("text_rotation") or 0), lambda s, v: s._align(text_rotation=CLng(v) % 180 if CLng(v) > -91 else 0))
    AddIndent = property(lambda s: False, lambda s, v: None)
    ReadingOrder = property(lambda s: xlContext, lambda s, v: None)
    Locked = property(lambda s: bool(s.sheet.ws.cell(s.r1, s.c1).protection.locked), lambda s, v: s._lock(truth(v)))

    def _lock(self, v: bool) -> None:
        from openpyxl.styles import Protection
        for cell in self._paintable():
            cell.protection = Protection(locked=v)

    @property
    def ColumnWidth(self) -> float:
        d = self.sheet.ws.column_dimensions
        k = get_column_letter(self.c1)
        return float(d[k].width) if k in d and d[k].width else 8.38

    @ColumnWidth.setter
    def ColumnWidth(self, v) -> None:
        for a in self.areas:
            for c in range(a[1], min(a[3], a[1] + 500) + 1):
                self.sheet.ws.column_dimensions[get_column_letter(c)].width = float(number(v))

    @property
    def RowHeight(self) -> float:
        return float(self.sheet.ws.row_dimensions[self.r1].height or 18.75)

    @RowHeight.setter
    def RowHeight(self, v) -> None:
        for a in self.areas:
            for r in range(a[0], self._limited((a[0], a[1], a[2], a[1]))[2] + 1):
                self.sheet.ws.row_dimensions[r].height = float(number(v))

    Width = property(lambda s: s.ColumnWidth * 6 + 3.75)
    Height = property(lambda s: s.RowHeight * s._rows)

    @property
    def Hidden(self) -> bool:
        if self._cols >= COLS:
            return self.sheet._row_hidden(self.r1)
        return bool(self.sheet.ws.column_dimensions[get_column_letter(self.c1)].hidden)

    @Hidden.setter
    def Hidden(self, v) -> None:
        for r1, c1, r2, c2 in self.areas:
            if c2 - c1 + 1 >= COLS:
                for r in range(r1, min(r2, max(r1, self.sheet._bounds()[2] + 1)) + 1):
                    self.sheet.ws.row_dimensions[r].hidden = truth(v)
            elif r2 - r1 + 1 >= ROWS:
                for c in range(c1, min(c2, c1 + 500) + 1):
                    self.sheet.ws.column_dimensions[get_column_letter(c)].hidden = truth(v)
            else:
                raise VBAError(1004)

    def AutoFit(self) -> None:
        """Fits the width of a column to its texts (not exactly the width that Excel takes)"""
        if self.unit == "row":
            return
        for r1, c1, r2, c2 in self.areas:
            for c in range(c1, min(c2, max(c1, self.sheet._bounds()[3])) + 1):
                width = max((sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 1 for ch in Range(self.sheet, [(r, c, r, c)]).Text) for (r, k), x in list(self.sheet.ws._cells.items()) if k == c and r1 <= r <= r2 and x.value is not None and x.data_type != "f"), default=0)
                if width:
                    self.sheet.ws.column_dimensions[get_column_letter(c)].width = width + 1.5

    @property
    def MergeCells(self) -> bool:
        return any(m.min_row <= self.r1 <= m.max_row and m.min_col <= self.c1 <= m.max_col for m in self.sheet.ws.merged_cells.ranges)

    @MergeCells.setter
    def MergeCells(self, v) -> None:
        self.Merge() if truth(v) else self.UnMerge()

    @property
    def MergeArea(self) -> "Range":
        m = next((m for m in self.sheet.ws.merged_cells.ranges if m.min_row <= self.r1 <= m.max_row and m.min_col <= self.c1 <= m.max_col), None)
        return self if m is None else Range(self.sheet, [(m.min_row, m.min_col, m.max_row, m.max_col)])

    def Merge(self, Across=False) -> None:
        for r1, c1, r2, c2 in self.areas:
            parts = [(r, c1, r, c2) for r in range(r1, r2 + 1)] if truth(Across) else [(r1, c1, r2, c2)]
            for a, b, c, d in parts:
                Range(self.sheet, [(a, b, c, d)]).UnMerge()
                first = next(((r, k) for r in range(a, c + 1) for k in range(b, d + 1) if self.sheet._raw(r, k) is not None), None)
                if first is not None and first != (a, b):
                    x = self.sheet._cell(*first)
                    self.sheet._set(self.sheet._cell(a, b), a, b, x.value, x.data_type if x.data_type in ("f", "s") else None)
                if (a, b) != (c, d):
                    for r in range(a, c + 1):
                        for k in range(b, d + 1):
                            if (r, k) != (a, b) and self.sheet._raw(r, k) is not None:
                                self.sheet._set(self.sheet._cell(r, k), r, k, None, None)
                    self.sheet.ws.merge_cells(start_row=a, start_column=b, end_row=c, end_column=d)

    def UnMerge(self) -> None:
        for m in list(self.sheet.ws.merged_cells.ranges):
            if any(m.min_row <= a[2] and m.max_row >= a[0] and m.min_col <= a[3] and m.max_col >= a[1] for a in self.areas):
                self.sheet.ws.unmerge_cells(str(m))

    @property
    def Comment(self):
        c = self.sheet._cell(self.r1, self.c1).comment
        return Nothing if c is None else _CommentBox(self)

    def AddComment(self, Text="") -> "_CommentBox":
        cell = self.sheet._cell(self.r1, self.c1)
        if cell.comment is not None:
            raise VBAError(1004)
        cell.comment = _Comment(text(Text), "")
        return _CommentBox(self)

    def FillDown(self) -> None:
        if self._rows > 1:
            Range(self.sheet, [(self.r1, self.c1, self.r1, self.c2)])._paste_to(Range(self.sheet, [(self.r1 + 1, self.c1, self.r2, self.c2)]), xlPasteAll)

    def FillRight(self) -> None:
        if self._cols > 1:
            Range(self.sheet, [(self.r1, self.c1, self.r2, self.c1)])._paste_to(Range(self.sheet, [(self.r1, self.c1 + 1, self.r2, self.c2)]), xlPasteAll)

    def AutoFill(self, Destination, Type=0) -> None:
        """Dragging the handle at the bottom right: down, right, up or left"""
        d, kind = Destination, 0 if Type is Missing else int(number(Type))
        inside = d.r1 <= self.r1 and d.r2 >= self.r2 and d.c1 <= self.c1 and d.c2 >= self.c2
        down, up, right, left = d.r2 > self.r2, d.r1 < self.r1, d.c2 > self.c2, d.c1 < self.c1
        if not inside or down + up + right + left > 1:
            raise VBAError(1004, "AutoFill method of Range class failed")
        if not (down or up or right or left):
            return
        across = right or left
        n = self._cols if across else self._rows
        steps = range(n, (d.c2 - self.c1 if across else d.r2 - self.r1) + 1) if down or right else range(-1, (d.c1 - self.c1 if across else d.r1 - self.r1) - 1, -1)
        for k in range(self.r1, self.r2 + 1) if across else range(self.c1, self.c2 + 1):
            at = (lambda i, k=k: (k, self.c1 + i)) if across else (lambda i, k=k: (self.r1 + i, k))
            values = [self.sheet._get(*at(i)) for i in range(n)]
            for i in steps:
                self._fill_one(at(i % n), at(i), i, values, kind)

    def _fill_one(self, src_at, to, i: int, values: list, kind: int) -> None:
        n, sheet = len(values), self.sheet
        src, cell = sheet._cell(*src_at), sheet._cell(*to)
        if kind != xlFillValues:
            cell._style = _copy.copy(src._style)
        if kind == xlFillFormats:
            return
        v = sheet._raw(*src_at)
        if isinstance(v, str) and v.startswith("="):
            sheet._put(*to, _moved(v, to[0] - src_at[0], to[1] - src_at[1]))
        elif kind != xlFillCopy and all(_is_date(x) for x in values) and (step := _month_step(values, kind)):
            sheet._put(*to, _add_months(values[0], step * i))
        elif kind == xlFillWeekdays and n == 1 and _is_date(values[0]):
            day = values[0]
            for _ in range(abs(i)):
                day += _dt.timedelta(days=(1 if i > 0 else -1))
                while day.weekday() > 4:
                    day += _dt.timedelta(days=(1 if i > 0 else -1))
            sheet._put(*to, day)
        elif kind != xlFillCopy and n == 1 and isinstance(values[0], str) and (names := next((x for x in _LISTS if values[0].lower() in x), None)):
            word, one = names[(names.index(values[0].lower()) + i) % len(names)], values[0]
            sheet._put(*to, word.upper() if one.isupper() else word if one.islower() else word.capitalize())
        elif kind != xlFillCopy and all(_is_date(x) for x in values) and (n == 1 or len({serial(b) - serial(a) for a, b in zip(values, values[1:])}) == 1):
            sheet._put(*to, values[0] + (_dt.timedelta(days=1) if n == 1 else values[1] - values[0]) * i)
        elif kind != xlFillCopy and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in values) and (n > 1 or kind == xlFillSeries):
            if len({round(b - a, 9) for a, b in zip(values, values[1:])}) > 1:
                raise NotSupported("AutoFill of numbers with different steps")
            sheet._put(*to, values[0] + (values[1] - values[0] if n > 1 else 1) * i)
        elif kind != xlFillCopy and any(isinstance(x, str) and re.search(r"\d", x) for x in values):
            m = re.match(r"^(.*?)(\d+)(\D*)$", str(values[i % n]))
            if n > 1 or not m or int(m[2]) + i < 0:
                raise NotSupported("AutoFill of a series of texts with numbers in them")
            k = int(m[2]) + i
            if re.fullmatch(r"(?:q|qtr|quarter) ?", m[1], re.I) and not m[3] and 1 <= int(m[2]) <= 4:           # after Q4 comes Q1
                sheet._put(*to, f"{m[1]}{(k - 1) % 4 + 1}")
                return
            if m[3][:2].lower() in ("st", "nd", "rd", "th") and not m[3][2:3].isalpha():
                m = [m[0], m[1], m[2], ("th" if k % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(k % 10, "th")) + m[3][2:]]
            sheet._put(*to, f"{m[1]}{int(m[2]) + i:0{len(m[2]) if m[2][0] == '0' else 1}d}{m[3]}")
        else:
            sheet._set(cell, *to, v, src.data_type if src.data_type in ("s", "e") else None)

    def Calculate(self) -> None:
        self.sheet.Parent._cache.clear()

    def Justify(self) -> None:
        raise NotSupported("Range.Justify")

    def TextToColumns(self, Destination=Missing, DataType=xlDelimited, TextQualifier=xlDoubleQuote, ConsecutiveDelimiter=False, Tab=False, Semicolon=False, Comma=False, Space=False, Other=False, OtherChar="", FieldInfo=Missing, **_k) -> None:
        """Splits a column of texts. FieldInfo says how each part is read; xlDMYFormat turns British dates that are texts into dates"""
        if int(number(DataType)) != xlDelimited or self._cols != 1:
            raise NotSupported("Range.TextToColumns with a fixed width")
        marks = "".join(c for on, c in ((Tab, "\t"), (Semicolon, ";"), (Comma, ","), (Space, " "), (Other, text(OtherChar)[:1])) if truth(on))
        kinds, info = {}, None if FieldInfo is Missing else list(_v(FieldInfo))
        for x in [] if info is None else [info] if not isinstance(info[0], Array_) else [list(x) for x in info]:
            kinds[CLng(x[0])] = CLng(x[1])
        to = self if Destination is Missing else Destination
        r1, _c, r2, _d = self._limited(self.areas[0])
        for r in range(r1, r2 + 1):
            v = self.sheet._get(r, self.c1)
            if v is None:
                continue
            parts = [text(v)] if not isinstance(v, str) else re.findall(rf'"((?:[^"]|"")*)"(?:[{re.escape(marks)}]|$)|([^{re.escape(marks)}]*)(?:[{re.escape(marks)}]|$)', v)[:-1] if marks else [v]
            parts = [p if isinstance(p, str) else p[0].replace('""', '"') or p[1] for p in parts]
            if truth(ConsecutiveDelimiter):
                parts = [p for i, p in enumerate(parts) if p or i == 0]
            c = to.c1
            for i, p in enumerate(parts, 1):
                kind = kinds.get(i, 1)
                if kind == xlSkipColumn:
                    continue
                self._field(to.sheet, to.r1 + r - r1, c, v if len(parts) == 1 and not isinstance(v, str) else p, kind)
                c += 1

    @staticmethod
    def _field(sheet: "Sheet", r: int, c: int, p, kind: int) -> None:
        m = re.match(r"^\s*(\d{1,4})[/.\- ](\d{1,2})[/.\- ](\d{1,4})\s*$", p) if isinstance(p, str) else None
        if kind == xlTextFormat:
            sheet._cell(r, c).number_format = "@"
        elif m and kind in (xlMDYFormat, xlDMYFormat, xlYMDFormat):
            a, b, y = m.groups() if kind == xlDMYFormat else (m[2], m[1], m[3]) if kind == xlMDYFormat else (m[3], m[2], m[1])          # day, month, year
            a, b = (a, b) if int(b) <= 12 else (b, a)
            p = _dt.datetime(_century(y), int(b), int(a))
        elif m and int(m[1]) <= 12 and int(m[2]) <= 12 and m[1] != m[2]:
            raise NotSupported(f"Range.TextToColumns: is {p} day first or month first?")
        sheet._put(r, c, p)

    def AdvancedFilter(self, *_a, **_k) -> None:
        raise NotSupported("Range.AdvancedFilter")

    def Subtotal(self, *_a, **_k) -> None:
        raise NotSupported("Range.Subtotal")

    def PrintOut(self, *_a, **_k) -> None:
        raise External("printing")

    ExportAsFixedFormat = PrintOut

    @property
    def Name(self):
        raise NotSupported("Range.Name")

    @Name.setter
    def Name(self, v) -> None:
        self.sheet.Parent._define(text(v), self)

    _WRITABLE = {"Value", "Value2", "Formula", "FormulaLocal", "FormulaR1C1", "FormulaR1C1Local", "NumberFormat", "NumberFormatLocal", "HorizontalAlignment", "VerticalAlignment", "WrapText", "ShrinkToFit", "IndentLevel", "Orientation", "AddIndent", "ReadingOrder", "Locked", "ColumnWidth", "RowHeight", "Hidden", "MergeCells", "Name", "Style"}

    def __setattr__(self, name, value) -> None:
        if name not in self._WRITABLE:
            raise NotSupported(f"Range.{name}")
        object.__setattr__(self, name, value)


class _CommentBox:
    def __init__(self, cell: Range):
        self.__dict__["cell"] = cell

    def Text(self, Text=Missing, *_a) -> str:
        c = self.cell.sheet._cell(self.cell.r1, self.cell.c1)
        if Text is not Missing:
            c.comment = _Comment(text(Text), "")
        return c.comment.text

    def Delete(self) -> None:
        self.cell.sheet._cell(self.cell.r1, self.cell.c1).comment = None

    def __setattr__(self, _name, _value) -> None:
        pass


class _List:
    """A list that begins with 1"""

    def __init__(self, items: list):
        self.items = items

    @property
    def Count(self) -> int:
        return len(self.items)

    def __call__(self, i):
        return self.items[CLng(i) - 1]

    Item = __call__

    def __iter__(self):
        return iter(self.items)


class _SheetSort:
    """ws.Sort.SortFields.Add ... .Apply (the way of the macro recorder)"""

    def __init__(self, sheet: Sheet):
        self.__dict__.update(sheet=sheet, keys=[], area=None, header=2)

    @property
    def SortFields(self) -> "_SheetSort":
        return self

    def Clear(self) -> None:
        self.keys.clear()

    def Add(self, Key, SortOn=0, Order=1, CustomOrder=Missing, DataOption=0) -> None:
        if SortOn is not Missing and int(number(SortOn)) != 0:
            raise NotSupported("sorting by colour")
        if CustomOrder is not Missing and text(CustomOrder):
            raise NotSupported("sorting by a custom list")
        self.keys.append((Key.c1, 1 if Order is Missing else int(number(Order))))

    Add2 = Add

    def SetRange(self, area: Range) -> None:
        self.__dict__["area"] = area

    def __setattr__(self, name, value) -> None:
        if name == "Header":
            self.__dict__["header"] = int(number(value))
        elif name == "Orientation" and int(number(value)) == 2:
            raise NotSupported("sorting from left to right")

    def Apply(self) -> None:
        if self.area is None or not self.keys:
            raise VBAError(1004)
        self.area._sort(list(self.keys), self.header)


def _stable_desc(rows: list, rank) -> list:
    out: list = []
    for row in rows:                    # largest first; equal values keep their order
        i = len(out)
        while i > 0 and rank(out[i - 1]) < rank(row):
            i -= 1
        out.insert(i, row)
    return out


def _fold_key(v):
    return ("s", _fold(v)) if isinstance(v, str) else ("n", float(number(v))) if v is not None and not isinstance(v, bool) else ("x", v)


def _filter_test(c):
    c = _v(c)
    s = text(c)
    if s in ("=", ""):
        return lambda v, shown: v is None or shown == ""
    if s == "<>":
        return lambda v, shown: v is not None and shown != ""
    if not re.match(r"[<>=]", s):
        s = "=" + s
    if s[0] == "=" and s[1] != "=" and not re.search(r"[*?]", s):      # "=London" is compared with the text that can be seen
        want, by_value = _fold(s[1:]), _criteria(s, True)
        return lambda v, shown: _fold(shown) == want or by_value(v)
    test = _criteria(s, True)
    return lambda v, shown: test(v)


def _shift(sheet: Sheet, r1: int, c1: int, r2: int, c2: int, dr: int, dc: int) -> None:
    """Inserts or deletes rows or columns, and corrects the addresses in formulas"""
    ws, book = sheet.ws, sheet.Parent
    whole_rows, whole_cols = c2 - c1 + 1 >= COLS, r2 - r1 + 1 >= ROWS

    def new_place(r: int, c: int):
        if dr and c1 <= c <= c2 and r >= r1:
            return None if dr < 0 and r <= r2 else (r + dr, c)
        if dc and r1 <= r <= r2 and c >= c1:
            return None if dc < 0 and c <= c2 else (r, c + dc)
        return r, c
    merged = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]
    for m in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(m))
    moved, origin = {}, {}
    for (r, c), cell in list(ws._cells.items()):
        p = new_place(r, c)
        if p is not None and (id(ws), r, c) in book.writes:
            origin[p] = book.writes[id(ws), r, c]
        if p is None:
            book._touch(sheet, r, c)
            continue
        moved[p] = cell
        if p != (r, c):
            cell.row, cell.column = p
    lost = set(ws._cells) - set(moved)
    ws._cells.clear()
    ws._cells.update(moved)
    for p in [*moved, *lost]:
        book._touch(sheet, *p)
        if p in origin:
            book.writes[(id(ws), *p)] = origin[p]
    for a, b, c, d in merged:
        p, q = new_place(a, b), new_place(c, d)
        if p and q and p != q:
            ws.merge_cells(start_row=p[0], start_column=p[1], end_row=q[0], end_column=q[1])
    if whole_rows:
        dims = {r: ws.row_dimensions[r] for r in list(ws.row_dimensions)}
        old = {r: (d.height, d.hidden) for r, d in dims.items()}
        for r in dims:
            del ws.row_dimensions[r]
        for r, (h, hid) in old.items():
            p = new_place(r, 1)
            if p and (h or hid):
                ws.row_dimensions[p[0]].height, ws.row_dimensions[p[0]].hidden = h, hid
        sheet._filtered.difference_update(set(range(r1, r2 + 1)) if dr < 0 else set())
        kept = {new_place(r, 1)[0] for r in sheet._filtered if new_place(r, 1)}
        sheet._filtered.clear()
        sheet._filtered.update(kept)
    if whole_cols:
        old = {column_index_from_string(k): d.width for k, d in ws.column_dimensions.items() if d.width and d.customWidth}
        for k in list(ws.column_dimensions):
            del ws.column_dimensions[k]
        for c, w in old.items():
            p = new_place(1, c)
            if p:
                ws.column_dimensions[get_column_letter(p[1])].width = w

    def change(name: str, a, b):
        (ca, c, ra, r), end = a, b
        if end is None:
            p = new_place(r, c)
            return None if p is None else [(ca, p[1], ra, p[0])]
        cb, d, rb, e = end
        lo, hi = (r, c), (e, d)
        if dr and c1 <= c and d <= c2:
            if dr > 0:
                lo, hi = (r + dr if r >= r1 else r, c), (e + dr if e >= r1 else e, d)
            else:
                if r1 <= r and e <= r2:
                    return None
                lo = (r if r < r1 else r1 if r <= r2 else r + dr, c)
                hi = (e if e < r1 else r1 - 1 if e <= r2 else e + dr, d)
        elif dc and r1 <= r and e <= r2:
            if dc > 0:
                lo, hi = (r, c + dc if c >= c1 else c), (e, d + dc if d >= c1 else d)
            else:
                if c1 <= c and d <= c2:
                    return None
                lo = (r, c if c < c1 else c1 if c <= c2 else c + dc)
                hi = (e, d if d < c1 else c1 - 1 if d <= c2 else d + dc)
        return [(ca, lo[1], ra, lo[0]), (cb, hi[1], rb, hi[0])]
    for s in book.wb.worksheets:
        for cell in list(s._cells.values()):
            if cell.data_type == "f" and isinstance(cell.value, str):
                here = s is ws
                new = _map_formula(cell.value, lambda name, a, b, here=here: change(name, a, b) if name == ws.title or not name and here else [a, b] if b else [a])
                if new != cell.value:
                    cell._value = new
    if ws.auto_filter.ref and whole_rows and dr:
        x1, y1, x2, y2 = range_boundaries(ws.auto_filter.ref)
        ws.auto_filter.ref = f"{get_column_letter(x1)}{y1 if r1 > y1 else max(1, y1 + dr)}:{get_column_letter(x2)}{max(y1, y2 + (dr if r1 <= y2 else 0))}"


class Sheets:
    """Worksheets / Sheets"""

    def __init__(self, book: "Book"):
        self.book = book

    def __call__(self, key):
        key = _v(key)
        if isinstance(key, Array_):
            raise NotSupported("selecting several sheets at once")
        sheets = self.book.wb.worksheets
        if isinstance(key, str):
            ws = next((s for s in sheets if s.title.lower() == key.lower()), None)
        else:
            i = CLng(key)
            ws = sheets[i - 1] if 1 <= i <= len(sheets) else None
        if ws is None:
            raise VBAError(9)
        return self.book._sheet(ws)

    Item = __call__

    @property
    def Count(self) -> int:
        return len(self.book.wb.worksheets)

    def __iter__(self):
        return iter([self.book._sheet(s) for s in self.book.wb.worksheets])

    def Add(self, Before=Missing, After=Missing, Count=1, Type=Missing) -> Sheet:
        wb, new = self.book.wb, None
        for _ in range(1 if Count is Missing else CLng(Count)):
            n, names = len(wb.worksheets) + 1, {s.title.lower() for s in wb.worksheets}
            while f"sheet{n}" in names:
                n += 1
            active = self.book.wb.active
            new = wb.create_sheet(f"Sheet{n}")
            self.book._place(new, self.book._sheet(active) if Before is Missing and After is Missing else Before, After)
        wb.active = wb.worksheets.index(new)
        self.book._touch(self.book._sheet(new), 0, 0)
        return self.book._sheet(new)


class Book:
    """Workbook"""

    def __init__(self, wb, name: str = "Book1.xlsx", path: str = "", values=None):
        self.wb, self.Name, self.Path, self.values = wb, name, path, values
        self.FullName = f"{path}\\{name}" if path else name
        self._sheets: dict[int, Sheet] = {}
        self._cache: dict[int, dict] = {}
        self._selection: dict[int, Range] = {}
        self._changed, self.Saved = False, True
        self.writes: dict[tuple[str, int, int], tuple] = {}         # which line wrote which cell
        self.paints: dict[tuple[str, int, int], tuple] = {}

    def _sheet(self, ws) -> Sheet:
        if id(ws) not in self._sheets:
            self._sheets[id(ws)] = Sheet(self, ws)
        return self._sheets[id(ws)]

    def finish(self) -> None:
        """Before saving: the formats of whole columns are written into the columns. The CR of vbCrLf cannot be seen and would double the line breaks in Windows, so it is taken out"""
        for ws in self.wb.worksheets:
            for cell in ws._cells.values():
                if isinstance(cell.value, str) and "\r" in cell.value:
                    cell.value = cell.value.replace("\r", "")
        for s in self._sheets.values():
            for k, look in s._looks.items():
                if isinstance(k, tuple) and k[0] == "col" and s.ws in self.wb.worksheets:
                    d = s.ws.column_dimensions[get_column_letter(k[1])]
                    d._style = _copy.copy(look._style)

    def _touch(self, sheet: Sheet, r: int, c: int) -> None:
        self._cache.clear()
        self._changed = True
        if app.watch is not None:
            self.writes[id(sheet.ws), r, c] = app.watch()

    def _paint(self, area: Range) -> None:
        if app.watch is not None:
            where = app.watch()
            for r, c in area._positions():
                self.paints[id(area.sheet.ws), r, c] = where

    def _place(self, ws, before, after) -> None:
        sheets = self.wb._sheets
        sheets.remove(ws)
        if before is not Missing and before is not None:
            sheets.insert(sheets.index(before.ws), ws)
        elif after is not Missing:
            sheets.insert(sheets.index(after.ws) + 1, ws)
        else:
            sheets.append(ws)

    def _saved_value(self, sheet: Sheet, r: int, c: int):
        """The result of a formula as it was saved in the file"""
        if self.values is None or sheet.ws.title not in self.values.sheetnames:
            return None
        v = self.values[sheet.ws.title].cell(r, c).value
        return float(v) if isinstance(v, int) and not isinstance(v, bool) else v

    def _named(self, name: str, sheet: Sheet | None = None) -> Range:
        d = self.wb.defined_names.get(name) or next((v for k, v in self.wb.defined_names.items() if k.lower() == name.lower()), None)
        if d is None and sheet is not None:
            d = next((v for k, v in sheet.ws.defined_names.items() if k.lower() == name.lower()), None)
        if d is None or not re.search(r"![$A-Za-z0-9:,]+$", d.attr_text or ""):
            raise VBAError(1004)
        return self._sheet(self.wb.worksheets[0])._address(d.attr_text)

    def _define(self, name: str, area: Range) -> None:
        from openpyxl.workbook.defined_name import DefinedName
        self.wb.defined_names[name] = DefinedName(name, attr_text=f"'{area.sheet.Name}'!{area.Address()}")

    @property
    def Worksheets(self) -> Sheets:
        return Sheets(self)

    Sheets = Worksheets

    @property
    def ActiveSheet(self) -> Sheet:
        return self._sheet(self.wb.active)

    def Activate(self) -> None:
        app.book = self

    def Save(self) -> None:
        self.Saved = True           # the changed workbook is saved once, at the end
        app.log("save", self.Name)

    def SaveAs(self, *_a, **_k) -> None:
        raise External("saving under a name")

    SaveCopyAs = ExportAsFixedFormat = PrintOut = SendMail = SaveAs

    def Close(self, *_a, **_k) -> None:
        raise External("closing a workbook")

    def Protect(self, *_a, **_k) -> None:
        pass

    Unprotect = RefreshAll = Protect

    @property
    def Names(self) -> "_Names":
        return _Names(self)


class _Names:
    def __init__(self, book: Book):
        self.book = book

    def Add(self, Name, RefersTo=Missing, *_a, **_k) -> None:
        if isinstance(RefersTo, Range):
            self.book._define(text(Name), RefersTo)
        else:
            from openpyxl.workbook.defined_name import DefinedName
            self.book.wb.defined_names[text(Name)] = DefinedName(text(Name), attr_text=text(RefersTo).lstrip("="))


class _Window:
    def __setattr__(self, _name, _value) -> None:
        pass

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        if name in ("ScrollRow", "ScrollColumn", "SplitRow", "SplitColumn"):
            return 1
        raise NotSupported(f"ActiveWindow.{name}")

    def SmallScroll(self, *_a, **_k) -> None:
        pass

    LargeScroll = ScrollIntoView = SmallScroll


class Application:
    """Excel itself. Settings such as ScreenUpdating are accepted and nothing happens"""
    IGNORED = {"ScreenUpdating", "DisplayAlerts", "EnableEvents", "Calculation", "StatusBar", "Cursor", "Interactive", "AskToUpdateLinks", "DisplayStatusBar", "Visible", "WindowState", "MaxChange", "Iteration", "PrintCommunication", "EnableCancelKey", "Caption", "DisplayFormulaBar", "ReferenceStyle"}

    def __init__(self):
        self.__dict__.update(book=None, main=None, watch=None, messages=[], answers=[], events=[], clock=None, ask=None, _clip=None, _find=None, region="en-GB", settings={"Calculation": xlCalculationAutomatic, "ScreenUpdating": True, "DisplayAlerts": True, "EnableEvents": True, "StatusBar": False})

    def reset(self) -> None:
        region = self.region            # belongs to the program, not to one run
        self.__init__()
        self.__dict__["region"] = region

    def now(self) -> _dt.datetime:
        return self.clock or _dt.datetime.now().replace(microsecond=0)

    def today(self) -> _dt.datetime:
        n = self.now()
        return _dt.datetime(n.year, n.month, n.day)

    def log(self, kind: str, what) -> None:
        self.events.append((kind, what))

    def __setattr__(self, name, value) -> None:
        if name in self.IGNORED:
            self.settings[name] = _v(value)
        elif name == "CutCopyMode":
            self.__dict__["_clip"] = None
        elif name == "region" and value not in REGIONS:
            raise NotSupported(f"the regional settings {value}")
        elif name in self.__dict__:
            self.__dict__[name] = value
        else:
            raise NotSupported(f"Application.{name}")

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        if name in self.__dict__.get("settings", {}):
            return self.settings[name]
        if name.upper() in _TABLE:              # Application.VLookup does not stop on an error, it returns an error value
            return getattr(_Functions(False), name)
        raise NotSupported(f"Application.{name}")

    @property
    def WorksheetFunction(self) -> _Functions:
        return _Functions(True)

    @property
    def ActiveSheet(self) -> Sheet:
        return self.book.ActiveSheet

    @property
    def ActiveWorkbook(self) -> Book:
        return self.book

    ThisWorkbook = property(lambda s: s.main)
    ActiveWindow = property(lambda s: _Window())
    Version = property(lambda s: "16.0")
    PathSeparator = property(lambda s: "\\")
    UserName = property(lambda s: (_ for _ in ()).throw(NotSupported("Application.UserName (the result depends on who runs it)")))

    @property
    def Selection(self) -> Range:
        s = self.ActiveSheet
        return self.book._selection.get(id(s.ws)) or s.Range(s.ws.sheet_view.selection[0].sqref.split(" ")[0] if s.ws.sheet_view.selection and s.ws.sheet_view.selection[0].sqref else "A1")

    @property
    def ActiveCell(self) -> Range:
        x = self.Selection
        return Range(x.sheet, [(x.r1, x.c1, x.r1, x.c1)])

    def Range(self, a, b=None) -> Range:
        return self.ActiveSheet.Range(a, b)

    def Cells(self, r=None, c=None) -> Range:
        return self.ActiveSheet.Cells(r, c)

    def Rows(self, r=None) -> Range:
        return self.ActiveSheet.Rows(r)

    def Columns(self, c=None) -> Range:
        return self.ActiveSheet.Columns(c)

    @property
    def Worksheets(self) -> Sheets:
        return self.book.Worksheets

    Sheets = Worksheets

    def Union(self, *areas) -> Range:
        out = []
        for a in areas:
            if a is Missing:
                continue
            if not isinstance(a, Range):
                raise VBAError(5)
            out += [x for x in a.areas if x not in out]
        return Range(areas[0].sheet, out, areas[0].unit)

    def Intersect(self, *areas):
        first, *rest = [a for a in areas if a is not Missing]
        found = first.areas
        for b in rest:
            found = [(max(p[0], q[0]), max(p[1], q[1]), min(p[2], q[2]), min(p[3], q[3])) for p in found for q in b.areas]
            found = [x for x in found if x[0] <= x[2] and x[1] <= x[3]]
        return Range(first.sheet, found) if found else Nothing

    def code(self, name: str) -> Sheet:
        """Finds a sheet by its name in the code (Sheet1 ...)"""
        for ws in self.main.wb.worksheets:
            if (ws.sheet_properties.codeName or "").lower() == name.lower():
                return self.main._sheet(ws)
        m = re.fullmatch(r"Sheet(\d+)", name, re.I)
        if m and int(m[1]) <= len(self.main.wb.worksheets) and not any(w.sheet_properties.codeName for w in self.main.wb.worksheets):
            return self.main.Sheets(int(m[1]))
        raise NotSupported(f"a sheet with the code name {name} (it was not found)")

    def Evaluate(self, formula):
        s = text(formula)
        if re.fullmatch(r"[$A-Za-z0-9:,!']+", s) and re.search(r"\d", s):
            return self.ActiveSheet.Range(s)
        return _Formula(self.ActiveSheet, "=" + s.lstrip("="), 0).value()

    def Calculate(self) -> None:
        if self.book is not None:
            self.book._cache.clear()

    CalculateFull = Calculate

    def Wait(self, _until=None) -> bool:
        return True

    def Goto(self, Reference, Scroll=False) -> None:
        r = Reference if isinstance(Reference, Range) else self.ActiveSheet.Range(Reference)
        r.sheet.Activate()
        r.Select()

    def InputBox(self, Prompt, Title=Missing, Default="", *_a, Type=2, **_k):
        v = InputBox(Prompt, Title, Default)
        if v is False or v == "" and self.answers == []:
            return False
        return float(number(v)) if Type is not Missing and int(number(Type)) == 1 else v

    def Quit(self) -> None:
        raise External("quitting Excel")

    def Run(self, *_a) -> None:
        raise NotSupported("Application.Run")

    OnTime = SendKeys = GetOpenFilename = GetSaveAsFilename = FileDialog = lambda self, *_a, **_k: (_ for _ in ()).throw(External("a file dialog, a run at a set time, or pressed keys"))


app = Application()


def MsgBox(Prompt="", Buttons=0, Title=Missing, *_a) -> int:
    """Shows a message. In a test run the answer was given beforehand, otherwise the person is asked"""
    kind = 0 if Buttons is Missing else int(number(Buttons))
    message = text(Prompt)
    app.messages.append({"text": message, "buttons": kind & 7})
    if app.ask is not None:
        return app.ask("msgbox", message, kind)
    if kind & 7 and app.answers:
        a = app.answers.pop(0)
        return {"yes": 6, "no": 7, "ok": 1, "cancel": 2}.get(str(a).strip().lower(), 1)
    return {0: 1, 1: 1, 3: 6, 4: 6, 5: 4, 2: 5}.get(kind & 7, 1)


def InputBox(Prompt="", Title=Missing, Default="", *_a, **_k) -> str:
    message = text(Prompt)
    app.messages.append({"text": message, "buttons": "input"})
    if app.ask is not None:
        return app.ask("input", message, "" if Default is Missing else text(Default))
    if app.answers:
        return str(app.answers.pop(0))
    return "" if Default is Missing else text(Default)


def DoEvents() -> int:
    return 0


def Beep() -> None:
    return None


class _Debug:
    def Print(self, *parts) -> None:
        app.log("debug", " ".join(cat(p) for p in parts))

    def Assert(self, _c) -> None:
        return None


Debug = _Debug()


def not_converted(line: int, vba: str):
    """A line that could not be converted. The program stops here until somebody writes it by hand"""
    raise NotSupported(f"line {line} was not converted: {vba}")


def external(line: int, vba: str):
    """A line that touches something outside of the workbook, such as files or mail"""
    raise External(f"line {line} touches something outside of the workbook: {vba}")


# ================================================================ start
def open_book(path: str) -> Book:
    """Opens the workbook, with its formulas and with the results that were saved last"""
    from pathlib import Path
    wb = openpyxl.load_workbook(path)
    values = openpyxl.load_workbook(path, data_only=True)
    book = Book(wb, Path(path).name, str(Path(path).resolve().parent), values)
    app.book = app.main = book
    return book


def main(entry, argv: list[str] | None = None) -> None:
    """python converted_file.py input.xlsx output.xlsx"""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("Usage: python this_file.py input.xlsx output.xlsx")
        raise SystemExit(2)
    if args[0] == args[1]:
        print("Give the output another name, so that the original file stays as it is.")
        raise SystemExit(2)

    def ask(kind: str, message: str, extra):
        print(message)
        if kind == "input":
            return input(f"Your answer (Enter for \"{extra}\"): ") or extra
        if extra & 7 in (3, 4):
            return 6 if input("Yes = y, No = n: ").strip().lower() in ("y", "yes") else 7
        if extra & 7 == 1:
            return 1 if input("OK = y, Cancel = n: ").strip().lower() in ("y", "yes") else 2
        return 1
    app.reset()
    book = open_book(args[0])
    app.ask = ask
    try:
        entry()
    except StopMacro:
        pass
    except (VBAError, NotSupported) as exc:
        print(f"Stopped: {exc}\nNo output file was written.")
        raise SystemExit(1) from exc
    book.finish()
    book.wb.save(args[1])
    print(f"Saved: {args[1]}")
