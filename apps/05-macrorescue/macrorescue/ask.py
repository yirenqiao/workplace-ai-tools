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
from .tell import Texts
from .work import Work

PIECE = 6           # lines in a piece
ROOM = {"ja": 1700, "en": 3500}          # characters that the model reads, about 900 tokens: most of the waiting time
ROLE = {"ja": "Excel マクロの引き継ぎを手伝う人", "en": "the person who helps somebody to take over an Excel macro"}
SHAPE = {"ja": "3文以内で答える。最初の文で、聞かれたことに答える。前置きは書かない。シートや列の見出しなど、資料の言葉をそのまま使う。",
         "en": "answer in at most 3 sentences, in plain words for somebody who cannot read code. The first sentence answers the question. No introduction. Use the names of sheets and headings as they stand in the sources."}
PURPOSE = {"ja": "3文で、1文は60字以内で書く。1文目は、どのシートを読んで、どのシートに何を書くマクロか。2文目は、特別な決まりを2つまで。3文目は、最後に画面やブックに何が残るか。資料の言葉をそのまま使い、書かれていない目的や効果は書かない。前置きは書かない。",
           "en": "write 3 sentences of at most 25 words each. First sentence: which sheet the macro reads, and what it writes into which sheet. Second sentence: at most two special rules. Third sentence: what is left on the screen or in the workbook at the end. "
                 "Use the words of the source. Do not write about aims or benefits that are not in the source. No introduction."}


class Ask:
    def __init__(self, core: Core, shelf: Shelf, work: Work):
        self.core, self.shelf, self.work = core, shelf, work

    def pieces(self, macro_id: int, lang: str = "en") -> list[dict]:
        """The explanation in pieces, with the notes of the author. Japanese for a Japanese answer, otherwise English: these two are the most exact, and small models read them best"""
        lang = "ja" if lang == "ja" else "en"
        r, t = self.work.report(macro_id, lang), Texts(lang)
        if r["locked"]:
            raise AIError("macro_not_allowed")
        macros, _ = self.work.macros(macro_id)
        notes = {m.name: m.comments for m in macros.modules}
        whole = {"doc": r["title"], "level": r["level"], "module": "", "from": 0, "to": 0}
        out = []
        if r["rules"]:
            text = "\n".join((t("src.rule", n=x["line"], proc=x["proc"], text=x["text"]) if x["proc"] else t("src.line", n=x["line"], text=x["text"])) + (" → " + t("x.comma").join(x["then"]) if x["then"] else "") + (f" ({x['who']})" if x["who"] else "") + (" " + t("src.note", text=x["comment"]) if x["comment"] else "") for x in r["rules"][:24])
            out.append({"doc": r["title"], "heading": t("tab.rules"), "text": text, "level": r["level"], "module": r["rules"][0]["module"], "from": r["rules"][0]["line"], "to": r["rules"][-1]["line"]})
        if r["risks"]:
            out.append({"doc": r["title"], "heading": t("tab.risks"), "text": "\n".join(t("src.line", n=x["line"], text=x["text"]) for x in r["risks"][:14]), "level": r["level"], "module": r["risks"][0]["module"], "from": min(x["line"] for x in r["risks"][:14]), "to": max(x["line"] for x in r["risks"][:14])})
        for p in r["procs"]:
            own = {n: c for n, c in notes.get(p["module"], {}).items() if p["line"] - 2 <= n <= p["end"]}
            lines = [(s["line"], t("src.line", n=s["line"], text="\u2003" * s["depth"] + s["text"])) for s in p["steps"] if s["kind"] not in ("quiet", "look")]
            lines += [(n - .5, t("src.line", n=n, text=t("src.note", text=c))) for n, c in own.items()]
            lines.sort(key=lambda x: x[0])
            for i in range(0, len(lines), PIECE):
                part = lines[i:i + PIECE]
                a, b = int(part[0][0] + .5), int(part[-1][0] + .5)
                out.append({"doc": r["title"], "heading": t("src.heading", name=p["name"], a=a, b=b), "text": "\n".join(x for _, x in part), "level": r["level"], "module": p["module"], "from": a, "to": b})
        start, places = self._overview(r, t)
        out += [{**whole, "heading": t(key), "text": text} for key, text in (("sum.starts", start), ("src.whole", places)) if text]
        for p in out:           # people ask for percent, the code says 0.12; and they ask for headings: the letters of the columns only cost time
            p["text"] = re.sub(r"(?<=[”」]) ?[(（](?:column [A-Z]+, row \w+|[A-Z]+列 \w+ 行目)[)）]", "", p["text"])
            p["text"] = re.sub(r"(?<![\d.])0?\.\d+(?![\d.%])", lambda m: f"{m[0]} ({float(m[0]) * 100:g}%)", p["text"])
        return out

    @staticmethod
    def _overview(r: dict, t: Texts) -> tuple[str, str]:
        """How it is started with the notes of the author, and what it reads and writes"""
        def areas(key: str) -> str:
            found: dict[str, list[str]] = {}
            for p in r["procs"]:
                for a in p[key]:
                    if a["known"]:
                        cols = found.setdefault(a["sheet"], [])
                        cols += [c["name"] for c in a["cols"] if c["name"] and c["name"] not in cols]
            return "; ".join(t("gist.area", sheet=s, cols=t("gist.dot").join(c)) if c else t("x.sheet", name=s) for s, c in found.items()) or t("sum.nothing")

        def line(key: str, text: str) -> str:
            return t(key) + t("common.colon") + text
        starts = [t("x.quote", a=e["name"]) + "".join(f" ({t('start.' + s['how'], label=s['label'], sheet=s.get('sheet', ''))})" for s in e["starts"] if s["how"] != "list") for e in r["entries"]]
        begin = [line("doc.file", r["file"]), *([line("sum.starts", t("x.comma").join(starts))] if starts else []), *(line("sum.author", a) for a in r["author"])]
        clears = list(dict.fromkeys(x for p in r["procs"] for x in p["clears"]))
        outside = sorted({p["what"] for p in r["problems"] if p["kind"] == "outside" and not p["member"]})
        return "\n".join(begin), "\n".join([line("sum.reads", areas("reads")), line("sum.writes", areas("writes")), *([line("sum.clears", "; ".join(clears))] if clears else []), *([line("sum.outside", t("x.comma").join(outside))] if outside else [])])

    def stream(self, macro_id: int, question: str, lang: str = "en", confirmed: bool = False) -> Iterator[dict]:
        pieces = self.pieces(macro_id, lang)
        texts = [p["text"] for p in pieces]
        search = answer.same_language(self.core.gateway, question, texts)
        found = [h["index"] for h in TextIndex(texts, [p["heading"] for p in pieces]).search(search if search == question else f"{search} {question}", len(pieces))]
        # always: what it reads, writes and empties, and the buried rules, where condition and result stand in one line and are the easiest to read correctly
        first = [len(pieces) - 1, *([0] if self.work.report(macro_id)["rules"] else [])]
        order, room = [], ROOM["ja" if lang == "ja" else "en"]
        for i in dict.fromkeys([*first, *found, *range(len(pieces))]):
            if len(texts[i]) <= room or i in first:
                order.append(i)
                room -= len(texts[i])
        yield from self._answer([pieces[i] for i in order], question, "ask_macro", lang, SHAPE, confirmed, 400)

    def purpose(self, macro_id: int, lang: str = "en", confirmed: bool = False) -> Iterator[dict]:
        t = Texts("ja" if lang == "ja" else "en")
        r = self.work.report(macro_id, t.lang)
        if r["locked"]:
            raise AIError("macro_not_allowed")
        says = [x for p in r["procs"] for x in p["says"]][:3]
        # one source, so that every sentence can be checked against everything that is known
        text = "\n".join([*self._overview(r, t), *(t("src.says", text=x) for x in says), *([t("tab.rules") + t("common.colon"), *(x["text"] + (" → " + t("x.comma").join(x["then"][:2]) if x["then"] else "") for x in r["rules"][:14])] if r["rules"] else [])])
        yield from self._answer([{"doc": r["title"], "heading": t("src.whole"), "text": text, "level": r["level"], "module": "", "from": 0, "to": 0}], Texts(lang)("purpose.question"), "macro_purpose", lang, PURPOSE, confirmed, 450)

    def _answer(self, hits: list[dict], question: str, feature: str, lang: str, shape: dict, confirmed: bool, tokens: int) -> Iterator[dict]:
        yield from answer.stream(self.core.gateway, hits, question, feature, lang=lang, role=ROLE, shape=shape, keep=("module", "from", "to"),
                                 local_only=hits[0]["level"] == "confidential", confirmed=confirmed, max_tokens=tokens)
