"""Builds a small Word file for the tests."""
import io
import zipfile
from xml.sax.saxutils import escape


def docx(paragraphs: list[tuple[str, str]], table: list[list[str]]) -> bytes:
    para = lambda text, style="": (f'<w:p>{f"<w:pPr><w:pStyle w:val={chr(34)}{style}{chr(34)}/></w:pPr>" if style else ""}'  # noqa: E731
                                   f"<w:r><w:t>{escape(text)}</w:t></w:r></w:p>")
    rows = "".join("<w:tr>" + "".join(f"<w:tc>{para(c)}</w:tc>" for c in row) + "</w:tr>" for row in table)
    body = "".join(para(text, style) for style, text in paragraphs) + f"<w:tbl>{rows}</w:tbl>"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{body}</w:body></w:document>")
    return out.getvalue()
