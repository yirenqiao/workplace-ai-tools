"""The outage report for colleagues and the notice for the users, both written from the same facts. No AI is needed.

A cause that nobody has confirmed is called a guess, with its reasons. The checks at the end look for what must not leave the house.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

from ai_core import verify
from ai_core.wordfile import Word

from .desk import Desk, say

KINDS = ("inner", "notice")
TITLE = {"inner": "障害報告書", "notice": "お客様へのお知らせ"}
BLANK = "（書いてください）"
_LOCALES = Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=1)
def _texts() -> dict:
    return json.loads((_LOCALES / "ja.json").read_text(encoding="utf-8"))


def ja(key: str, /, **params) -> str:
    text = _texts().get(key, key)
    for k, v in params.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def clock(at: float, seconds: bool = True) -> str:
    d = dt.datetime.fromtimestamp(at)
    return f"{d.month}月{d.day}日 {d:%H:%M:%S}" if seconds else f"{d.month}月{d.day}日 {d:%H:%M}"


def span(seconds: float) -> str:
    seconds = max(0, round(seconds))
    if seconds < 90:
        return f"{seconds}秒"
    m = round(seconds / 60)
    return f"{m}分" if m < 90 else f"{m // 60}時間{m % 60}分" if m % 60 else f"{m // 60}時間"


def words(c: dict) -> str:
    """A change as a Japanese sentence. The page does the same in its own language."""
    if c["code"]:
        p = dict(c["params"])
        code = c["code"]
        if code == "setting":
            code = "setting_new" if p.get("from") is None else "setting_gone" if p.get("to") is None else code
        if isinstance(p.get("until"), (int, float)):
            p["until"] = clock(p["until"])
        if "symptom" in p:
            p["symptom"] = ja(f"symptom.{p['symptom']}")
        if isinstance(p.get("percent"), float):
            p["percent"] = f"{p['percent']:g}"
        return ja(f"chg.{code}", **p)
    return say(c["text"])


def reason(w: dict, c: dict) -> str:
    p = dict(w["params"])
    if "kind" in p:
        p["kind"] = ja(f"kind.{p['kind']}")
    if "symptom" in p:
        p["symptom"] = ja(f"symptom.{p['symptom']}")
    if "topic" in p:
        p["topic"] = ja(f"topic.{p['topic']}")
    if "words" in p:
        p["words"] = "、".join(p["words"])
    if "minutes" in p:
        p["ago"] = span(abs(c["minutes"]) * 60 if w["code"] in ("near", "before") else max(1, abs(p["minutes"]) * 60))
    if "target" in p:
        p["target"] = say(c["change"]["target"]) or "―"
    if w["code"] == "near" and abs(c["minutes"]) < .02:
        return ja("why.near_now")
    if "at" in p:
        p["at"] = clock(dt.datetime.fromisoformat(p["at"]).timestamp())
    return ja(f"why.{w['code']}", **p)


SHOWN = 0.5          # reasons that weigh less than this are not worth a line


def reasons(c: dict) -> list[str]:
    return [reason(w, c) for w in c["why"] if w["points"] >= SHOWN and w["code"] != "fit_weak"]


def doubts(c: dict) -> list[str]:
    return [reason(w, c) for w in c["why"] if w["points"] <= -SHOWN]


def effect(x: dict) -> str:
    return ja(f"effect.{x['symptom']}", name=say(x["name"]))


def events(i: dict, back: dict) -> list[tuple[float, str]]:
    """Everything with a time, in order: changes, stops, what people did, the return."""
    rows = [(c["change"]["at"], f"［変化］{say(c['change']['target'])}{'：' if c['change']['target'] else ''}{words(c['change'])}") for c in back["candidates"] if c["level"] != "weak" or c["minutes"] < 60]
    rows += [(r["at"], f"［変化］{say(r['target'])}{'：' if r['target'] else ''}{words(r)}") for r in back["after"]]
    for x in i["members"]:
        rows.append((x["start"], effect(x) + (f"（{say(x['text'])}）" if x["text"] else "")))
        if x["end"]:
            rows.append((x["end"], f"{say(x['name'])}が元に戻った"))
    if not i["sample"]:
        rows.append((i["told"], "PulseWatch AI が知らせた"))
    rows += [(a["at"], f"［対応］{a['note'] or ja('act.' + a['code'])}") for a in i["acts"]]
    return sorted(rows, key=lambda r: r[0])


def _chosen(i: dict, back: dict) -> dict | None:
    c = next((c for c in back["candidates"] if c["id"] == i["cause"].get("id")), None)
    return c or (back["candidates"][0] if back["found"] and not i["cause"].get("confirmed") else None)


def inner(i: dict, back: dict) -> str:
    f, first, sure = i["facts"], back["root"], i["cause"].get("confirmed")
    names = "、".join(say(x["name"]) for x in i["members"])
    out = ["■ 概要"]
    out.append(f"{clock(i['start'])} から {clock(i['end'])} まで（{span(i['end'] - i['start'])}）、障害がありました。" if i["end"] else f"{clock(i['start'])} から障害が続いています。まだ復旧していません。")
    out.append(f"症状：{effect(first)}。")
    if len(i["members"]) > 1:
        out.append(f"影響を受けたもの：{names}")
    if len(back["chain"]) > 1:
        out.append(f"最初に止まったのは{say(first['name'])}で、{say(back['chain'][0]['name'])}はこれを使っています。")
    if not i["sample"]:
        out.append(f"最初の失敗から {span(i['told'] - i['start'])}後に、PulseWatch AI が知らせました。" + (f"利用者からの最初の連絡：{f['noticed']}" if f.get("noticed") else ""))
    out += ["", "■ 影響", f.get("affect") or f"影響の範囲：{BLANK}"]
    if f.get("people"):
        out.append(f"影響した人数・件数：{f['people']}")
    out += ["", "■ 経過", *(f"・{clock(t)}　{text}" for t, text in events(i, back))]
    c = _chosen(i, back)
    if sure:
        out += ["", "■ 原因（人が確認済み）", say(i["cause"].get("text", "")) or (words(c["change"]) if c else BLANK)]
        if c:
            out += ["止まる前の変化との関係：", *(f"・{r}" for r in reasons(c))]
    elif c:
        out += ["", "■ 原因（推測。まだ確認していません）", f"「{words(c['change'])}」（{clock(c['change']['at'])}）が原因だった可能性があります。", "そう考えた根拠：", *(f"・{r}" for r in reasons(c))]
        if doubts(c):
            out += ["合わない点：", *(f"・{r}" for r in doubts(c))]
        others = [x for x in back["candidates"] if x is not c and x["level"] != "weak"][:3]
        if others:
            out += ["ほかの候補：", *(f"・{words(x['change'])}（{clock(x['change']['at'])}）" for x in others)]
    else:
        out += ["", "■ 原因", "見つかりませんでした。", f"止まる前の7日間の変化{back['looked_at']}件を調べましたが、原因と考えられるものはありませんでした。機器の故障や、少しずつ進む不具合、記録されていない変更の可能性があります。"]
    done = [f"・{clock(a['at'], False)}　{a['note'] or ja('act.' + a['code'])}" for a in i["acts"]]
    out += ["", "■ 対応", *([say(f["fix"])] if f.get("fix") else []), *(done or ([] if f.get("fix") else [BLANK]))]
    if back["similar"]:
        out += ["", "■ 過去の似た障害"]
        for s in back["similar"]:
            p = s["case"]
            out.append(f"・{clock(p['start'], False)}　{effect(p['members'][0])}（{span((p['end'] or p['start']) - p['start'])}）。原因：{say(p['cause'].get('text', ''))}　当時の対応：{say(p['facts'].get('fix', '')) or '記録なし'}")
    out += ["", "■ 再発防止", say(f.get("prevent", "")) or BLANK]
    return "\n".join(out)


def notice(i: dict, back: dict) -> str:
    """Outside, only what the users need: since when, what does not work, when the next word comes. Causes only when confirmed, in plain words."""
    f, face = i["facts"], i["members"][0]
    system = next((say(x["name"]) for x in back["chain"]), say(face["name"]))
    slow = all(x["status"] == "slow" for x in i["members"])
    state = "つながりにくく" if slow else "ご利用いただけなく"
    out = [f"【{'復旧' if i['end'] else '障害'}のお知らせ】{system}", ""]
    out.append(f"いつも{system}をご利用いただき、ありがとうございます。")
    if i["end"]:
        out.append(f"下記の時間、{system}が{state}なっていました。現在は復旧しています。ご迷惑をおかけし、申し訳ございませんでした。")
    else:
        out.append(f"現在、{system}が{state}なっています。ご迷惑をおかけし、申し訳ございません。")
    out += ["", "■ 日時", f"{clock(i['start'], False)}ごろから" + (f" {clock(i['end'], False)}ごろまで" if i["end"] else "、現在も続いています"), "", "■ 影響", f.get("affect") or BLANK, "", "■ 原因"]
    out.append(BLANK if i["cause"].get("confirmed") else "調査中です。" if not i["end"] else "調査中です。分かりしだい、お知らせします。")
    if not i["end"]:
        out += ["", "■ 次のお知らせ", f.get("next") or BLANK]
    out += ["", "■ お問い合わせ", f.get("contact") or BLANK]
    return "\n".join(out)


def draft(kind: str, i: dict, back: dict) -> str:
    return {"inner": inner, "notice": notice}[kind](i, back)


_FIRM = re.compile(r"原因は[^。\n]{0,80}(?:です|でした|だった|である|と判明|と断定|と特定)|(?:が|の)(?:原因です|原因でした|せいです|せいでした)|によるものです|によるものでした")
_SOFT = re.compile(r"推測|可能性|と見て|と考え|おそれ|思われ|調査中|かもしれ")
_JARGON = re.compile(r"データベース|\bDB\b|サーバー|\bAPI\b|デプロイ|リリース|ポート|証明書|\bSSL\b|\bTLS\b|ディスク|\bログ\b|設定ファイル|再起動|\bHTTP\b|\b50\d\b|エラーコード|バッチ", re.A)
_PLACE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b|localhost|https?://\S+|[A-Za-z]:\\\S+|(?<![\w/])/(?:var|etc|home|usr|opt|srv)/\S+", re.A)


def check(kind: str, text: str, i: dict, back: dict) -> list[dict]:
    """What a person should look at before the text goes out."""
    out = []
    if text.count(BLANK):
        out.append({"code": "blank", "n": text.count(BLANK)})
    if not i["cause"].get("confirmed"):
        for s in re.split(r"(?<=。)|\n", text):
            if _FIRM.search(s) and not _SOFT.search(s):
                out.append({"code": "firm", "text": s.strip()[:80]})
    if kind == "notice":
        for m in dict.fromkeys(_PLACE.findall(text)):
            out.append({"code": "place", "text": m[:80]})
        hidden = [say(x["name"]) for x in i["members"] if x["mid"] != back["chain"][0]["mid"]] + [c["change"]["params"]["key"] for c in back["candidates"] if c["change"]["params"].get("key")]
        hidden += [say(x["text"]) for x in i["members"] if len(say(x["text"])) > 5]
        for h in dict.fromkeys(hidden):
            if h and h in text:
                out.append({"code": "inside", "text": h[:80]})
        for w in dict.fromkeys(_JARGON.findall(text)):
            out.append({"code": "jargon", "text": w})
    new = [n["number"] for n in verify.check_numbers(text, [draft(kind, i, back), json.dumps(i["facts"], ensure_ascii=False)])]
    if new:
        out.append({"code": "numbers", "text": "、".join(new[:8])})
    return out


def word(kind: str, text: str, i: dict, back: dict) -> bytes:
    w = Word("Yu Gothic", TITLE[kind], i["facts"].get("writer") or "")
    w.heading(TITLE[kind], 0)
    if kind == "inner":
        w.paragraph(f"作成：{dt.date.today():%Y年%m月%d日}" + (f"　{i['facts']['writer']}" if i["facts"].get("writer") else ""))
    if any(m for m in i["members"] if i["sample"] or i.get("demo")):
        w.paragraph("架空データ：実在の会社やシステムではありません。")
    for line in text.split("\n"):
        if line.startswith("■"):
            w.heading(line.lstrip("■ ").strip(), 1)
        elif line.strip():
            w.paragraph(line)
    if kind == "inner" and back["candidates"]:
        w.page_break()
        w.heading("付録：止まる前の7日間の変化", 1)
        w.paragraph("点は、原因らしさをプログラムが決まった規則で数えたものです。確率ではありません。")
        w.table(["日時", "対象", "変化", "点", "点の内訳"], [[clock(c["change"]["at"]), say(c["change"]["target"]), words(c["change"]), f"{c['points']:.1f}", "\n".join(f"{x['points']:+.1f} {reason(x, c)}" for x in c["why"])] for c in back["candidates"][:25]], [2.6, 2.4, 4.6, 1.2, 6.4])
    return w.save()


def look(desk: Desk, iid: int) -> tuple[dict, dict]:
    i = desk.incident(iid)
    demo = {m["id"] for m in desk.monitors() if m["demo"]}
    i["demo"] = any(x["mid"] in demo for x in i["members"])
    return i, desk.look_back(iid, words)
