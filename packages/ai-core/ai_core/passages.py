"""Splits a text with Markdown headings into passages for the search."""
from __future__ import annotations

import re

PASSAGE = 420


def split(text: str) -> list[dict]:
    """[{heading, text}] of about PASSAGE characters, never across a heading."""
    out: list[dict] = []
    heading, lines = "", []

    def flush() -> None:
        body = "\n".join(lines).strip()
        lines.clear()
        if not body:
            return
        is_table = body.lstrip().startswith("|")
        head = body.splitlines()[:2] if is_table else []
        part: list[str] = []
        for line in body.splitlines():
            for piece in ([line] if is_table or len(line) <= PASSAGE else
                          re.findall(rf".{{1,{PASSAGE}}}(?:[。．.!?！？]|$)|.{{1,{PASSAGE}}}", line)):
                if part and sum(map(len, part)) + len(piece) > PASSAGE:
                    out.append({"heading": heading, "text": "\n".join(part)})
                    part = list(head)
                part.append(piece)
        if part and part != head:
            out.append({"heading": heading, "text": "\n".join(part)})

    for line in text.splitlines():
        m = re.match(r"(#{1,3})\s+(.+)", line)
        if m:
            flush()
            heading = "" if len(m.group(1)) == 1 else m.group(2).strip()
        else:
            lines.append(line)
    flush()
    return out
