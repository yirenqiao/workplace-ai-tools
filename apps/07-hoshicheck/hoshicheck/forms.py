"""A customer's questionnaire: finds the questions and the places for the answers, and writes the answers back into the same file.

Every customer has a layout of its own, so nothing is taken for granted: the columns are found by their headings and by what
stands below them, and a person can correct them. Writing changes only the cells of the answers inside the file. Libraries that
load and save a whole workbook or document would lose parts of the layout.
"""
from __future__ import annotations

import csv
import io
import re
import warnings
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, unescape

from ai_core.errors import AIError
from ai_core.files import check_zip, decode

from .reading import norm

SUFFIXES = (".xlsx", ".docx", ".csv")
MOST = 1500          # questions in one file


@dataclass
class Grid:
    """A sheet of a workbook, a table of a document or a CSV file."""
    name: str
    rows: list[list[str]]
    choices: dict[tuple[int, int], list[str]] = field(default_factory=dict)          # the drop-down list of a cell
    formulas: set[tuple[int, int]] = field(default_factory=set)
    spans: dict[tuple[int, int], int] = field(default_factory=dict)          # how many columns a cell covers

    def cell(self, r: int, c: int) -> str:
        return self.rows[r][c] if 0 <= r < len(self.rows) and 0 <= c < len(self.rows[r]) else ""


def letter(index: int) -> str:
    """0 -> A, 27 -> AB"""
    out, n = "", index + 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


# ---------------------------------------------------------------- reading
def _workbook(raw: bytes) -> list[Grid]:
    import openpyxl
    from openpyxl.utils import range_boundaries
    check_zip(raw)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        book = openpyxl.load_workbook(io.BytesIO(raw))
    out = []
    for s in book.worksheets:
        if s.sheet_state != "visible":
            continue
        g = Grid(s.title, [])
        for r, row in enumerate(s.iter_rows(min_row=1, max_row=min(s.max_row, 3000), min_col=1, max_col=min(s.max_column, 60))):
            g.rows.append(["" if c.value is None else str(getattr(c.value, "text", c.value)).strip() for c in row])
            g.formulas |= {(r, c) for c, x in enumerate(row) if x.data_type == "f"}
        for m in s.merged_cells.ranges:
            g.spans[m.min_row - 1, m.min_col - 1] = m.max_col - m.min_col + 1
        for d in s.data_validations.dataValidation:
            if d.type != "list" or not d.formula1:
                continue
            said = d.formula1.strip()
            if said.startswith('"'):
                values = [x.strip() for x in said.strip('"').split(",")]
            else:
                try:          # a range of cells, or the name of one
                    said = book.defined_names[said].attr_text if said in book.defined_names else said
                    sheet, ref = said.rsplit("!", 1) if "!" in said else (s.title, said)
                    a, b, c_, d_ = range_boundaries(ref.replace("$", ""))
                    values = [str(x) for row in book[sheet.strip("'")].iter_rows(min_col=a, min_row=b, max_col=c_, max_row=d_, values_only=True) for x in row if x is not None]
                except (KeyError, ValueError, TypeError):
                    continue
            for area in d.sqref.ranges:
                for r in range(area.min_row - 1, min(area.max_row, len(g.rows))):
                    for c in range(area.min_col - 1, area.max_col):
                        g.choices[r, c] = values[:40]
        out.append(g)
    return out


_TAG = re.compile(r"<(/?)w:(tbl|tr|tc|p)(?=[\s>/])[^>]*?(/?)>")


def _tables(xml: str) -> list[list[list[tuple[int, int, int]]]]:
    """[table][row][cell] = (begin, end, columns it covers), counted in the text of the document. Tables inside a cell belong to the cell."""
    out, open_, at = [], [], 0
    for m in _TAG.finditer(xml):
        closing, name, alone = m[1], m[2], m[3]
        if name == "p" or alone:
            continue
        if not closing:
            open_.append(name)
            depth = open_.count("tbl")
            if depth != 1:
                continue
            if name == "tbl":
                out.append([])
            elif name == "tr":
                out[-1].append([])
            else:
                at = m.end()
        else:
            if open_.count("tbl") == 1 and name == "tc":
                span = re.search(r'<w:gridSpan w:val="(\d+)"', xml[at:m.start()].split("<w:p", 1)[0])
                out[-1][-1].append((at, m.start(), int(span[1]) if span else 1))
            if open_ and open_[-1] == name:
                open_.pop()
    return out


def _text(xml: str) -> str:
    out = []
    for p in xml.split("</w:p>"):
        p = re.sub(r"<w:br(?=[\s/])[^>]*>", "<w:t>\n</w:t>", re.sub(r"<w:tab/>", "<w:t> </w:t>", p))
        out.append(unescape("".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", p)), {"&quot;": '"', "&apos;": "'"}).strip())
    return "\n".join(x for x in out if x)


def _document(raw: bytes) -> list[Grid]:
    check_zip(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    if "<!DOCTYPE" in xml[:2000]:
        raise AIError("doc_broken")
    out = []
    for i, table in enumerate(_tables(xml), 1):
        g = Grid(f"T{i}", [])
        for r, row in enumerate(table):
            line: list[str] = []
            for a, b, span in row:
                g.spans[r, len(line)] = span
                line += [_text(xml[a:b])] * span
            g.rows.append(line)
        out.append(g)
    return out


def _csv_fields(text: str) -> tuple[list[list[tuple[int, int, str]]], str]:
    """Every field with its place in the file, so that one can be replaced without touching another."""
    head = "\n".join(text.split("\n")[:20])
    sep = max(",;\t", key=lambda s: head.count(s))
    rows, row, at, i, n = [], [], 0, 0, len(text)
    while i <= n:
        if i < n and i == at and text[i] == '"':
            i += 1
            while i < n and not (text[i] == '"' and text[i + 1:i + 2] != '"'):
                i += 2 if text[i] == '"' else 1
            i += 1
            continue
        if i == n or text[i] == sep or text[i] in "\r\n":
            if i < n or row or i > at:
                said = text[at:i]
                row.append((at, i, said[1:-1].replace('""', '"') if said.startswith('"') and said.endswith('"') and len(said) > 1 else said))
            if i == n or text[i] != sep:
                if row:
                    rows.append(row)
                row = []
                i += text[i:i + 2] == "\r\n"
            at = i + 1
        i += 1
    return rows, sep


def grids(name: str, raw: bytes) -> list[Grid]:
    suffix = Path(name).suffix.lower()
    if suffix not in SUFFIXES:
        raise AIError("form_type", types=" ".join(SUFFIXES))
    try:
        if suffix == ".xlsx":
            return _workbook(raw)
        if suffix == ".docx":
            return _document(raw)
        return [Grid("", [[x.strip() for _, _, x in r] for r in _csv_fields(decode(raw))[0]])]
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged files fail in many ways
        raise AIError("doc_broken") from exc


# ---------------------------------------------------------------- which column is what
_ASKS = re.compile(r"^(?:(?:security |customer |our )?questions?\b|(?:statement|requirement|control|criterion|criteria|item|topic|query|description|check|subject)s?\b|what we (?:ask|want))", re.I)
_ANSWERS = re.compile(r"\b(?:answers?|responses?|reply|replies|supplier'?s? (?:input|statement)|yes ?/ ?no|y ?/ ?n|status|complian(?:ce|t)|self[- ]assessment|implemented|your (?:position|input)|to be (?:completed|filled))\b", re.I)
_COMMENTS = re.compile(r"\b(?:comments?|remarks?|proof|evidence|explanations?|details?|notes?|justification|description of|reference|documents?|supporting)\b", re.I)
_THEIRS = re.compile(r"\b(?:weight|scores?|points|internal|use only|reviewer|review(?:ed)? by|rating|criticality|tier|priority|risk|requested|required|guidance|help|hints?|examples?|office use|assessment (?!of the supplier)\w+)\b", re.I)
_QUESTION = re.compile(r"\?\s*$|^(?:do|does|did|is|are|was|were|has|have|had|can|could|will|would|how|what|which|who|whom|when|where|why|if|please|describe|provide|state|list|explain|give|name|confirm|specify|indicate|within|after|since|the (?:supplier|contractor|vendor|company|provider|organi[sz]ation|service provider)|all|each|every|there is|it is|at least)\b", re.I)
_FIELDS = re.compile(r"^(?:(?:your |full |contact )?(?:name|date|signature|signed|place|function|title|job title|position|role|stamp|e-?mail|phone|telephone|contact|completed by|completed on|approved by|date completed|version|reference)\b.{0,24}|(?:supplier|vendor|contractor|company)(?: name)?(?: no\.?| number)?|your name.{0,12})\s*:?$", re.I)


def _asks(text: str) -> bool:
    return bool(_QUESTION.search(text)) and len(text) >= 8 or len(text) >= 45


def layout(g: Grid) -> dict | None:
    """{"question", "answer", "comment", "first", "last"}: columns and rows counted from 0, comment -1 when there is none."""
    width = max((len(r) for r in g.rows), default=0)
    best = None
    for r, row in enumerate(g.rows[:60]):
        names = [norm(c).strip() for c in row]
        ask = [c for c, n in enumerate(names) if n and len(n) <= 80 and _ASKS.search(n)]
        if not ask:
            continue
        below = range(r + 1, len(g.rows))

        def free(c: int) -> bool:
            """Mostly empty next to the questions."""
            lines = [x for x in below if _asks(g.cell(x, q))]
            return bool(lines) and sum(not g.cell(x, c) or (x, c) in g.choices for x in lines) >= len(lines) * .5 and not sum((x, c) in g.formulas for x in lines) > len(lines) * .3
        q = max(ask, key=lambda c: sum(_asks(g.cell(x, c)) for x in below))
        asked = sum(_asks(g.cell(x, q)) for x in below)
        mine = [c for c, n in enumerate(names) if n and c != q and g.cell(r, c) != g.cell(r, q) and free(c)]
        answers = [c for c in mine if _ANSWERS.search(names[c]) and not _THEIRS.search(names[c])]
        comments = [c for c in mine if _COMMENTS.search(names[c]) and not _THEIRS.search(names[c])]
        listed = [c for c in mine if sum((x, c) in g.choices for x in below) >= max(1, asked * .4)]
        a = next((c for c in answers if c in listed), None)
        a = a if a is not None else listed[0] if listed else answers[0] if answers else comments[0] if comments else next((c for c in mine if c > q and not _THEIRS.search(names[c])), None)
        if a is None or not asked:
            continue
        c_ = next((c for c in comments if c != a), next((c for c in answers if c not in (a, *listed)), -1))
        score = (asked, a in answers or a in listed, -r)
        if best is None or score > best[0]:
            best = score, {"question": q, "answer": a, "comment": c_, "first": r + 1, "last": len(g.rows) - 1}
    if best:
        return best[1]
    # no headings: the column with the questions, and the first empty one to the right of it
    counts = [(sum(_asks(g.cell(r, c)) for r in range(len(g.rows))), -c) for c in range(width)]
    if not counts or max(counts)[0] < 2:
        return None
    q = -max(counts)[1]
    lines = [r for r in range(len(g.rows)) if _asks(g.cell(r, q))]
    a = next((c for c in range(q + 1, width + 1) if sum(not g.cell(r, c) for r in lines) >= len(lines) * .6 and not any((r, c) in g.formulas for r in lines)), None)
    return {"question": q, "answer": a, "comment": -1, "first": lines[0], "last": lines[-1]} if a is not None else None


def _fields(g: Grid) -> dict | None:
    """A small table of a document with a label on the left and an empty cell on the right."""
    rows = [r for r in range(len(g.rows)) if len(g.rows[r]) == 2 and g.cell(r, 0) and not g.cell(r, 1) and not _FIELDS.match(norm(g.cell(r, 0)))]
    return {"question": 0, "answer": 1, "comment": -1, "first": rows[0], "last": rows[-1]} if len(rows) >= 2 else None


def layouts(name: str, all_: list[Grid]) -> dict[str, dict]:
    """sheet or table -> its layout. Cover sheets and evaluations of the customer have none."""
    out = {g.name: found for g in all_ if (found := layout(g))}
    if name.lower().endswith(".docx"):
        out.update({g.name: found for g in all_ if g.name not in out and (found := _fields(g))})
    headed = [x for x in out if any(_ASKS.search(norm(c)) for g in all_ if g.name == x for c in g.rows[max(0, out[x]["first"] - 1)])]
    if headed and name.lower().endswith(".xlsx"):          # where there are sheets with headings, a list of labels on the cover is no list of questions
        out = {k: v for k, v in out.items() if k in headed}
    return {g.name: out[g.name] for g in all_ if g.name in out}


def place(name: str, sheet: str, r: int, c: int) -> str:
    return "" if c < 0 else f"{sheet}!{letter(c)}{r + 1}" if name.lower().endswith(".xlsx") else f"{sheet}R{r + 1}C{c + 1}"


def questions(name: str, all_: list[Grid], found: dict[str, dict]) -> list[dict]:
    """[{"at", "answer", "comment", "no", "section", "text", "choices"}] in the order of the file."""
    out = []
    for g in all_:
        if not (x := found.get(g.name)):
            continue
        q, a, c = x["question"], x["answer"], x.get("comment", -1)
        section, listed = "", any(k[1] == a for k in g.choices)
        for r in range(max(0, x["first"]), min(x["last"], len(g.rows) - 1) + 1):
            text = re.sub(r"[ \t]+", " ", g.cell(r, q)).strip()
            others = [v for i, v in enumerate(g.rows[r]) if v and i != q and v != g.cell(r, q)]
            wide = g.spans.get((r, q), 1) > max(1, a - q) or any(g.spans.get((r, i), 1) + i > a and i <= q for i in range(q + 1) if g.cell(r, i))
            if not text or wide:
                head = next((v for v in g.rows[r][:max(q, a)] if v), "")
                section = head[:120] if head and len(others) <= 1 else section
                continue
            if not others and not _asks(text) and not (r, a) in g.choices and (listed or len(text) < 45) and g.name[:1] != "T":          # a heading between the questions
                section = text[:120]
                continue
            if (r, a) in g.formulas or _FIELDS.match(norm(text)) and not _asks(text):
                continue
            left = [v for v in g.rows[r][:q] if v and v != text]
            no = next((v for v in left if len(v) < 14 and re.search(r"\d", v)), left[0] if len(left) == 1 else "")
            if names := [v for v in left if v != no and not re.search(r"\d", v)]:          # a column with the section, often only in the first of its lines
                section = names[0][:120]
            out.append({"at": place(name, g.name, r, q), "answer": place(name, g.name, r, a), "comment": place(name, g.name, r, c), "no": no[:20], "section": section, "text": text[:2000], "choices": g.choices.get((r, a), []), "filled": g.cell(r, a)[:200]})
    return out[:MOST]


def read(name: str, raw: bytes, own: dict[str, dict] | None = None) -> dict:
    """{"layout": {sheet: columns}, "items": [...], "sheets": [...]}. ``own``: the columns as a person has set them."""
    all_ = grids(name, raw)
    found = layouts(name, all_) if own is None else {g.name: own[g.name] for g in all_ if g.name in own}
    sheets = []
    for g in all_:
        width = max((len(r) for r in g.rows), default=0)
        top = found[g.name]["first"] - 1 if g.name in found else next((i for i, r in enumerate(g.rows) if sum(bool(c) for c in r) >= 2), 0)
        sheets.append({"name": g.name, "rows": len(g.rows), "columns": [{"index": c, "letter": letter(c), "head": g.cell(max(0, top), c)[:60]} for c in range(min(width + 1, 40))], "layout": found.get(g.name)})
    return {"layout": found, "items": questions(name, all_, found), "sheets": sheets}


# ---------------------------------------------------------------- writing
def _put(xml: str, ref: str, value: str) -> str:
    """Sets one cell of a sheet as text. Its style stays; a cell that is missing in the row is added in the right place."""
    letters, row = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
    body = f'<is><t xml:space="preserve">{escape(value)}</t></is>'
    m = re.search(rf'<c r="{ref}"([^>]*?)(/>|>.*?</c>)', xml, re.S)
    if m:
        style = re.search(r'\bs="\d+"', m[1])
        return xml[:m.start()] + f'<c r="{ref}"{" " + style[0] if style else ""} t="inlineStr">{body}</c>' + xml[m.end():]
    m = re.search(rf'<row r="{row}"[^>]*?(/>|>)', xml)
    if not m:
        raise AIError("form_write")
    if m[1] == "/>":
        return xml[:m.start()] + m[0][:-2] + f'><c r="{ref}" t="inlineStr">{body}</c></row>' + xml[m.end():]
    end = xml.index("</row>", m.end())
    order = lambda x: (len(x), x)  # noqa: E731
    at = next((m.end() + c.start() for c in re.finditer(r'<c r="([A-Z]+)\d+"', xml[m.end():end]) if order(c[1]) > order(letters)), end)
    return xml[:at] + f'<c r="{ref}" t="inlineStr">{body}</c>' + xml[at:]


def _sheet_paths(z: zipfile.ZipFile) -> dict[str, str]:
    book, rels = z.read("xl/workbook.xml").decode("utf-8"), z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    target = {re.search(r'\bId="([^"]+)"', tag)[1]: re.search(r'\bTarget="([^"]+)"', tag)[1] for tag in re.findall(r"<Relationship\b[^>]*>", rels)}
    out = {}
    for tag in re.findall(r"<sheet\b[^>]*>", book):
        path = target[re.search(r'\br:id="([^"]+)"', tag)[1]]
        out[unescape(re.search(r'\bname="([^"]+)"', tag)[1], {"&quot;": '"', "&apos;": "'"})] = path.lstrip("/") if path.startswith("/") else "xl/" + path
    return out


def _recount(book: str) -> str:
    """The customer's formulas (a score, a count) are worked out anew when the file is opened. The formulas themselves stay."""
    if m := re.search(r"<calcPr\b[^>]*?/?>", book):
        return book if "fullCalcOnLoad" in m[0] else book[:m.start()] + m[0].replace("<calcPr", '<calcPr fullCalcOnLoad="1"', 1) + book[m.end():]
    at = max(book.find(x) + len(x) for x in ("</sheets>", "</definedNames>", "</externalReferences>") if x in book)
    return book[:at] + '<calcPr fullCalcOnLoad="1"/>' + book[at:]


def _rezip(raw: bytes, new: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as to:
        for item in z.infolist():
            to.writestr(item, new.get(item.filename, z.read(item.filename)))
    return out.getvalue()


def write(name: str, raw: bytes, cells: dict[str, str]) -> bytes:
    """cells: {place: text} -> the same file with these cells filled in."""
    cells = {k: "".join(ch for ch in v if ch in "\n\t" or ord(ch) >= 32)[:32000] for k, v in cells.items() if k}
    suffix = Path(name).suffix.lower()
    if suffix == ".xlsx":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            paths, new, sums = _sheet_paths(z), {}, any(b"<f" in z.read(n) for n in z.namelist() if n.startswith("xl/worksheets/"))
            for place, text in cells.items():
                sheet, ref = place.rsplit("!", 1)
                path = paths[sheet]
                new[path] = _put(new.get(path) or z.read(path).decode("utf-8"), ref, text)
            if sums and new:
                new["xl/workbook.xml"] = _recount(z.read("xl/workbook.xml").decode("utf-8"))
        return _rezip(raw, {k: v.encode("utf-8") for k, v in new.items()})
    if suffix == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        spots = []
        for i, table in enumerate(_tables(xml), 1):
            for r, row in enumerate(table, 1):
                c = 1
                for a, b, span in row:
                    if (place := f"T{i}R{r}C{c}") in cells:
                        spots.append((a, b, cells[place]))
                    c += span
        for a, b, text in sorted(spots, reverse=True):
            xml = xml[:a] + _say(xml[a:b], text) + xml[b:]
        return _rezip(raw, {"word/document.xml": xml.encode("utf-8")})
    bom, text = raw[:3] if raw[:3] == b"\xef\xbb\xbf" else b"", decode(raw)
    rows, sep = _csv_fields(text)
    spots = []
    for place, value in cells.items():
        r, c = (int(x) - 1 for x in re.fullmatch(r"R(\d+)C(\d+)", place).groups())
        value = "'" + value if re.match(r"[=+@\t]|-(?!\s|\d)", value) else value          # a spreadsheet would take it for a formula
        quoted = io.StringIO()
        csv.writer(quoted, delimiter=sep, lineterminator="").writerow([value])
        if c < len(rows[r]):
            spots.append((rows[r][c][0], rows[r][c][1], quoted.getvalue()))
        else:          # the line is shorter than its heading
            spots.append((rows[r][-1][1], rows[r][-1][1], sep * (c - len(rows[r]) + 1) + quoted.getvalue()))
    for a, b, value in sorted(spots, reverse=True):
        text = text[:a] + value + text[b:]
    try:
        return bom + text.encode("utf-8" if bom or _is_utf8(raw) else "cp1252")
    except UnicodeEncodeError:
        return b"\xef\xbb\xbf" + text.encode("utf-8")


def _is_utf8(raw: bytes) -> bool:
    try:
        raw.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _say(cell: str, text: str) -> str:
    """The text goes into the first paragraph of the cell, in the look that the paragraph has. What stood in the cell is replaced."""
    runs = "<w:br/>".join(f'<w:t xml:space="preserve">{escape(x)}</w:t>' for x in text.split("\n"))
    m = re.search(r"<w:p(?=[\s>/])[^>]*?(/>|>)", cell)
    if not m:
        return cell + f"<w:p><w:r>{runs}</w:r></w:p>"
    if m[1] == "/>":
        return cell[:m.start()] + m[0][:-2] + f"><w:r>{runs}</w:r></w:p>" + cell[m.end():]
    end = cell.index("</w:p>", m.end())
    inside = cell[m.end():end]
    about = re.match(r"\s*<w:pPr>.*?</w:pPr>|\s*<w:pPr/>", inside, re.S)
    about = about[0] if about else ""
    look = re.search(r"<w:rPr>.*?</w:rPr>", inside[len(about):], re.S) or re.search(r"<w:rPr>.*?</w:rPr>", about, re.S)
    return cell[:m.end()] + about + f"<w:r>{look[0] if look else ''}{runs}</w:r>" + cell[end:]
