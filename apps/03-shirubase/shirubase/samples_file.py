"""A Word file to practise with: a regulation as companies really write them. The clause numbers are not in the text,
Word counts them, and the head stands in a table."""
from __future__ import annotations

import io
import zipfile
from datetime import date

from ai_core.periods import fiscal_year

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_CLAUSES = [("目的", ["この規程は、会社が社員に貸し出す駐車場の使い方を定める。"]), ("利用できる者", ["駐車場を利用できるのは、公共交通機関での通勤が片道90分以上かかる社員とする。", "工事部の社員は、前項にかかわらず利用できる。"]),
            ("申請", ["利用する社員は、利用を始める月の前月20日までに、総務部へ申請する。"]), ("利用料", ["利用料は、1か月3,000円とし、給与から差し引く。"]),
            ("社用車の駐車", ["社用車は、決められた場所に止める。社用車の予約は、社用車利用規程第3条による。"]), ("事故", ["駐車場の中で起きた盗難と事故について、会社は責任を負わない。", "事故が起きたときは、2日以内に総務部へ届け出る。"])]


def _p(text: str, style: str = "") -> str:
    return f'<w:p>{f"<w:pPr><w:pStyle w:val={chr(34)}{style}{chr(34)}/></w:pPr>" if style else ""}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def word_file(today: date) -> tuple[str, bytes]:
    y = fiscal_year(today, 4)
    head = [("文書番号", "総-041"), ("所管", "総務部"), ("施行日", f"令和{y - 2018}年10月1日"), ("次回見直し", f"令和{y - 2016}年9月30日"), ("版", "第1版"), ("公開範囲", "全社")]
    table = "<w:tbl>" + "".join(f"<w:tr><w:tc>{_p(a)}</w:tc><w:tc>{_p(b)}</w:tc></w:tr>" for a, b in head) + "</w:tbl>"
    body = _p("駐車場利用規程") + table + "".join(_p(f"（{t}）") + "".join(_p(x, "Article" if i == 0 else "Paragraph") for i, x in enumerate(xs)) for t, xs in _CLAUSES)
    level = lambda n, text, form="decimal": f'<w:lvl w:ilvl="{n}"><w:start w:val="{1 if n == 0 else 2}"/><w:numFmt w:val="{form}"/><w:lvlText w:val="{text}"/></w:lvl>'      # noqa: E731
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:document {_W}><w:body>{body}</w:body></w:document>',
        "word/numbering.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:numbering {_W}><w:abstractNum w:abstractNumId="0">{level(0, "第%1条")}{level(1, "%2")}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>',
        "word/styles.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:styles {_W}><w:style w:type="paragraph" w:styleId="Article"><w:name w:val="Article"/><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr></w:style><w:style w:type="paragraph" w:styleId="Paragraph"><w:name w:val="Paragraph"/><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr></w:style></w:styles>'}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return "駐車場利用規程.docx", out.getvalue()
