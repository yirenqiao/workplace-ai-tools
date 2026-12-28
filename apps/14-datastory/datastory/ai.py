"""What the language model may do: write the same facts more fluently.

It gets the finished sentences of the program, never the table. Its numbers are checked like those of a person: a sentence with a number
that does not agree, or with a reason that is not in the data, is thrown away and the sentence of the program stays. What was thrown
away is kept and shown.
"""
from __future__ import annotations

import json
import re

from ai_core.answer import said
from ai_core.errors import AIError

from .check import _COUNTS, flat as _flat
from .desk import Desk, put
from .words import Words

_WRITE = {"en": """You write for an article about data. Rewrite the sentences under FACTS so that they read well.
1. Copy numbers, units, periods and names exactly as they stand in the fact. Do not calculate, do not round, do not add a number. Write "2.4 times as high", never "2.4 times higher".
2. Every sentence says whose number it is and from when, with the name and the period that stand in the fact, even if the sentence before said so. Never turn a rise into a fall.
3. Give no reason, no opinion and no forecast: they are not in the data. Write "highest", "record", "only" and the like only where the fact has it.
4. Write one or two sentences for each numbered fact. Keep the numbering: do not add a fact and do not leave one out.
5. Use plain words and do not exaggerate. Do not repeat the same phrase.
The heading is one line of about eight words that says only what the facts say.
Write in {lang}.""",
          "ja": """あなたは、データを扱う記事の書き手です。【事実】の文を、読みやすい記事の文に書き直します。
1. 数字、時期、名前は、事実のとおりに写します。計算をしません。新しい数字を書きません。丸めません。
2. どの文にも、だれの、いつの数字かを書きます（例：「水族館の来場者数は」）。前の文にあるからといって、名前を省きません。増えたか減ったかを変えません。
3. 理由や原因、感想、予想を書きません。データにないからです。
4. 事実の番号ごとに、1～2文で書きます。番号を増やしたり、減らしたりしません。
5. 大げさな言葉を使わず、同じ言い回しをくり返しません。
見出しは、事実から言えることだけを、25字くらいの1文で書きます。
答えは{lang}で書きます。"""}
_FACTS = {"en": "HEADING: {head}\nFACTS:\n{facts}", "ja": "【見出し】{head}\n【事実】\n{facts}"}
LANG = {"en": "British English", "ja": "日本語（だ・である調）", "zh": "Simplified Chinese (中文简体)"}
# letters that exist only in simplified Chinese: small models slip into it in the middle of a Japanese sentence
_SLIP = re.compile("[从这们为进对应时务发现过还说话给让议设证访问闻题业东车见观规视觉级红约纪细终经结绕统继续维网罗钥银铁错间闭闲远违连迟邮释钟险际陆阳阴阵隐难韩页顶项顺须预领频额风飞饭饮馆驱验鱼鸟龙减]")

# "590 orders" where the table counts barrels: a noun behind a number that no sentence of the chapter has
_DAY = re.compile(r"(?<!week of )(?<!weeks from )(?<!week from )(?<!week beginning )(?<!week commencing )(?<!week starting )(?<!weeks starting )(?<!w/c )(?<!\d)(\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))", re.I)
_THINGS = re.compile(r"\d(?:[ -](?:million|thousand))? ((?:unit|order|item|customer|visitor|visit|people|person|passenger|member|user|client|call|job|ticket|patient|pupil|student|book|loan|case|booking|appointment|transaction|sale|product|copie|copy|barrel|bottle|parcel|deliverie|delivery|trip|journey|event|incident|piece|pound|hour|minute|day|week|month|mile|kilometre|litre|tonne)s?)\b", re.I)


class Ask:
    def __init__(self, core, desk: Desk):
        self.core, self.desk = core, desk

    def draft(self, story: int, ui: Words, confirmed: bool = False):
        """Goes through the chapters; yields what happened with each, so that the editor can follow."""
        r = self.desk.row(story)
        level = self.desk.source(r["source"])["level"]
        _q, judge, w = self.desk.tools(r)
        chapters = [c for c in r["data"]["chapters"] if c["on"]]
        kept = dropped = broken = 0
        model = ""
        for i, c in enumerate(chapters):
            yield {"type": "progress", "at": i, "of": len(chapters), "chapter": c["id"]}
            open_ = [k for k, s in enumerate(c["steps"]) if not s.get("fixed")]
            facts = "\n".join(f"[{n}] {c['steps'][k]['text']}" for n, k in enumerate(open_, 1))
            names = ["head", *(f"s{n}" for n in range(1, len(open_) + 1))]
            schema = {"type": "object", "properties": {n: {"type": "string"} for n in names}, "required": names}
            reply, info = self.core.gateway.text([{"role": "system", "content": said(_WRITE, w.lang).replace("{lang}", LANG.get(w.lang, w("language.name")))}, {"role": "user", "content": said(_FACTS, w.lang).replace("{head}", c["head"]).replace("{facts}", facts)}],
                                                 "write_story", floor=level, confirmed=confirmed, max_tokens=700, schema=schema, temperature=.3)
            model = info.get("model", "") or model
            try:
                told = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
            except ValueError as exc:          # an answer that breaks off costs one chapter, not the work on all the others
                told, broken = {}, broken + 1
                if broken == len(chapters):
                    raise AIError("model_error", status="JSON") from exc
            fresh, out = self.desk.row(story), []
            d = fresh["data"]
            now = next((x for x in d["chapters"] if x["id"] == c["id"]), None)
            if now is None:
                continue
            for key, old, new in [(f"{c['id']}.head", c["head"], told.get("head")), *((f"{c['id']}.{k}", c["steps"][k]["text"], told.get(f"s{n}")) for n, k in enumerate(open_, 1))]:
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
                reason = self.wrong(judge, c, old, new, part == "head", w, ui) if told else ui("drop.broken")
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
        if w.lang == "ja" and _SLIP.search(new) or w.lang == "en" and re.search(r"[\u3040-\u30ff\u3400-\u9fff]", new) or re.search(r"［|\[[a-z ]+\]", new) and not re.search(r"［|\[[a-z ]+\]", old):
            return ui("drop.language")
        got = judge.check(new, c["facts"], c["subject"], "" if head else c["head"])
        bad = next((n for n in got["numbers"] if n["status"] not in ("ok", "skip")), None)
        if bad:
            return ui("drop.number", n=bad["text"], why=why(bad, ui))
        if got["causes"]:
            return ui("drop.cause", text=new[got["causes"][0]["a"]:got["causes"][0]["b"]])
        claim = next((m for m in judge.re["claim"].finditer(_flat(new)) if m.group().lower() not in _flat(old).lower()), None)
        if claim:
            return ui("drop.claim", text=claim.group())
        sloppy = w.lang == "en" and re.search(r"[\d.]+ times (?:higher|more|larger|greater|bigger|lower|less|fewer|smaller)", new)
        if sloppy:          # "5.6 times higher" can be read as 6.6 times as high
            return ui("drop.times", text=sloppy.group())
        had = judge.check(old, c["facts"], c["subject"], "" if head else c["head"])["numbers"]
        if not head:
            have = {round(n["v"], 6) for n in judge.numbers_in(_flat(new), [])} | ({_COUNTS[x] for x in re.findall(r"[a-z]+", new.lower()) if x in _COUNTS} if w.lang == "en" else set())          # "six months" for "6 months"
            lost = [n["text"] for n in had if n["status"] == "ok" and not any(round(x["v"], 6) in have for x in judge.numbers_in(_flat(n["text"]), []))]
            if lost:
                return ui("drop.lost", n=lost[0])
        there, here = ({k for _a, _b, k in judge.groups_in(_flat(x))} for x in (old, new))
        around = " ".join([old] if head else [c["head"], *(s["text"] for s in c["steps"])])          # what the sentence may speak of
        strange = here - {k for _a, _b, k in judge.groups_in(_flat(around))}
        if strange:
            d, g = next(iter(strange))
            return ui("drop.stranger", name=judge.q.dims[d]["groups"][g])
        thing = next((m for m in _THINGS.finditer(_flat(new)) if not re.search(rf"\b{m[1]}\b", _flat(around), re.I)), None) if w.lang == "en" else None
        if thing:
            return ui("drop.thing", text=thing[1])
        times = [{str(p["t"] or p["key"]) for p in judge.periods_in(_flat(x)) if p["key"]} for x in (around, new)]
        if times[1] - times[0]:
            return ui("drop.time")
        if w.lang == "en" and judge.q.grain == "week" and set(_DAY.findall(new)) - set(_DAY.findall(old)):          # "the week of 12 October" is not "on 12 October"
            return ui("drop.time")
        named = there - here
        if named and (not head or not here):          # "There were 9,123 visitors" is right only for him who still remembers the heading
            d, g = next(iter(named))
            return ui("drop.name", name=judge.q.dims[d]["groups"][g])
        if turned(judge, old, new):
            return ui("drop.turned")
        return ""


def turned(judge, old: str, new: str) -> bool:
    """Only falls in the sentence of the program and only rises in that of the model, or the other way round."""
    signs = []
    for text in (old, new):
        s = {k for k in ("up", "down") if any(True for m in judge.re[k].finditer(_flat(text)) if not judge.re["most"].search(_flat(text)[max(0, m.start() - 4):m.start()] + "\0"))}
        signs.append(s)
    return len(signs[0]) == len(signs[1]) == 1 and signs[0] != signs[1]
