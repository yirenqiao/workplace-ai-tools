"""Drafts for the answer column of the official sheet, made from the evidence. No AI: names, dates and numbers are copied.

The answers go into a Japanese form, so they are always Japanese.
"""
from __future__ import annotations

import re

from .judge import Material, norm

KINDS = ("name", "cycle", "digits", "how")


def kind(question: str) -> str:
    """What the question wants: the name of a paper, how often and when, a number of digits, or a description."""
    if "実施頻度" in question:
        return "cycle"
    if "桁数" in question:
        return "digits"
    if "文書名" in question or "文書の" in question and "名" in question:
        return "name"
    return "how"


def _cite(m: Material, e: dict) -> str:
    paper = m.by_id.get(e["doc"])
    if paper is None:
        return "PC点検の結果"
    label = e["label"]
    where = re.match(r"第\d+条(?:の\d+)?|\d+(?:\.\d+)+", label)
    title = paper.cite()
    if where:
        return f"{title}{'　' if where[0][0].isdigit() else ''}{where[0]}"
    return title if not label or label in title or len(label) > 30 else f"{title}「{label}」"


def _names(m: Material, evidence: list[dict]) -> str:
    out: list[str] = []
    for e in evidence:
        if e["need"] == "cycle" or e["source"] == "pc":
            continue
        text = _cite(m, e)
        base = text.split("第")[0]
        same = next((i for i, x in enumerate(out) if x.split("第")[0] == base and "第" in x and "第" in text), None)
        if text in out or same is not None and text.split("第", 1)[1] in out[same].replace("、第", "第"):
            continue
        if same is not None:
            out[same] += "、第" + text.split("第", 1)[1]
        else:
            out.append(text)
    return "\n".join(out[:4])


def _day(iso: str) -> str:
    y, mo, d = iso.split("-")
    return f"{y}年{int(mo)}月{int(d)}日"


def answer(question: str, found: dict, m: Material) -> str:
    """Empty when the papers say nothing that could be copied."""
    evidence, facts = [e for e in found["evidence"] if e["need"] != "concern"], found["facts"]         # what speaks against it does not go into an answer
    if not evidence or any(w[0] in ("says_no", "draft", "weak") for w in found["why"]) and found["status"] != "met" and not any(found["need"].values()):
        return ""
    want = kind(question)
    if want == "cycle":
        last = facts.get("last") or next((e["day"] for e in evidence if e["day"]), "")
        if not last and not facts.get("cycle"):
            return ""
        source = next((e for e in evidence if e["day"] == last), evidence[0])
        return f"実施頻度：{facts.get('cycle') or '［記入してください］'}\n直近の実施日：{_day(last) if last else '［記入してください］'}" + (f"（{_cite(m, source)}）" if last else "")
    if want == "digits":
        return f"{facts['length']}文字以上（{_cite(m, evidence[0])}）" if facts.get("length") else ""
    if want == "name":
        return _names(m, evidence)
    lines = []
    if "pcs" in facts:
        lines.append(f"PC点検：{facts['pcs']}台のうち{facts['pcs_ok']}台で設定済み")
    if facts.get("services"):
        lines.append(f"重要な情報を扱うクラウドサービス {facts['services']}件のうち{facts['protected']}件で多要素認証を使用")
    if "rows" in facts and not lines:
        head = next((e for e in evidence if e.get("rows")), None)
        if head:
            lines.append(f"{_cite(m, head)}で管理（{facts['rows']}件）")
    for e in evidence:
        if len(lines) >= 3 or e["source"] == "pc" or e.get("rows") or e["need"] == "cycle":
            continue
        text = re.sub(r"\s+", " ", e["quote"]).strip().rstrip("…")
        line = f"{text}（{_cite(m, e)}）"
        if norm(line) not in map(norm, lines):
            lines.append(line)
    return "\n".join(lines)


def answers(check: dict, found: dict, m: Material) -> dict[str, str]:
    return {str(q["row"]): text for q in check["questions"] if (text := answer(q["text"], found, m))}
