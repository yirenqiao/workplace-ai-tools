"""What the language model may do: write the same facts more fluently.

It gets the finished sentences of the program, never the table. Its numbers are checked like those of a person: a sentence with a number
that does not agree, or with a reason that is not in the data, is thrown away and the sentence of the program stays. What was thrown
away is kept and shown.
"""
from __future__ import annotations

import json
import re

from ai_core.errors import AIError

from .desk import Desk, put
from .words import Words

_WRITE = """あなたは、データを扱う記事の書き手です。【事実】の文を、読みやすい記事の文に書き直します。
1. 数字、時期、名前は、事実のとおりに写します。計算をしません。新しい数字を書きません。丸めません。
2. どの文にも、だれの、いつの数字かを書きます（例：「水族館の来場者数は」）。前の文にあるからといって、名前を省きません。増えたか減ったかを変えません。
3. 理由や原因、感想、予想を書きません。データにないからです。
4. 事実の番号ごとに、1～2文で書きます。番号を増やしたり、減らしたりしません。
5. 大げさな言葉を使わず、同じ言い回しをくり返しません。
見出しは、事実から言えることだけを、25字くらいの1文で書きます。
答えは{lang}で書きます。"""
LANG = {"ja": "日本語（だ・である調）", "zh": "中文（简体）", "en": "English"}
# letters that exist only in simplified Chinese: small models slip into it in the middle of a Japanese sentence
_SLIP = re.compile("[从这们为进对应时务发现过还说话给让议设证访问闻题业东车见观规视觉级红约纪细终经结绕统继续维网罗钥银铁错间闭闲远违连迟邮释钟险际陆阳阴阵隐难韩页顶项顺须预领频额风飞饭饮馆驱验鱼鸟龙减]")


class Ask:
    def __init__(self, core, desk: Desk):
        self.core, self.desk = core, desk

    def draft(self, story: int, ui: Words, confirmed: bool = False):
        """Goes through the chapters; yields what happened with each, so that the editor can follow."""
        r = self.desk.row(story)
        level = self.desk.source(r["source"])["level"]
        _q, judge, w = self.desk.tools(r)
        chapters = [c for c in r["data"]["chapters"] if c["on"]]
        kept = dropped = 0
        model = ""
        for i, c in enumerate(chapters):
            yield {"type": "progress", "at": i, "of": len(chapters), "chapter": c["id"]}
            facts = "\n".join(f"[{k + 1}] {s['text']}" for k, s in enumerate(c["steps"]))
            schema = {"type": "object", "properties": {"head": {"type": "string"}, **{f"s{k + 1}": {"type": "string"} for k in range(len(c["steps"]))}}, "required": ["head", *(f"s{k + 1}" for k in range(len(c["steps"])))]}
            reply, info = self.core.gateway.text([{"role": "system", "content": _WRITE.replace("{lang}", LANG.get(w.lang, w("language.name")))}, {"role": "user", "content": f"【見出し】{c['head']}\n【事実】\n{facts}"}],
                                                 "write_story", floor=level, confirmed=confirmed, max_tokens=700, schema=schema, temperature=.3)
            model = info.get("model", "") or model
            try:
                said = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
            except ValueError as exc:
                raise AIError("model_error", status="JSON") from exc
            fresh, out = self.desk.row(story), []
            d = fresh["data"]
            now = next((x for x in d["chapters"] if x["id"] == c["id"]), None)
            if now is None:
                continue
            for key, old, new in [(f"{c['id']}.head", c["head"], said.get("head")), *((f"{c['id']}.{k}", s["text"], said.get(f"s{k + 1}")) for k, s in enumerate(c["steps"]))]:
                part = key.split(".")[1]
                current = now["head"] if part == "head" else now["steps"][int(part)]["text"]
                new = " ".join(str(new or "").split())
                if w.lang != "en":
                    new = re.sub(r"(?<=[千万億亿]) (?=[A-Za-z])", "", new)
                    new = re.sub(r"(?<=[\d%]) (?=[\u3041-\u9fff])|(?<=[\u3041-\u9fff]) (?=[\d%])", "", new)
                if part == "head":
                    new = new.rstrip("。.")
                if current != old or key in d["hand"]:          # a person wrote here meanwhile: theirs stays
                    continue
                reason = self.wrong(judge, c, old, new, part == "head", w, ui)
                if reason:
                    out.append({"key": key, "text": new[:400], "why": reason})
                    dropped += 1
                else:
                    put(d, key, new)
                    kept += 1
            d["dropped"] = [x for x in d["dropped"] if x["key"].split(".")[0] != c["id"]] + out
            d["by"] = "ai" if kept else d["by"]
            self.desk.save(story, d)
        yield {"type": "result", "kept": kept, "dropped": dropped, "model": model}

    @staticmethod
    def wrong(judge, c: dict, old: str, new: str, head: bool, w: Words, ui: Words) -> str:
        """Why a sentence of the model cannot be used; empty when it can."""
        from .desk import why
        if len(new) < (6 if head else 10) or len(new) > 4 * len(old) + 60:
            return ui("drop.length")
        if w.lang == "ja" and _SLIP.search(new) or "［" in new and "［" not in old:
            return ui("drop.language")
        got = judge.check(new, c["facts"], c["subject"], "" if head else c["head"])
        bad = next((n for n in got["numbers"] if n["status"] not in ("ok", "skip")), None)
        if bad:
            return ui("drop.number", n=bad["text"], why=why(bad, ui))
        if got["causes"]:
            return ui("drop.cause", text=new[got["causes"][0]["a"]:got["causes"][0]["b"]])
        had = judge.check(old, c["facts"], c["subject"], "" if head else c["head"])["numbers"]
        if not head:
            have = {round(n["v"], 6) for n in judge.numbers_in(_flat(new), [])}
            lost = [n["text"] for n in had if n["status"] == "ok" and not any(round(x["v"], 6) in have for x in judge.numbers_in(_flat(n["text"]), []))]
            if lost:
                return ui("drop.lost", n=lost[0])
        named = {k for _a, _b, k in judge.groups_in(_flat(old))} - {k for _a, _b, k in judge.groups_in(_flat(new))}
        if named and not head:          # 「来場者数は9,123人」 is right only for him who still remembers the heading
            d, g = next(iter(named))
            return ui("drop.name", name=judge.q.dims[d]["groups"][g])
        if turned(judge, old, new):
            return ui("drop.turned")
        return ""


def _flat(text: str) -> str:
    from .check import flat
    return flat(text)


def turned(judge, old: str, new: str) -> bool:
    """Only falls in the sentence of the program and only rises in that of the model, or the other way round."""
    signs = []
    for text in (old, new):
        s = {k for k in ("up", "down") if any(True for m in judge.re[k].finditer(_flat(text)) if not judge.re["most"].search(_flat(text)[max(0, m.start() - 4):m.start()] + "\0"))}
        signs.append(s)
    return len(signs[0]) == len(signs[1]) == 1 and signs[0] != signs[1]
