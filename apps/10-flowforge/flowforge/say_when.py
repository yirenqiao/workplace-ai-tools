"""「毎週月曜の8時半に」 / 每月最后一天18点 / every Friday at 5pm -> a time. By rules, not by the model: a wrong hour would go unnoticed for weeks."""
from __future__ import annotations

import re
import unicodedata

_KANJI = {c: n for n, c in enumerate("〇一二三四五六七八九")} | {"两": 2}
_JA, _ZH = "日月火水木金土", "日一二三四五六"
_EN = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
_DAY_EN = r"(?:sun|mon|tues?|wednes|wed|thurs?|fri|satur|sat)(?:day)?s?"
_LATE = re.compile(r"(?i)夕方?|午後|夜|晩|下午|晚上?|傍晚|p\.?m|evening|afternoon|night")
_EARLY = re.compile(r"(?i)a\.?m|朝|午前|早上|上午|早晨|凌晨|深夜|未明|morning")


def _number(text: str) -> int:
    if text.isdigit():
        return int(text)
    tens, ten, ones = text.partition("十")
    return (_KANJI.get(tens, 1) * 10 if ten else 0) + (_KANJI.get(ones or (tens if not ten else ""), 0))


_CLOCK = re.compile(r"""(?ix)
    (?P<part>朝|午前|夕方?|午後|夜|晩|昼|早上|上午|早晨|下午|晚上?|傍晚|中午|凌晨|深夜)?の?\s*
    (?: (?P<h>\d{1,2}|[一二三四五六七八九两]?十?[一二三四五六七八九两]|十) \s* (?:時(?!間)|点|點) (?:\s*(?P<half>半)|\s*(?P<m>\d{1,2})\s*分?|(?P<quarter>一刻))?
      | (?P<h2>\d{1,2}) : (?P<m2>\d{2}) \s* (?P<ap>[ap]\.?m\b\.?)?
      | (?<![\w.]) (?P<h3>\d{1,2}) \s* (?P<ap3>[ap]\.?m\b\.?)
      | \bat\s+(?P<h4>\d{1,2})(?!\d|\s*(?:files?|rows?|%|:|[ap]\.?m\b)) (?:\s*(?P<oc>o'?clock))? (?P<tail>\s+in\s+the\s+(?:morning|afternoon|evening))?
      | (?P<noon>\bnoon\b|正午) )""")


def clock_in(text: str) -> str | None:
    m = _CLOCK.search(text)
    if not m:
        return None
    if m["noon"]:
        return "12:00"
    h = _number(next(x for x in (m["h"], m["h2"], m["h3"], m["h4"]) if x))
    minute = 30 if m["half"] else 15 if m["quarter"] else int(m["m"] or m["m2"] or 0)
    hint = " ".join(x for x in (m["part"], m["ap"], m["ap3"], m["tail"]) if x)
    if _LATE.search(hint) and h < 12 or m["part"] == "中午" and h < 6:
        h += 12
    if _EARLY.search(hint) and h == 12:
        h = 0
    return f"{h:02d}:{minute:02d}" if h < 24 and minute < 60 else None


def _days(text: str, letters: str) -> list[int]:
    return sorted({letters.index(c) if c in letters else 0 for c in text if c in letters or c == "天"})


def when(text: str) -> dict | None:
    """The form that ``cron.build`` takes, {"every": "none"} for "only when I press it", or None: nothing was said about it."""
    text = unicodedata.normalize("NFKC", text)
    if re.search(r"(?i)隔週|隔日|一日おき|隔周|每隔|每两周|every (?:other|second|two|2) ", text):
        return None          # cannot be written as a plan of this kind: left to the person
    found: list[tuple[int, int, dict]] = []

    def see(pattern: str, make) -> None:
        m = re.search(pattern, text, re.I)
        if m:
            got = make(m)
            if got:
                found.append((m.start(), m.end(), got))
    many = r"(?:曜日?)?(?:\s*(?:[・、,と/]|および)\s*[日月火水木金土](?=曜|[・、,と/の]|に|\s|$)(?:曜日?)?)*"
    see(rf"毎週\s*の?([日月火水木金土]{many})", lambda m: {"every": "week", "days": _days(re.sub("曜日?", "", m[1]), _JA)})
    see(rf"(?<![0-9年月])([月火水木金土日]曜日?(?:\s*[・、,と]\s*[日月火水木金土]曜日?)*)(?:ごとに|の(?=[朝夕夜午昼\d])|は?毎週)", lambda m: {"every": "week", "days": _days(re.sub("曜日?", "", m[1]), _JA)})
    see(r"每(?:个|逢)?(?:周|星期|礼拜)\s*([一二三四五六日天](?:\s*(?:[、,和/到]|以及)?\s*(?:周|星期)?[一二三四五六日天])*)", lambda m: {"every": "weekday"} if re.fullmatch(r"一\s*到\s*(?:周|星期)?五", m[1]) else {"every": "week", "days": _days(m[1], _ZH)})
    see(rf"\b(?:every|each|on)\s+({_DAY_EN}(?:\s*(?:,|and|&|,\s*and)\s*{_DAY_EN})*)\b", lambda m: {"every": "week", "days": sorted({_EN.index(d[:3].lower()) for d in re.findall(_DAY_EN, m[1], re.I)})} if m[0].lower()[0] == "e" or re.search(r"(?i)days\b", m[1]) else None)
    see(rf"\b({_DAY_EN}(?:\s*(?:,|and|&|,\s*and)\s*{_DAY_EN})*)\s*(?:(?:mornings|afternoons|evenings|nights)\b|(?:at\s)?[^.\n]{{0,20}}(?:every week|weekly))|\b({_DAY_EN}(?:\s*(?:,|and|&|,\s*and)\s*{_DAY_EN})+)\s+at\b", lambda m: {"every": "week", "days": sorted({_EN.index(d[:3].lower()) for d in re.findall(_DAY_EN, m[1] or m[2], re.I)})})
    see(r"平日|月曜?(?:日)?(?:から|\s*[~〜～-]\s*)金曜?(?:日)?|工作日|周一至周五|周一到周五|\b(?:every |each |on )?weekdays?\b|monday (?:to|through) friday", lambda m: {"every": "weekday"})
    see(r"毎月末|毎月の?末日|月末(?=の?\s*(?:[朝夕夜午昼]|\d|に|ごと|、))|毎月(?:の)?(?:最終日|最後の日|月末)|每(?:个)?月(?:的)?(?:最后一天|月底|月末|底)|月底(?=\s*[早上下午晚]|\s*\d)|\blast day of (?:the|every|each) month|\b(?:every|each) month[- ]end|\bend of (?:every|each) month", lambda m: {"every": "month_end"})
    see(r"毎月(?:の)?\s*(\d{1,2})\s*日|每(?:个)?月(?:的)?\s*(\d{1,2})\s*[日号號]|\b(\d{1,2})(?:st|nd|rd|th)(?:\s+day)?\s+of\s+(?:every|each|the)\s+month|(?:every|each) month on (?:the|day) (\d{1,2})", lambda m: {"every": "month", "day": int(next(x for x in m.groups() if x))} if 1 <= int(next(x for x in m.groups() if x)) <= 31 else None)
    see(r"毎日|毎朝|毎晩|毎夕|日次で|每天|每日|每晚|每早|天天|\b(?:every|each) (?:day|morning|evening|night)\b|\bdaily\b(?! (?:\w+ )?(?:files?|reports?|sheets?|tables?|logs?|sales))", lambda m: {"every": "day"})
    if not found:
        return {"every": "none"} if re.search(r"(?i)手で動か|手動で|自分で押|ボタンを押したとき|必要なとき(?:に|だけ)|手动(?:运行|执行|启动)|我自己(?:点|按|运行)|by hand only|only when i (?:press|start|run)|run it myself|manually", text) else None
    found.sort(key=lambda f: ({"month_end": 0, "month": 0, "week": 0, "weekday": 0, "day": 1}[f[2]["every"]], f[0]))
    start, end, got = found[0]
    about = text[max(0, start - 1):end]
    time = clock_in(text[end:end + 26]) or clock_in(text[max(0, start - 24):start]) or clock_in(text)
    return got | {"time": time or ("18:00" if re.search(r"(?i)毎晩|毎夕|每晚|evening|night", about) else "09:00"), "said": bool(time)}
