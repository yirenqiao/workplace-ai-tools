"""The official assessment sheet of IPA (SCS-410 annex): reads the criteria out of it, and writes answers back into it.

The criteria are never typed into this program. They are read from the unchanged file of IPA, so the wording is theirs and a newer
version of the sheet can be read in the same way. Writing changes only the cells for the answers inside the file, with nothing
else touched: libraries that load and save a whole workbook would lose parts of the layout.
"""
from __future__ import annotations

import hashlib
import io
import re
import warnings
import zipfile
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from ai_core.errors import AIError
from ai_core.files import check_zip

SHEET = Path(__file__).resolve().parent / "official" / "SCS-410AP-self-assess-sheet-v1.0.1.xlsx"
SOURCE = {"title": "SCS-410 ★3・★4 自己評価等ガイド 別紙 アセスメントシート", "version": "v1.0.1", "day": "2026-12-01", "criteria_version": "Ver.1.1（2026年10月28日）", "publisher": "独立行政法人情報処理推進機構（IPA）",
          "page": "https://www.ipa.go.jp/security/scs/requirements-criteria.html", "checked": "2026-12-24"}
_MARKS = "①②③④⑤⑥⑦⑧⑨"
_NO = re.compile(r"^\d-\d-\d{1,2}-\d{1,2}$")
OK, NG, OUT = "適合", "不適合", "○"


def _text(value) -> str:
    value = getattr(value, "text", value)
    return "" if value is None else str(value).replace("\u3000\n", "\n").strip()


def parse(raw: bytes) -> dict:
    """{"checks": [one per 適合基準], "scope": [the questions about the scope], "sha"}"""
    import openpyxl
    try:
        check_zip(raw)
        with warnings.catch_warnings():         # the file has a footer that openpyxl does not know; it is not needed
            warnings.simplefilter("ignore", UserWarning)
            book = openpyxl.load_workbook(io.BytesIO(raw))
        three = next(s for s in book.worksheets if "★3用" in s.title)
        about = next(s for s in book.worksheets if "適用範囲" in s.title)
        rows = [[_text(c.value) for c in row] for row in three.iter_rows(max_row=400, max_col=18)]
        head = next(i for i, r in enumerate(rows) if "評価基準No." in r)
    except (StopIteration, KeyError, ValueError, OSError, zipfile.BadZipFile) as exc:
        raise AIError("sheet_unknown") from exc
    names = [re.sub(r"\s", "", n) for n in rows[head]]

    def column(word: str) -> int:
        return next(i for i, n in enumerate(names) if n.startswith(word))
    try:
        at = {k: column(w) for k, w in (("area_no", "大分類No."), ("area", "大分類"), ("group", "中分類"), ("req", "要求事項No."), ("req_name", "要求事項名"), ("req_text", "要求事項"), ("no", "評価基準No."), ("criterion", "評価基準"),
                                       ("out", "対象外"), ("why", "対象外とする理由"), ("met", "適合基準"), ("how", "自己評価方法"), ("result", "自己評価結果"), ("question", "質問事項"), ("answer", "回答欄"))}
    except StopIteration as exc:
        raise AIError("sheet_unknown") from exc
    at["area"], at["group"] = (next(i for i, n in enumerate(names) if n == w) for w in ("大分類", "中分類"))
    at["req_text"], at["criterion"] = (next(i for i, n in enumerate(names) if n == w) for w in ("要求事項", "評価基準"))
    at["out"] = next(i for i, n in enumerate(names) if n.startswith("対象外") and not n.startswith("対象外とする"))
    checks: list[dict] = []
    for i, r in enumerate(rows[head + 1:], head + 2):
        if not _NO.match(r[at["no"]]):
            continue
        mark = r[at["met"]][:1] if r[at["met"]][:1] in _MARKS else "①"
        key, last = r[at["no"]] + mark, checks[-1] if checks else None
        ask = {"row": i, "text": r[at["question"]]} if r[at["question"]] else None
        if last and last["key"] == key:                # one 適合基準 with two questions stands in two rows
            last["rows"].append(i)
            last["questions"] += [ask] if ask else []
            more = re.sub(rf"^[{_MARKS}]", "", r[at["how"]]).strip()
            last["how"] += "\n" + more if more and more not in last["how"] else ""
            continue
        checks.append({"key": key, "row": i, "rows": [i], "no": r[at["no"]], "area_no": r[at["area_no"]], "area": r[at["area"]], "req": r[at["req"]], "req_name": r[at["req_name"]], "req_text": r[at["req_text"]].strip(),
                       "criterion": re.sub(r"^・", "", r[at["criterion"]]), "met": re.sub(rf"^[{_MARKS}]", "", r[at["met"]]).strip(), "how": re.sub(rf"^[{_MARKS}]", "", r[at["how"]]).strip(), "questions": [ask] if ask else []})
    if not checks:
        raise AIError("sheet_unknown")
    letters = {k: _letter(v) for k, v in at.items()}
    fields = {re.sub(r"\s", "", str(row[14])): i for i, row in enumerate(rows[:head], 1) if len(row) > 14 and row[14]}
    scope = [{"row": row[0].row, "no": _text(row[0].value).rstrip("."), "text": _text(row[1].value), "help": _text(row[2].value)} for row in about.iter_rows(max_row=60, max_col=4) if re.match(r"^\d+(?:-\d+)?\.?$", _text(row[0].value))]
    return {"checks": checks, "scope": scope, "columns": letters, "fields": fields, "sheet": three.title, "scope_sheet": about.title, "sha": hashlib.sha256(raw).hexdigest()}


def _letter(index: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(index + 1)


@lru_cache(maxsize=1)
def bundled() -> dict:
    return parse(SHEET.read_bytes())


def difference(new: dict) -> dict:
    """What a newer sheet changes: {"added": [key], "removed": [key], "changed": [key]}"""
    old = {c["key"]: c for c in bundled()["checks"]}
    now = {c["key"]: c for c in new["checks"]}

    def same(a: dict, b: dict) -> bool:
        return all(re.sub(r"\s", "", a[k]) == re.sub(r"\s", "", b[k]) for k in ("criterion", "met", "how")) and [q["text"] for q in a["questions"]] == [q["text"] for q in b["questions"]]
    return {"added": [k for k in now if k not in old], "removed": [k for k in old if k not in now], "changed": [k for k in now if k in old and not same(old[k], now[k])]}


# ---------------------------------------------------------------- writing
def _sheet_paths(z: zipfile.ZipFile) -> dict[str, str]:
    book, rels = z.read("xl/workbook.xml").decode("utf-8"), z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    target = {}
    for tag in re.findall(r"<Relationship\b[^>]*>", rels):
        target[re.search(r'\bId="([^"]+)"', tag)[1]] = re.search(r'\bTarget="([^"]+)"', tag)[1]
    out = {}
    for tag in re.findall(r"<sheet\b[^>]*>", book):
        name = re.search(r'\bname="([^"]+)"', tag)[1].replace("&amp;", "&")
        path = target[re.search(r'\br:id="([^"]+)"', tag)[1]]
        out[name] = path.lstrip("/") if path.startswith("/") else "xl/" + path
    return out


def _put(xml: str, ref: str, value: str) -> str:
    """Sets one cell as text. Its style stays; a cell that is missing in the row is added in the right place."""
    value = "".join(ch for ch in value if ch in "\n\t" or ord(ch) >= 32)[:32000]
    letters, row = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
    body = f'<is><t xml:space="preserve">{escape(value)}</t></is>'
    m = re.search(rf'<c r="{ref}"([^>]*?)(/>|>.*?</c>)', xml, re.S)
    if m:
        style = re.search(r'\bs="\d+"', m[1])
        return xml[:m.start()] + f'<c r="{ref}"{" " + style[0] if style else ""} t="inlineStr">{body}</c>' + xml[m.end():]
    m = re.search(rf'<row r="{row}"[^>]*?(/>|>)', xml)
    if not m:
        raise AIError("sheet_unknown")
    if m[1] == "/>":
        return xml[:m.start()] + m[0][:-2] + f'><c r="{ref}" t="inlineStr">{body}</c></row>' + xml[m.end():]
    end = xml.index("</row>", m.end())
    order = lambda x: (len(x), x)  # noqa: E731
    at = next((m.end() + c.start() for c in re.finditer(r'<c r="([A-Z]+)\d+"', xml[m.end():end]) if order(c[1]) > order(letters)), end)
    return xml[:at] + f'<c r="{ref}" t="inlineStr">{body}</c>' + xml[at:]


def fill(raw: bytes, cells: dict[str, dict[str, str]]) -> bytes:
    """cells: {sheet title: {"P19": "適合"}} -> the same workbook with these cells filled in."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        paths = {path: cells[name] for name, path in _sheet_paths(z).items() if name in cells}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
            for item in z.infolist():
                data = z.read(item.filename)
                if item.filename in paths:
                    xml = data.decode("utf-8")
                    for ref, value in paths[item.filename].items():
                        xml = _put(xml, ref, value)
                    data = xml.encode("utf-8")
                new.writestr(item, data)
    return out.getvalue()
