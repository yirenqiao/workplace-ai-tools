"""Finds the period in a question: 「先月」「今年度の上期」「11月」「直近3か月」. Plain code: a model is bad at calendars.

Every result is a half-open range of days [start, end) and remembers the words that it came from.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from . import periods_en, words_en

_Z = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "半": 6}
_N = r"(\d{1,3}|[一二三四五六七八九十])"
_COMPARE = [("prev_year", r"(?:前年|去年|昨年|前の年|(?:1|一)年前)の?(?:同じ(?:月|時期|期間|頃|ころ)|同月|同期|同時期|上期|下期|今頃|今ごろ|\d{1,2}月)?(?:相?比[較较]?|対比|と(?:比|くら)|に(?:比|くら|対し)|より|との(?:差|比較|違い))|前年(?:同月|同期)|昨対|対前年|同比|去年同期|year[- ]over[- ]year|yoy|(?:compared to|than|vs\.?) last year"),
            ("previous", r"(?:前月|先月|前の月|先々月|前四半期|前の四半期|前の期間|前の年度|前期|前の期|先週|前週|前の週|昨日|前日)(?:相?比[較较]?|対比|と(?:比|くら)|に(?:比|くら|対し)|より|との(?:差|比較|違い))|前月(?!の)|対前月|环比|[与和跟]上个?月相?比较?|与上个月|month[- ]over[- ]month|mom|(?:compared to|than|vs\.?) (?:the )?(?:last|previous) month")]


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, 1)


def _month(y: int, m: int) -> tuple[date, date]:
    return date(y, m, 1), add_months(date(y, m, 1), 1)


def fiscal_year(today: date, first: int) -> int:
    return today.year if today.month >= first else today.year - 1


def _count(s: str) -> int:
    return int(s) if s.isdigit() else _Z[s]


def compare_in(question: str) -> tuple[str, str]:
    """("prev_year" | "previous" | "", the words)"""
    q = unicodedata.normalize("NFKC", question)
    for kind, pattern in periods_en.COMPARE if words_en.is_english(q) else _COMPARE:
        m = re.search(pattern, q, re.I)
        if m:
            return kind, m.group()
    return "", ""


def find(question: str, today: date, first: int = 4) -> dict | None:
    """{"start", "end", "words", "name"}; first = first month of the business year (April in most Japanese and many British companies)."""
    q = unicodedata.normalize("NFKC", question)
    kind, words = compare_in(q)
    if words:       # 「前年比」「去年の上期と比べて」 names what to compare with, not the period itself
        rest = q.replace(words, " " * len(words), 1)
        return find(rest, today, first)
    if words_en.is_english(q):
        return periods_en.find(q, today, first)

    def result(m, start: date, end: date) -> dict:
        return {"start": start.isoformat(), "end": end.isoformat(), "words": m.group().strip()}
    this = today.replace(day=1)
    fy = fiscal_year(today, first)

    m = re.search(r"(?<!\d)(\d{4})年度?\s*(?:と|、|および|か|から|~|〜|-|and|和)\s*(\d{4})年(度?)", q)
    if m and int(m[1]) < int(m[2]) <= int(m[1]) + 20:
        return result(m, date(int(m[1]), first if m[3] else 1, 1), date(int(m[2]) + 1, first if m[3] else 1, 1)) | {"several": "year"}
    m = re.search(r"(去年|昨年|昨年度|前年度)\s*(?:と|、)\s*(今年度?)", q)
    if m:
        start = date(fy - 1, first, 1) if m[2].endswith("度") else date(today.year - 1, 1, 1)
        return result(m, start, add_months(start, 24)) | {"several": "year"}
    m = re.search(r"(?<!\d)(\d{1,2})月\s*(?:と|、|和)\s*(\d{1,2})月", q)
    if m and int(m[2]) % 12 == (int(m[1]) + 1) % 12 and 1 <= int(m[1]) <= 12:       # only months that follow each other
        end = _year_of(int(m[2]), today)
        return result(m, add_months(date(end, int(m[2]), 1), -1), _month(end, int(m[2]))[1]) | {"several": "month"}
    m = re.search(r"(?:(\d{4})[年/-])?(\d{1,2})[月/](\d{1,2})日?\s*(?:から|~|〜|-|到|至|to)\s*(?:(\d{4})[年/-])?(?:(\d{1,2})[月/])?(\d{1,2})日?(?:まで)?", q)
    if m and int(m[2]) <= 12:
        y = int(m[1] or 0) or _year_of(int(m[2]), today)
        try:
            start = date(y, int(m[2]), int(m[3]))
            end = date(int(m[4] or 0) or y, int(m[5] or m[2]), int(m[6]))
            if end >= start:
                return result(m, start, end + timedelta(days=1))
        except ValueError:
            pass
    m = re.search(r"(?:(\d{4})年)?(\d{1,2})月(?:\d{1,2}日)?\s*(?:から|~|〜|以降|to)\s*(?:(先月|前月)|(今月|当月)|(昨日|今日|本日|今(?!年)|現在|いま))(?:まで)?|(?:(\d{4})年)?(\d{1,2})月以降", q)
    if m:
        month = int(m[2] or m[7])
        if 1 <= month <= 12:
            start = date(int(m[1] or m[6] or 0) or _year_of(month, today), month, 1)
            return result(m, start, this if m[3] else add_months(this, 1) if m[4] else today + timedelta(days=1))
    m = re.search(r"(?:(?:(\d{4})年|(去年|昨年)|今年)の?)?(\d{1,2})月?\s*(?:から|~|〜|-|到|至)\s*(?:(?:(\d{4})年|(今年))の?)?(\d{1,2})月(?:まで)?", q)
    if m and 1 <= int(m[3]) <= 12 and 1 <= int(m[6]) <= 12:
        first_month, last = int(m[3]), int(m[6])
        y1 = int(m[1]) if m[1] else today.year - 1 if m[2] else 0
        y2 = int(m[4]) if m[4] else today.year if m[5] else (y1 + (last < first_month)) if y1 else _year_of(last, today)
        y1 = y1 or (y2 if first_month <= last else y2 - 1)
        return result(m, date(y1, first_month, 1), _month(y2, last)[1])
    m = re.search(r"年初(?:から|以来)|今年に入って(?:から)?|年始から|今年初めから|year to date|ytd", q, re.I)
    if m:
        return result(m, date(today.year, 1, 1), today + timedelta(days=1))
    m = re.search(r"期首から|年度(?:初め|始め|はじめ)から|(?:今年度|今期)に入って(?:から)?", q)
    if m:
        return result(m, date(fy, first, 1), today + timedelta(days=1))
    m = re.search(r"(?:令和(\d{1,2}|元)年度?|(\d{4})年度|(今年度|本年度|今期|当期)|(昨年度|前年度|去年度|前期))(?:の)?(?:(上期|上半期|前半)|(下期|下半期|後半)|第?([1-4])(?:四半期|Q))?", q)
    if m and not (m[1] and "度" not in m.group() and re.search(r"令和\d{1,2}年\d{1,2}月", q)):
        y = (2018 + (1 if m[1] == "元" else int(m[1]))) if m[1] else int(m[2]) if m[2] else fy if m[3] else fy - 1
        start = date(y, first, 1)
        if m[1] and "度" not in m.group():
            start = date(y, 1, 1)
        return result(m, *_part(start, m[5], m[6], m[7]))
    m = re.search(r"(?:(\d{4})年の?)?(?:(上期|上半期)|(下期|下半期)|第?([1-4])(?:四半期|Q)|Q([1-4]))", q, re.I)
    if m:
        y = int(m[1]) if m[1] else fy
        start, end = _part(date(y, first, 1), m[2], m[3], m[4] or m[5])
        if not m[1] and start > today:
            start, end = add_months(start, -12), add_months(end, -12)
        return result(m, start, end)
    m = re.search(r"(?:(\d{4})年|令和(\d{1,2}|元)年|(今年|本年)|(去年|昨年)|(一昨年|おととし))の?(\d{1,2})月", q)
    if m and 1 <= int(m[6]) <= 12:
        y = int(m[1]) if m[1] else 2018 + (1 if m[2] == "元" else int(m[2])) if m[2] else today.year - (0 if m[3] else 1 if m[4] else 2)
        return result(m, *_month(y, int(m[6])))
    m = re.search(r"(?:直近|過去|ここ|最近|この|近)の?半(?:年|期)|半年(?:間|分)|过去半年|last half year", q, re.I)
    if m:
        return result(m, add_months(this, -5), add_months(this, 1))
    m = re.search(r"(?:(\d{1,2})月|(先月|前月)|(今月|当月))の?(上旬|中旬|下旬|前半|後半|月末|月初)", q)
    if m and (not m[1] or 1 <= int(m[1]) <= 12):
        start, end = _month(_year_of(int(m[1]), today), int(m[1])) if m[1] else (this, add_months(this, 1)) if m[3] else (add_months(this, -1), this)
        a, b = {"上旬": (0, 10), "中旬": (10, 20), "下旬": (20, 40), "前半": (0, 15), "後半": (15, 40), "月初": (0, 5), "月末": (20, 40)}[m[4]]
        return result(m, start + timedelta(days=a), min(end, start + timedelta(days=b)))
    m = re.search(r"(?<!\d)(\d{4})[/-](\d{1,2})(?![\d/-])", q)
    if m and 1 <= int(m[2]) <= 12:
        return result(m, *_month(int(m[1]), int(m[2])))
    m = re.search(rf"(?:直近|過去|ここ|最近|この|近|过去|last|past)\s*{_N}\s*(?:か月|ヶ月|カ月|ケ月|ヵ月|个月|months?)", q, re.I)
    if m:
        return result(m, add_months(this, -_count(m[1]) + 1), add_months(this, 1))
    m = re.search(rf"(?:直近|過去|ここ|最近|この|近|过去|last|past)\s*{_N}\s*(?:週間?|周|weeks?)", q, re.I)
    if m:
        return result(m, today - timedelta(days=7 * _count(m[1]) - 1), today + timedelta(days=1))
    m = re.search(rf"(?:直近|過去|ここ|最近|この|近|过去|last|past)\s*{_N}\s*(?:日間?|天|days?)", q, re.I)
    if m:
        return result(m, today - timedelta(days=_count(m[1]) - 1), today + timedelta(days=1))
    m = re.search(rf"(?:直近|過去|ここ|最近|この|近|过去|last|past)\s*{_N}\s*(?:年間?|years?)", q, re.I)
    if m:
        return result(m, add_months(this, -12 * _count(m[1]) + 1), add_months(this, 1))
    monday = today - timedelta(days=today.weekday())
    for pattern, start, end in (
            (r"先々月|上上个月", add_months(this, -2), add_months(this, -1)), (r"先月|前月の|上个?月|last month|previous month", add_months(this, -1), this),
            (r"今月|当月|本月|这个?月|this month", this, add_months(this, 1)), (r"先々週|上上周", monday - timedelta(days=14), monday - timedelta(days=7)), (r"先週|上个?周|last week", monday - timedelta(days=7), monday), (r"今週|本周|这周|this week", monday, monday + timedelta(days=7)),
            (r"一昨年|おととし|前年の前", date(today.year - 2, 1, 1), date(today.year - 1, 1, 1)), (r"去年|昨年|last year", date(today.year - 1, 1, 1), date(today.year, 1, 1)),
            (r"今年|本年|this year", date(today.year, 1, 1), date(today.year + 1, 1, 1)), (r"一昨日|おととい|前天", today - timedelta(days=2), today - timedelta(days=1)), (r"昨日|昨天|yesterday", today - timedelta(days=1), today), (r"今日|本日|今天|today", today, today + timedelta(days=1))):
        m = re.search(pattern, q, re.I)
        if m:
            return result(m, start, end)
    m = re.search(r"(?<!\d)(\d{4})年(?!\d)", q)
    if m:
        return result(m, date(int(m[1]), 1, 1), date(int(m[1]) + 1, 1, 1))
    m = re.search(r"(?<![\d/])(\d{1,2})[月/](\d{1,2})(?:日|(?![\d/]))", q)
    if m and 1 <= int(m[1]) <= 12:
        try:
            start = date(_year_of(int(m[1]), today), int(m[1]), int(m[2]))
            return result(m, start, start + timedelta(days=1))
        except ValueError:
            pass
    m = re.search(r"(?<![\d/])(\d{1,2})月(?!\d|別|ごと|毎)", q)
    if m and 1 <= int(m[1]) <= 12:
        return result(m, *_month(_year_of(int(m[1]), today), int(m[1])))
    return None


def _year_of(month: int, today: date) -> int:
    """「11月」 without a year is the latest November that has begun."""
    return today.year if month <= today.month else today.year - 1


def _part(start: date, first_half, second_half, quarter) -> tuple[date, date]:
    if first_half:
        return start, add_months(start, 6)
    if second_half:
        return add_months(start, 6), add_months(start, 12)
    if quarter:
        return add_months(start, 3 * int(quarter) - 3), add_months(start, 3 * int(quarter))
    return start, add_months(start, 12)


def shifted(period: dict, compare: str) -> dict:
    """The period to compare with: the same length just before, or the same days one year earlier."""
    start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
    if compare == "prev_year":
        return {"start": _year_back(start).isoformat(), "end": _year_back(end).isoformat()}
    if start.day == 1 and end.day == 1:
        months = (end.year - start.year) * 12 + end.month - start.month
        return {"start": add_months(start, -months).isoformat(), "end": start.isoformat()}
    if start.day == 1 and end <= add_months(start, 1):       # a month that is not over: the same days of the month before
        before = add_months(start, -1)
        return {"start": before.isoformat(), "end": min(before + (end - start), start).isoformat()}
    return {"start": (start - (end - start)).isoformat(), "end": start.isoformat()}


def _year_back(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:      # 29 February
        return date(d.year - 1, 3, 1)
