"""A Word file to practise with: a policy as companies really write them. The clause numbers are not in the text,
Word counts them, and the head stands in a table."""
from __future__ import annotations

import io
import zipfile
from datetime import date

from ai_core.periods import fiscal_year

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_CLAUSES = [("Purpose", ["This policy sets out how staff can use the car park behind the head office."]),
            ("Who can have a space", ["You can have a parking space if your journey by public transport takes more than 60 minutes each way.", "Warehouse staff on the early shift can have a space in any case."]),
            ("Applying", ["Apply to Operations by the 20th of the month before you want to start."]), ("Cost", ["A space costs £15 a month. The amount is taken from your salary."]),
            ("Company cars", ["Company cars are parked in the marked bays. Book them as described in section 3 of the Company Car Policy."]),
            ("Damage and theft", ["The company is not liable for damage or theft in the car park.", "Report any damage to Operations within two days."])]


def _p(text: str, style: str = "") -> str:
    return f'<w:p>{f"<w:pPr><w:pStyle w:val={chr(34)}{style}{chr(34)}/></w:pPr>" if style else ""}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def word_file(today: date) -> tuple[str, bytes]:
    y = fiscal_year(today, 4)
    head = [("Document no.", "OPS-041"), ("Owner", "Operations"), ("Effective from", f"1 October {y}"), ("Next review", f"30 September {y + 2}"), ("Version", "1"), ("Audience", "All staff")]
    table = "<w:tbl>" + "".join(f"<w:tr><w:tc>{_p(a)}</w:tc><w:tc>{_p(b)}</w:tc></w:tr>" for a, b in head) + "</w:tbl>"
    body = _p("Car Park Policy") + table + "".join(_p(title, "Section") + "".join(_p(x, "Clause") for x in texts) for title, texts in _CLAUSES)
    level = lambda n, text: f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="{text}"/></w:lvl>'      # noqa: E731
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:document {_W}><w:body>{body}</w:body></w:document>',
        "word/numbering.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:numbering {_W}><w:abstractNum w:abstractNumId="0">{level(0, "%1.")}{level(1, "%1.%2")}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>',
        "word/styles.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:styles {_W}><w:style w:type="paragraph" w:styleId="Section"><w:name w:val="Section"/><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr></w:style><w:style w:type="paragraph" w:styleId="Clause"><w:name w:val="Clause"/><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr></w:style></w:styles>'}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return "Car Park Policy.docx", out.getvalue()
