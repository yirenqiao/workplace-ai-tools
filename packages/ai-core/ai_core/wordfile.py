"""Writes a Word file (.docx) without a library: headings, paragraphs and tables are all that the handover document needs.

The usual library brings lxml along, whose Windows build contains LGPL parts; the format itself is public (ECMA-376).
"""
from __future__ import annotations

import datetime as dt
import io
import zipfile
from xml.sax.saxutils import escape

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_TYPES = _HEAD + ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                  '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                  '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
_RELS = _HEAD + ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
_DOC_RELS = _HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
_INK = "1F2937"


def _clean(text: str) -> str:
    return "".join(c for c in str(text) if c in "\t\n" or ord(c) >= 32)


def _runs(text: str, bold: bool = False, size: float = 0) -> str:
    look = ("<w:b/>" if bold else "") + (f'<w:sz w:val="{int(size * 2)}"/>' if size else "")
    look = f"<w:rPr>{look}</w:rPr>" if look else ""
    return f"<w:r>{look}" + "<w:br/>".join(f'<w:t xml:space="preserve">{escape(x)}</w:t>' for x in _clean(text).split("\n")) + "</w:r>"


def _twips(cm: float) -> int:
    return round(cm * 567)


class Word:
    def __init__(self, face: str, title: str, author: str):
        self.face, self.title, self.author, self.body = face, title, author, []

    def paragraph(self, text: str = "", style: str = "") -> None:
        self.body.append(f'<w:p>{f"<w:pPr><w:pStyle w:val={chr(34)}{style}{chr(34)}/></w:pPr>" if style else ""}{_runs(text) if text else ""}</w:p>')

    def heading(self, text: str, level: int = 1) -> None:
        self.paragraph(text, "Title" if level == 0 else f"Heading{level}")

    def page_break(self) -> None:
        self.body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    def table(self, heads: list[str], rows: list[list[str]], widths: list[float]) -> None:
        """widths in cm. Without headings the first column is shown as one."""
        def cell(text: str, width: float, head: bool) -> str:
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="E8EDF4"/>' if head else ""
            return f'<w:tc><w:tcPr><w:tcW w:w="{_twips(width)}" w:type="dxa"/>{shade}</w:tcPr><w:p><w:pPr><w:pStyle w:val="Cell"/></w:pPr>{_runs(text, head)}</w:p></w:tc>'
        edge = "".join(f'<w:{k} w:val="single" w:sz="4" w:space="0" w:color="AAB4C2"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        out = [f'<w:tbl><w:tblPr><w:tblW w:w="{_twips(sum(widths))}" w:type="dxa"/><w:tblBorders>{edge}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>', *(f'<w:gridCol w:w="{_twips(w)}"/>' for w in widths), "</w:tblGrid>"]
        if heads:           # repeated on the next page
            out.append("<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>" + "".join(cell(h, w, True) for h, w in zip(heads, widths)) + "</w:tr>")
        out += ["<w:tr><w:trPr><w:cantSplit/></w:trPr>" + "".join(cell(v, w, not heads and i == 0) for i, (v, w) in enumerate(zip(r, widths))) + "</w:tr>" for r in rows]
        self.body.append("".join(out) + "</w:tbl><w:p/>")

    def _styles(self) -> str:
        fonts = f'<w:rFonts w:ascii="{self.face}" w:hAnsi="{self.face}" w:eastAsia="{self.face}" w:cs="{self.face}"/>'

        def style(name: str, shown: str, size: float, bold: bool, before: int, after: int, more: str = "", outline: int = -1) -> str:
            level = f'<w:outlineLvl w:val="{outline}"/>' if outline >= 0 else ""
            return (f'<w:style w:type="paragraph" w:styleId="{name}"><w:name w:val="{shown}"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr>{more}<w:spacing w:before="{before}" w:after="{after}"/>{level}</w:pPr>'
                    f'<w:rPr>{"<w:b/>" if bold else ""}<w:color w:val="{_INK}"/><w:sz w:val="{int(size * 2)}"/></w:rPr></w:style>')
        return (_HEAD + f'<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr>{fonts}<w:color w:val="{_INK}"/><w:sz w:val="21"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
                '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
                + style("Title", "Title", 20, True, 0, 160) + style("Heading1", "heading 1", 14, True, 320, 100, "<w:keepNext/>", 0) + style("Heading2", "heading 2", 11.5, True, 200, 80, "<w:keepNext/>", 1) + style("Cell", "Cell", 9.5, False, 40, 40) + "</w:styles>")

    def save(self) -> bytes:
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        core = (_HEAD + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                f'<dc:title>{escape(self.title)}</dc:title><dc:creator>{escape(self.author)}</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')
        page = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>'
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in (("[Content_Types].xml", _TYPES), ("_rels/.rels", _RELS), ("word/_rels/document.xml.rels", _DOC_RELS), ("word/styles.xml", self._styles()), ("docProps/core.xml", core),
                               ("word/document.xml", _HEAD + f"<w:document {_W}><w:body>{''.join(self.body)}{page}</w:body></w:document>")):
                z.writestr(name, text)
        return out.getvalue()
