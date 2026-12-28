"""Reads Word, Excel, PDF, CSV and text files into plain text with Markdown headings and tables."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .errors import AIError

MAX_BYTES = 30 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
SUFFIXES = (".md", ".txt", ".csv", ".pdf", ".docx", ".xlsx")


_WESTERN = re.compile(r"[\x00-\x7f£€°²½¼·•©®–—‘’“”…À-ÖØ-öø-ÿ]*")


def decode(raw: bytes) -> str:
    """UTF-8, or what Excel and the Windows editor write on a Japanese PC (cp932) and on a British or American one (cp1252). A £ of cp1252 is also
    a sign of cp932, so a text without two Japanese letters side by side counts as Western when all its signs are usual ones there."""
    for enc in ("utf-8-sig", "cp932", "cp1252"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc != "cp932" or re.search(r"[\u3041-\u30ff\u3400-\u9fff\uff66-\uff9f]{2}", text) or not _WESTERN.fullmatch(raw.decode("cp1252", "replace")):
            return text
    raise AIError("doc_encoding")


def _table(rows: list[list[str]]) -> str:
    rows = [[c.replace("|", "／").replace("\n", " ").strip() for c in r] for r in rows if any(c.strip() for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    return "\n".join(["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
                     + ["| " + " | ".join(r) + " |" for r in rows[1:]])


def check_zip(raw: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise AIError("doc_too_big", mb=MAX_UNPACKED // 1024 ** 2)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_KANJI = "〇一二三四五六七八九"


def _kanji(n: int) -> str:
    """12 -> 十二"""
    if n >= 100:
        return str(n)
    tens, ones = divmod(n, 10)
    return ("" if tens == 0 else "十" if tens == 1 else _KANJI[tens] + "十") + (_KANJI[ones] if ones or n == 0 else "")


_WIDE = str.maketrans("0123456789", "０１２３４５６７８９")


def _letters(n: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa, as Word counts"""
    return chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1)


def _roman(n: int) -> str:
    out = ""
    for value, sign in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out, n = out + sign * (n // value), n % value
    return out


class _Numbers:
    """「第3条」 is often not in the text of a Word file: Word counts it when it shows the page. This counts the same way."""

    def __init__(self, numbering: ElementTree.Element | None, styles: ElementTree.Element | None):
        self.levels: dict[str, dict[int, dict]] = {}
        self.styles: dict[str, tuple[str, int]] = {}
        self.counts: dict[str, list[int]] = {}
        kinds: dict[str, dict[int, dict]] = {}
        for node in numbering.iter(f"{_W}abstractNum") if numbering is not None else []:
            kinds[node.get(f"{_W}abstractNumId")] = {int(lv.get(f"{_W}ilvl")): {k: self._value(lv, k) for k in ("start", "numFmt", "lvlText", "suff")} for lv in node.iter(f"{_W}lvl")}
        for node in numbering.iter(f"{_W}num") if numbering is not None else []:
            self.levels[node.get(f"{_W}numId")] = kinds.get(self._value(node, "abstractNumId"), {})
        for node in styles.iter(f"{_W}style") if styles is not None else []:
            found = self._of(node.find(f"{_W}pPr"))
            if found:
                self.styles[node.get(f"{_W}styleId")] = found

    @staticmethod
    def _value(node, name: str) -> str:
        child = node.find(f"{_W}{name}")
        return (child.get(f"{_W}val") or "") if child is not None else ""

    def _of(self, properties) -> tuple[str, int] | None:
        node = properties.find(f"{_W}numPr") if properties is not None else None
        if node is None:
            return None
        return self._value(node, "numId"), int(self._value(node, "ilvl") or 0)

    def text(self, paragraph, style: str) -> str:
        """The number that Word would show in front of this paragraph."""
        num, level = self._of(paragraph.find(f"{_W}pPr")) or self.styles.get(style) or ("0", 0)
        levels = self.levels.get(num)
        if num == "0" or not levels or level not in levels:
            return ""
        counts = self.counts.setdefault(num, [])
        while len(counts) <= level:
            counts.append(int(levels.get(len(counts), {}).get("start") or 1) - 1)
        counts[level] += 1
        del counts[level + 1:]

        def shown(m: re.Match) -> str:
            i = int(m.group(1)) - 1
            n, form = counts[i] if i < len(counts) else 1, levels.get(i, {}).get("numFmt")
            return _kanji(n) if form in ("japaneseCounting", "ideographDigital", "chineseCounting", "japaneseDigitalTenThousand") else \
                "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"[n - 1] if form == "decimalEnclosedCircle" and n <= 20 else \
                "アイウエオカキクケコサシスセソタチツテト"[n - 1] if form in ("aiueo", "aiueoFullWidth") and n <= 20 else \
                str(n).translate(_WIDE) if form == "decimalFullWidth" else \
                _letters(n).upper() if form == "upperLetter" else _letters(n) if form == "lowerLetter" else \
                _roman(n).upper() if form == "upperRoman" else _roman(n) if form == "lowerRoman" else str(n)
        if levels[level]["numFmt"] in ("bullet", "none"):
            return ""
        return re.sub(r"%(\d)", shown, levels[level]["lvlText"]) + ("" if levels[level]["suff"] == "nothing" else " ")


def _docx(raw: bytes) -> str:
    check_zip(raw)
    w = _W
    parts: dict[str, ElementTree.Element | None] = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name in ("document", "numbering", "styles"):
            data = z.read(f"word/{name}.xml") if name == "document" or f"word/{name}.xml" in z.namelist() else None
            if data and b"<!DOCTYPE" in data[:2000]:
                raise AIError("doc_broken")
            parts[name] = ElementTree.fromstring(data) if data else None
    numbers = _Numbers(parts["numbering"], parts["styles"])
    body = parts["document"].find(f"{w}body")
    out: list[str] = []
    for node in body if body is not None else []:
        if node.tag == f"{w}p":
            text = "".join(t.text or "" for t in node.iter(f"{w}t"))
            style = node.find(f"{w}pPr/{w}pStyle")
            name = (style.get(f"{w}val") or "") if style is not None else ""
            level = re.fullmatch(r"(?:Heading|見出し)?\s?([1-3])", name)
            number = numbers.text(node, name) if text.strip() else ""
            text = number + text.strip() if number else text
            out.append(("#" * int(level.group(1)) + " " if level and text else "") + text)
        elif node.tag == f"{w}tbl":
            rows = [["".join(t.text or "" for t in cell.iter(f"{w}t")) for cell in row.iter(f"{w}tc")]
                    for row in node.iter(f"{w}tr")]
            out += ["", _table(rows), ""]
    return "\n".join(out)


def _xlsx(raw: bytes) -> str:
    import openpyxl
    check_zip(raw)
    book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out = []
    for sheet in book.worksheets:
        rows = [["" if c is None else str(c) for c in row] for row in sheet.iter_rows(values_only=True, max_row=5000)]
        table = _table(rows)
        if table:
            out += [f"## {sheet.title}", table, ""]
    return "\n".join(out)


def _pdf(raw: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise AIError("doc_encrypted")
    return "\n\n".join(f"## p.{i}\n{page.extract_text() or ''}" for i, page in enumerate(reader.pages, 1))


def read_file(name: str, raw: bytes) -> str:
    suffix = Path(name).suffix.lower()
    if suffix not in SUFFIXES:
        raise AIError("doc_type", types=" ".join(SUFFIXES))
    if len(raw) > MAX_BYTES:
        raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
    try:
        if suffix == ".pdf":
            text = _pdf(raw)
        elif suffix == ".docx":
            text = _docx(raw)
        elif suffix == ".xlsx":
            text = _xlsx(raw)
        elif suffix == ".csv":
            text = _table(list(csv.reader(io.StringIO(decode(raw)))))
        else:
            text = decode(raw)
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged files fail in many ways
        raise AIError("doc_broken") from exc
    text = text.replace("\r\n", "\n").replace("\x00", "").strip()
    if len(re.sub(r"#+ p\.\d+|\s", "", text)) < 5:
        raise AIError("doc_empty")
    return text
