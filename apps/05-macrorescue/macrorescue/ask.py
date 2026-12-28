"""Questions about a macro, and what it is for. The model reads the explanation that the rules wrote, never the raw file.

Every piece carries its line numbers, so an answer can be checked against the code. Passwords are masked before.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

from ai_core import answer
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.textindex import TextIndex

from .shelf import Shelf
from .work import Work

READ, PIECE = 3, 14          # pieces that the model reads; lines in a piece. Five pieces took a minute on 4 cores
SHAPE = "3文以内で答える。最初の文で、聞かれたことに答える。前置きは書かない。シートや列の見出しなど、資料の言葉をそのまま使う。"
PURPOSE = "3文で、1文は60字以内で書く。1文目は、どのシートを読んで、どのシートに何を書くマクロか。2文目は、特別な決まりを2つまで。3文目は、最後に画面やブックに何が残るか。資料の言葉をそのまま使い、書かれていない目的や効果は書かない。前置きは書かない。"
RULES = "埋もれた決まり"
QUESTION = {"ja": "このマクロは、何のためのもので、何をしますか？", "zh": "这个宏是做什么用的？会做些什么？", "en": "What is this macro for, and what does it do?"}


class Ask:
    def __init__(self, core: Core, shelf: Shelf, work: Work):
        self.core, self.shelf, self.work = core, shelf, work

    def pieces(self, macro_id: int) -> list[dict]:
        """The explanation (always the Japanese one, it is the most exact) in pieces, with the notes of the author"""
        r = self.work.report(macro_id, "ja")
        if r["locked"]:
            raise AIError("macro_not_allowed")
        macros, _ = self.work.macros(macro_id)
        notes = {m.name: m.comments for m in macros.modules}
        out = [{"doc": r["title"], "heading": "全体", "text": self._overview(r), "level": r["level"], "module": "", "from": 0, "to": 0}]
        if r["rules"]:
            text = "\n".join(f"{x['line']}行目：{x['text']}{'　→　' + '、'.join(x['then']) if x['then'] else ''}{'（作った人のメモ：' + x['comment'] + '）' if x['comment'] else ''}" for x in r["rules"][:24])
            out.append({"doc": r["title"], "heading": RULES, "text": text, "level": r["level"], "module": r["rules"][0]["module"], "from": r["rules"][0]["line"], "to": r["rules"][-1]["line"]})
        for p in r["procs"]:
            own = {n: c for n, c in notes.get(p["module"], {}).items() if p["line"] - 2 <= n <= p["end"]}
            lines = [(s["line"], f"{s['line']}行目：{'　' * s['depth']}{s['text']}") for s in p["steps"] if s["kind"] not in ("quiet", "look")]
            lines += [(n - .5, f"{n}行目：（作った人のメモ）{c}") for n, c in own.items()]
            lines.sort(key=lambda x: x[0])
            for i in range(0, len(lines), PIECE):
                part = lines[i:i + PIECE]
                a, b = int(part[0][0] + .5), int(part[-1][0] + .5)
                out.append({"doc": r["title"], "heading": f"{p['name']}（{a}～{b}行目）", "text": "\n".join(x for _, x in part), "level": r["level"], "module": p["module"], "from": a, "to": b})
        for p in out:           # people ask for percent, the code says 0.12
            p["text"] = re.sub(r"× (0?\.\d+)(?!\d)", lambda m: f"× {m[1]}（{float(m[1]) * 100:g}%）", p["text"])
        return out

    @staticmethod
    def _overview(r: dict) -> str:
        def areas(key: str) -> str:
            found: dict[str, list[str]] = {}
            for p in r["procs"]:
                for a in p[key]:
                    if a["known"]:
                        cols = found.setdefault(a["sheet"], [])
                        cols += [c["name"] for c in a["cols"] if c["name"] and c["name"] not in cols]
            return "、".join(f"シート「{s}」{'（' + '・'.join(c) + '）' if c else ''}" for s, c in found.items()) or "（はっきりしない）"
        starts = [f"「{e['name']}」" + "".join(f"（ボタン「{s['label']}」）" if s["how"] == "button" else f"（{s['label']}）" if s["how"] == "key" else "" for s in e["starts"]) for e in r["entries"]]
        out = [f"マクロの名前：{r['title']}", f"始め方：{'、'.join(starts)}" if starts else "", f"読むところ：{areas('reads')}", f"書くところ：{areas('writes')}"]
        out += [f"作った人のメモ：{a}" for a in r["author"]]
        out += [f"ブックの外に触る命令：{'、'.join(sorted({p['what'] for p in r['problems'] if p['kind'] == 'outside'}))}"] if any(p["kind"] == "outside" for p in r["problems"]) else []
        return "\n".join(x for x in out if x)

    def stream(self, macro_id: int, question: str, lang: str = "ja", confirmed: bool = False) -> Iterator[dict]:
        pieces = self.pieces(macro_id)
        wanted = question if lang == "ja" else answer.to_japanese(self.core.gateway, question) + " " + question
        order = [h["index"] for h in TextIndex([p["text"] for p in pieces], [p["heading"] for p in pieces]).search(wanted, READ)]
        order += [i for i in range(len(pieces)) if i not in order][:max(0, READ - len(order))] if len(pieces) <= READ + 2 else []
        first = [i for i, p in enumerate(pieces) if p["heading"] == RULES]          # condition and result in one line: the easiest to read correctly
        order = (first + [i for i in order if i not in first])[:READ]
        yield from self._answer([pieces[i] for i in order] or pieces[:READ], question, "ask_macro", lang, SHAPE, confirmed, 400)

    def purpose(self, macro_id: int, lang: str = "ja", confirmed: bool = False) -> Iterator[dict]:
        pieces = self.pieces(macro_id)
        r = self.work.report(macro_id, "ja")
        says = [x for p in r["procs"] for x in p["says"]][:3]
        # one source, so that every sentence can be checked against everything that is known
        text = "\n".join([pieces[0]["text"], *(f"最後に画面に出す文：{x}" for x in says), *(["埋もれた決まり：", *(x["text"] + ("　→　" + "、".join(x["then"][:2]) if x["then"] else "") for x in r["rules"][:14])] if r["rules"] else [])])
        hits = [{**pieces[0], "text": text}]
        yield from self._answer(hits, QUESTION.get(lang, QUESTION["ja"]), "macro_purpose", lang, PURPOSE, confirmed, 450)

    def _answer(self, hits: list[dict], question: str, feature: str, lang: str, shape: str, confirmed: bool, tokens: int) -> Iterator[dict]:
        yield from answer.stream(self.core.gateway, hits, question, feature, lang=lang, role="Excel マクロの引き継ぎを手伝う人", shape=shape, keep=("module", "from", "to"),
                                 local_only=hits[0]["level"] == "confidential", confirmed=confirmed, max_tokens=tokens)



