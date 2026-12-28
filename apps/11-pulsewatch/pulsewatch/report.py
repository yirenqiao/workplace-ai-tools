"""The outage report for colleagues and the notice for the users, both written from the same facts. No AI is needed.

A cause that nobody has confirmed is called a guess, with its reasons. The checks at the end look for what must not leave the house.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

from ai_core import i18n, verify
from ai_core.wordfile import Word

from .desk import Desk

KINDS = ("inner", "notice")
FACE = {"en": "Calibri", "ja": "Yu Gothic", "zh": "Microsoft YaHei"}
_LOCALES = Path(__file__).resolve().parent / "locales"
_texts = lru_cache(maxsize=8)(lambda lang: i18n.bundle(lang, _LOCALES))
_MONTHS = "January February March April May June July August September October November December".split()


def say(lang: str, key: str, /, **params) -> str:
    text = _texts(lang).get(key, key)
    for k, v in params.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def clock(at: float, lang: str = "en", seconds: bool = True, long: bool = False) -> str:
    """14 Dec, 09:12:31; long: 14 December 2026, 09:12:31. In Japanese and Chinese always 12月14日 09:12:31."""
    d = dt.datetime.fromtimestamp(at)
    time = f"{d:%H:%M:%S}" if seconds else f"{d:%H:%M}"
    if lang != "en":
        return f"{d.month}月{d.day}日 {time}"
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}, {time}" if long else f"{d.day} {_MONTHS[d.month - 1][:3]}, {time}"


def period(i: dict, lang: str, seconds: bool = True) -> str:
    """From when to when. The day of the end is only written when it is another one, and nothing when it is the same minute."""
    a, b = clock(i["start"], lang, seconds, True), clock(i["end"], lang, seconds, True)
    if a == b:
        return a
    day = lambda t: t.rsplit(" ", 1)          # noqa: E731
    return say(lang, "rep.period", start=a, end=day(b)[1] if lang == "en" and day(a)[0] == day(b)[0] else b)


def span(seconds: float, lang: str = "en") -> str:
    seconds = max(0, round(seconds))
    if seconds < 90:
        return say(lang, "span.s", n=seconds)
    m = round(seconds / 60)
    if m < 90:
        return say(lang, "span.m", n=m)
    if m >= 2880:
        return say(lang, "span.d", n=round(m / 1440))
    return say(lang, "span.hm", h=m // 60, m=m % 60) if m % 60 else say(lang, "span.h", h=m // 60)


def words(c: dict, lang: str = "en") -> str:
    """A change as a sentence. The page does the same itself; the rules in cause.py read the English one."""
    if not c["code"]:
        return c["text"]
    p, code = dict(c["params"]), c["code"]
    if code == "setting":
        code = "setting_new" if p.get("from") is None else "setting_gone" if p.get("to") is None else code
    if isinstance(p.get("until"), (int, float)):
        p["until"] = clock(p["until"], lang)
    if "symptom" in p:
        p["symptom"] = say(lang, f"symptom.{p['symptom']}")
    if isinstance(p.get("percent"), float):
        p["percent"] = f"{p['percent']:g}"
    return say(lang, f"chg.{code}", **p)


def reason(w: dict, c: dict, lang: str = "en") -> str:
    p = dict(w["params"])
    for k in ("kind", "symptom", "topic"):
        if k in p:
            p[k] = say(lang, f"{k}.{p[k]}")
    if "words" in p:
        p["words"] = say(lang, "common.comma").join(p["words"])
    if "minutes" in p:
        p["ago"] = span(abs(c["minutes"]) * 60 if w["code"] in ("near", "before") else max(1, abs(p["minutes"]) * 60), lang)
    if "target" in p:
        p["target"] = c["change"]["target"] or "–"
    if w["code"] == "near" and abs(c["minutes"]) < .02:
        return say(lang, "why.near_now")
    if "at" in p:
        p["at"] = clock(dt.datetime.fromisoformat(p["at"]).timestamp(), lang)
    if "date" in p:
        p["date"] = clock(dt.datetime.fromisoformat(p["date"]).timestamp(), lang).split(", " if lang == "en" else " ")[0]
    return say(lang, f"why.{w['code']}", **p)


SHOWN = 0.5          # reasons that weigh less than this are not worth a line


def reasons(c: dict, lang: str = "en") -> list[str]:
    return [reason(w, c, lang) for w in c["why"] if w["points"] >= SHOWN and w["code"] != "fit_weak"]


def doubts(c: dict, lang: str = "en") -> list[str]:
    return [reason(w, c, lang) for w in c["why"] if w["points"] <= -SHOWN]


def effect(x: dict, lang: str = "en") -> str:
    return say(lang, f"effect.{x['symptom']}", name=x["name"])


def _what(x: dict, lang: str) -> str:
    """Without a verb: it may be over when somebody reads it."""
    return f"{x['name']}{say(lang, 'common.colon')}{say(lang, 'symptom.' + x['symptom'])}"


def events(i: dict, back: dict, lang: str = "en") -> list[tuple[float, str]]:
    """Everything with a time, in order: changes, stops, what people did, the return."""
    changed = lambda r: say(lang, "rep.change", what=(r["target"] + say(lang, "common.colon") if r["target"] else "") + words(r, lang))          # noqa: E731
    rows = [(c["change"]["at"], changed(c["change"])) for c in back["candidates"] if c["level"] != "weak" or c["minutes"] < 60]
    rows += [(r["at"], changed(r)) for r in back["after"]]
    for x in i["members"]:
        rows.append((x["start"], _what(x, lang) + (say(lang, "rep.error", text=x["text"]) if x["text"] else "")))
        if x["end"]:
            rows.append((x["end"], say(lang, "rep.back", name=x["name"])))
    if not i["sample"]:
        rows.append((i["told"], say(lang, "rep.told")))
    rows += [(a["at"], say(lang, "rep.act", what=a["note"] or say(lang, "act." + a["code"]))) for a in i["acts"]]
    return sorted(rows, key=lambda r: r[0])


def _chosen(i: dict, back: dict) -> dict | None:
    c = next((c for c in back["candidates"] if c["id"] == i["cause"].get("id")), None)
    return c or (back["candidates"][0] if back["found"] and not i["cause"].get("confirmed") else None)


def inner(i: dict, back: dict, lang: str = "en") -> str:
    f, first, sure = i["facts"], back["root"], i["cause"].get("confirmed")
    t = lambda key, **p: say(lang, f"rep.{key}", **p)          # noqa: E731
    item = lambda text, at=None, seconds=True: t("item", text=f"{clock(at, lang, seconds)}  {text}" if at else text)          # noqa: E731
    out = [t("h_summary"), f"{_what(first, lang)}{t('stop')}"]
    out.append(t("was", period=period(i, lang), span=span(i["end"] - i["start"], lang)) if i["end"] else t("still", start=clock(i["start"], lang, long=True)))
    if len(i["members"]) > 1:
        out.append(t("members", names=say(lang, "common.comma").join(x["name"] for x in i["members"])))
    if len(back["chain"]) > 1:
        out.append(t("chain", root=first["name"], name=back["chain"][0]["name"]))
    if not i["sample"]:
        out.append(t("told_after", span=span(i["told"] - i["start"], lang)) + (t("noticed", text=f["noticed"]) if f.get("noticed") else ""))
    out += ["", t("h_effect"), f.get("affect") or t("blank")]
    if f.get("people"):
        out.append(t("people", text=f["people"]))
    out += ["", t("h_course"), *(item(text, at) for at, text in events(i, back, lang))]
    c = _chosen(i, back)
    if sure:
        out += ["", t("h_cause_sure"), i["cause"].get("text", "") or (words(c["change"], lang) if c else t("blank"))]
        if c:
            out += [t("fits"), *(item(r) for r in reasons(c, lang))]
    elif c:
        out += ["", t("h_cause_guess"), t("maybe", what=words(c["change"], lang), at=clock(c["change"]["at"], lang)), t("because"), *(item(r) for r in reasons(c, lang))]
        if doubts(c, lang):
            out += [t("against"), *(item(r) for r in doubts(c, lang))]
        others = [x for x in back["candidates"] if x is not c and x["level"] != "weak"][:3]
        if others:
            out += [t("others"), *(item(words(x["change"], lang), x["change"]["at"]) for x in others)]
    else:
        out += ["", t("h_cause"), t("nothing", n=back["looked_at"])]
    done = [item(a["note"] or say(lang, "act." + a["code"]), a["at"], False) for a in i["acts"]]
    out += ["", t("h_done"), *([f["fix"]] if f.get("fix") else []), *(done or ([] if f.get("fix") else [t("blank")]))]
    if back["similar"]:
        out += ["", t("h_similar")]
        for s in back["similar"]:
            p = s["case"]
            out.append(item(t("case", what=_what(p["members"][0], lang), span=span((p["end"] or p["start"]) - p["start"], lang), cause=p["cause"].get("text", ""), fix=p["facts"].get("fix", "") or say(lang, "inc.no_record")), p["start"], False))
    out += ["", t("h_prevent"), f.get("prevent") or t("blank")]
    return "\n".join(out)


def notice(i: dict, back: dict, lang: str = "en") -> str:
    """Outside, only what the users need: since when, what does not work, when the next word comes. Causes only when confirmed, in plain words."""
    f, system = i["facts"], back["chain"][0]["name"]
    t = lambda key, **p: say(lang, f"rep.{key}", **p)          # noqa: E731
    how = f"{'over' if i['end'] else 'open'}_{'slow' if all(x['status'] == 'slow' for x in i['members']) else 'down'}"
    out = [t("title_over" if i["end"] else "title_open", name=system), "", t(how, name=system)]
    out += ["", t("h_when"), t("about", period=period(i, lang, False)) if i["end"] else t("since", start=clock(i["start"], lang, False, True)), "", t("h_effect"), f.get("affect") or t("blank"), "", t("h_cause")]
    out.append(t("blank") if i["cause"].get("confirmed") else t("looking_over") if i["end"] else t("looking"))
    if not i["end"]:
        out += ["", t("h_next"), f.get("next") or t("blank")]
    out += ["", t("h_contact"), f.get("contact") or t("blank")]
    return "\n".join(out)


def draft(kind: str, i: dict, back: dict, lang: str = "en") -> str:
    return {"inner": inner, "notice": notice}[kind](i, back, lang)


# a heading is a short line after an empty one, with the text right under it
_HEAD = re.compile(r"(?m)(?:\A|(?<=\n\n))(?![-•・])([^\n]{2,70})(?<![.:。：])(?=\n[^\n])")


def headings(text: str) -> list[str]:
    return [m[1].strip() for m in _HEAD.finditer(text)]


# somebody is sure about the cause; and the words that take the certainty back
_FIRM = {"en": re.compile(r"(?i)\b(?:cause|reason) (?:of [^.\n]{1,60} |for [^.\n]{1,60} )?(?:is|was|were|turned out to be)\b|\b(?:is|was|were) (?:\w+ ){0,2}(?:root |real |actual )?cause\b|\bcaused (?:by|the|it|this)\b|\b(?:is|was|were) (?:due to|down to|the result of|because of|the fault of)\b"),
         "ja": re.compile(r"原因は[^。\n]{0,80}(?:です|でした|だった|である|と判明|と断定|と特定)|(?:が|の)(?:原因です|原因でした|せいです|せいでした)|によるものです|によるものでした"),
         "zh": re.compile(r"原因(?:就)?是|是[^。\n]{0,30}(?:原因|造成的|引起的|导致的)|由[^。\n]{0,40}(?:造成|引起|导致)|已(?:确认|查明|断定)")}
_SOFT = {"en": re.compile(r"(?i)\b(?:may|might|could|perhaps|maybe|possibl[ey]|probabl[ey]|likely|guess(?:ed)?|suspect(?:ed|s)?|seems?|appears?|looks like|think|believe|unknown|unclear|investigat\w+)\b|\blook(?:ing|ed)? into\b|\bnot (?:yet )?(?:been )?(?:known|clear|confirmed|found|checked|(?:the |a )?(?:\w+ )?cause)\b"),
         "ja": re.compile(r"推測|可能性|と見て|と考え|おそれ|思われ|調査中|かもしれ"),
         "zh": re.compile(r"推测|可能|或许|也许|怀疑|尚未|未确认|调查中|不明")}
_JARGON = {"en": re.compile(r"(?i)\b(?:databases?|DB|servers?|API|deploy(?:ed|ment|s)?|releases?d?|rolled back|roll-?back|ports?|certificates?|SSL|TLS|disks?|log files?|logs|settings? files?|config(?:uration)?|reboot(?:ed)?|restart(?:ed)?|HTTPS?|50\d|error codes?|batch jobs?|DNS|firewalls?|routers?)\b"),
           "ja": re.compile(r"データベース|\bDB\b|サーバー|\bAPI\b|デプロイ|リリース|ポート|証明書|\bSSL\b|\bTLS\b|ディスク|\bログ\b|設定ファイル|再起動|\bHTTP\b|\b50\d\b|エラーコード|バッチ", re.A),
           "zh": re.compile(r"数据库|\bDB\b|服务器|\bAPI\b|部署|发布版本|端口|证书|\bSSL\b|\bTLS\b|磁盘|日志|设置文件|重启|\bHTTP\b|\b50\d\b|错误代码|批处理", re.A)}
_PLACE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b|localhost|https?://\S+|[A-Za-z]:\\\S+|\\\\[\w.-]+\\\S*|(?<![\w/])/(?:var|etc|home|usr|opt|srv)/\S+", re.A)


def firm(text: str, lang: str = "en") -> list[str]:
    """The sentences that are certain about a cause."""
    return [s.strip() for s in re.split(r"(?<=。)|(?<=[.!?])\s|\n", text) if _FIRM[lang].search(s) and not _SOFT[lang].search(s)]


def check(kind: str, text: str, i: dict, back: dict, lang: str = "en") -> list[dict]:
    """What a person should look at before the text goes out."""
    out, blank = [], say(lang, "rep.blank")
    if text.count(blank):
        out.append({"code": "blank", "n": text.count(blank)})
    if not i["cause"].get("confirmed"):
        ours = text
        for s in back["similar"]:          # what somebody has confirmed about an earlier outage may stand there
            ours = ours.replace(s["case"]["cause"].get("text") or "\0", "")
        out += [{"code": "firm", "text": s[:80]} for s in firm(ours, lang)]
    if kind == "notice":
        out += [{"code": "place", "text": m[:80]} for m in dict.fromkeys(_PLACE.findall(text))]
        hidden = [x["name"] for x in i["members"] if x["mid"] != back["chain"][0]["mid"]] + [c["change"]["params"]["key"] for c in back["candidates"] if c["change"]["params"].get("key")] + [x["text"] for x in i["members"] if len(x["text"]) > 5]
        out += [{"code": "inside", "text": h[:80]} for h in dict.fromkeys(hidden) if h and h.lower() in text.lower()]
        out += [{"code": "jargon", "text": w} for w in {m.lower(): m for m in _JARGON[lang].findall(text)}.values()]
    new = [n["number"] for n in verify.check_numbers(text, [draft(kind, i, back, lang), json.dumps(i["facts"], ensure_ascii=False)])]
    if new:
        out.append({"code": "numbers", "text": say(lang, "common.comma").join(new[:8])})
    return out


def title(kind: str, lang: str = "en") -> str:
    return say(lang, f"rep.title_{kind}")


def word(kind: str, text: str, i: dict, back: dict, lang: str = "en") -> bytes:
    t = lambda key, **p: say(lang, f"rep.{key}", **p)          # noqa: E731
    writer, today = i["facts"].get("writer") or "", dt.date.today()
    w = Word(FACE[lang], title(kind, lang), writer)
    w.heading(title(kind, lang), 0)
    if kind == "inner":
        w.paragraph(t("made", day=f"{today.day} {_MONTHS[today.month - 1]} {today.year}" if lang == "en" else f"{today:%Y年%m月%d日}") + (t("by", name=writer) if writer else ""))
    if i["sample"] or i.get("demo"):
        w.paragraph(t("sample"))
    heads = set(headings(text))
    for line in text.split("\n"):
        if line.strip() in heads:
            w.heading(line.strip().lstrip("■ "), 1)
        elif line.strip():
            w.paragraph(line)
    if kind == "inner" and back["candidates"]:
        w.page_break()
        w.heading(t("appendix"), 1)
        w.paragraph(t("appendix_note"))
        w.table([t(k) for k in ("col_at", "col_target", "col_change", "col_points", "col_why")], [[clock(c["change"]["at"], lang), c["change"]["target"], words(c["change"], lang), f"{c['points']:.1f}", "\n".join(f"{x['points']:+.1f} {reason(x, c, lang)}" for x in c["why"])] for c in back["candidates"][:25]], [2.6, 2.4, 4.6, 1.3, 6.3])
    return w.save()


def look(desk: Desk, iid: int) -> tuple[dict, dict]:
    i = desk.incident(iid)
    demo = {m["id"] for m in desk.monitors() if m["demo"]}
    i["demo"] = any(x["mid"] in demo for x in i["members"])
    return i, desk.look_back(iid, words)
