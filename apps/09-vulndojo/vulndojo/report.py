"""The report in Japanese: a summary for the management, the list by urgency, each weak point with its proof and its repair, and – just as
important – what was taken off the list and why. All numbers are counted here."""
from __future__ import annotations

import datetime as dt

from ai_core.wordfile import Word

from . import __version__
from .kinds import VECTORS
from .words import say

FACE = "Yu Gothic"
WHEN = {"now": "今すぐ", "month": "今月中", "later": "次の改修で", "done": "直した（再試験済み）"}


def title(g: dict) -> str:
    return say(f"kind.{g['kind']}") if g["kind"] != "other" else g["name"]


def merged(d: dict) -> list[dict]:
    """The weak points for the report. Several alerts of one kind (four missing headers) are one thing to repair."""
    out: dict[tuple, dict] = {}
    for g in d["findings"]:
        if g["final"] not in ("sure", "likely"):
            continue
        k = (g["kind"], g["name"] if g["kind"] == "other" else "")
        m = out.setdefault(k, {"kind": g["kind"], "title": title(g), "rank": g["rank"], "final": g["final"], "names": [], "places": [], "count": 0, "lesson": g["lesson"], "notes": []})
        if g["rank"]["score"] > m["rank"]["score"]:
            m["rank"], m["final"] = g["rank"], g["final"]
        if g["name"] and g["name"] not in m["names"]:
            m["names"].append(g["name"])
        m["count"] += g["count"]
        m["places"] += g["places"]
        m["notes"] += [g["note"]] if g["note"] else []
    order = list(WHEN)
    return sorted(out.values(), key=lambda m: (order.index(m["rank"]["when"]) if m["rank"]["when"] in order else 9, -m["rank"]["score"]))


def draft(d: dict) -> str:
    """The summary, put together from the counted facts. A person may change it, and a model may smooth it."""
    c, m = d["counts"], merged(d)
    urgent = [x for x in m if x["rank"]["when"] == "now"]
    month = [x for x in m if x["rank"]["when"] == "month"]
    lines = ["■ 結論"]
    if urgent:
        lines.append(f"今すぐ直す弱点が{len(urgent)}つあります。" + "、".join(f"「{x['title']}」" for x in urgent[:6]) + "です。")
        lines.append(say(f"harm.{urgent[0]['kind']}"))
    elif m:
        lines.append(f"今すぐ直す弱点は見つかりませんでした。直したほうがよい点が{len([x for x in m if x['rank']['when'] != 'done'])}つあります。")
    else:
        lines.append("調べた範囲では、直すべき弱点は見つかりませんでした。弱点がないという意味ではありません。")
    if month:
        lines.append(f"今月中に直す弱点は{len(month)}つです。" + "、".join(f"「{x['title']}」" for x in month[:6]) + "です。")
    done = [x for x in m if x["rank"]["when"] == "done"]
    if done:
        lines.append(f"{len(done)}つは直し、同じ攻撃が通らないことを確かめました。")
    lines += ["", "■ 検査ツールの警報を、読み直した結果", f"ツールの警報は{c['alerts']}種類、{c['places']}か所でした。応答を1つずつ読み直し、{c['false_places']}か所を誤報として外しました。外した理由は、この報告書の後半に書いています。"]
    if c["unsure"]:
        lines.append(f"記録だけでは決められないものが{c['unsure']}件あり、人の確認が必要です。")
    if c["own"]:
        lines.append(f"ツールが見つけられず、別の確認で見つけた弱点が{c['own']}つあります。")
    blind = [x for x in m if x["lesson"] and x["lesson"]["sight"] == "blind" and x["rank"]["when"] != "done"]
    if blind:
        lines.append("「" + "」「".join(x["title"] for x in blind) + "」は、攻撃されてもログの見張りが気づきませんでした。気づけない弱点なので、順番を上げています。")
    return "\n".join([*lines, "", "■ お願いしたいこと", "・上から順に、直す担当者と期限を決めてください。", "・直したあとに、同じ確認をもう一度行ってください。"])


def word(d: dict, company: dict) -> bytes:
    w, m = Word(FACE, f"脆弱性診断書 {d['name']}", company["tester"] or "VulnDojo"), merged(d)
    fiction = d["source"].startswith("sample")
    w.heading("脆弱性診断書", 0)
    w.table([], [["対象", d["name"] + ("（架空データ）" if d["source"] == "sample_shop" else "（練習用に公開されているアプリ）" if fiction or d["source"] == "lab" else "")], ["調べた場所", "\n".join(d["about"]["sites"][:10])], ["お客様", company["company"] or "（未記入）"], ["診断した人", company["tester"] or "（未記入）"], ["診断した期間", company["period"] or d["about"]["at"][:10]],
                 ["使った道具", f"ZAP {d['about']['version']}、VulnDojo {__version__}"], ["作成日", dt.date.today().isoformat()]], [4, 13])
    w.heading("1. まとめ")
    for line in (d["summary"] or draft(d)).split("\n"):
        w.heading(line[1:].strip(), 2) if line.startswith("■") else w.paragraph(line) if line.strip() else None
    w.heading("2. 弱点の一覧")
    if m:
        w.table(["順番", "弱点", "点数", "確かさ", "か所"], [[WHEN.get(x["rank"]["when"], ""), x["title"], f"{x['rank']['score']:.1f}", say(f"verdict.{x['final']}"), str(x["count"])] for x in m], [3.4, 7, 1.8, 3, 1.8])
    else:
        w.paragraph("直すべき弱点は見つかりませんでした。")
    w.paragraph("点数は、種類ごとの CVSS v3.1 基本値に、確かさ（確かめた 1.0、たぶん本物 0.9）を掛け、見張りが気づけなかったものに 1.0 を足した値です。7以上を「今すぐ」、4以上を「今月中」としています。お使いの状況に合わせて、順番を見直してください。")
    w.heading("3. 弱点の説明と直し方")
    for n, x in enumerate(m, 1):
        w.heading(f"3-{n}. {x['title']}（{WHEN.get(x['rank']['when'], '')}）", 2)
        p = x["places"][0]
        rows = [["何が起きるか", say(f"harm.{x['kind']}")], ["証拠", f"{p['method']} {p['uri'][:300]}\n{say('reason.' + p['reason'], **p['params'])}\n「{p['quote'][:300]}」"], ["直し方", say(f"repair.{x['kind']}")], ["点数の内訳", f"基本値 {x['rank']['base']}（{VECTORS.get(x['kind'], 'ZAP の危険度から')}）× {x['rank']['share']}" + (f" ＋ {x['rank']['blind']}" if x["rank"]["blind"] else "")]]
        if x["count"] > 1:
            rows.insert(2, ["ほかの場所", "\n".join(f"{q['method']} {q['uri'][:160]}" for q in x["places"][1:9]) + (f"\nほか {x['count'] - 9}か所" if x["count"] > 9 else "")])
        if x["names"]:
            rows.append(["ツールの警報名", "、".join(x["names"][:8])])
        if x["lesson"]:
            rows.append(["見張り（ログ）で気づけたか", say(f"sight.{x['lesson']['sight'] or 'wait'}")])
            rows.append(["直したあとの再試験", "同じ攻撃が通らないことを確かめました。" if x["lesson"]["repaired"] else "まだです。"])
        if x["notes"]:
            rows.append(["診断した人のメモ", "\n".join(x["notes"])])
        w.table([], rows, [4, 13])
    unsure = [g for g in d["findings"] if g["final"] == "unsure"]
    w.heading("4. 人の確認が必要なもの")
    if unsure:
        w.table(["警報", "場所", "決められない理由"], [[title(g) if g["kind"] != "other" else g["name"], "\n".join(f"{p['method']} {p['uri'][:120]}" for p in g["places"][:4]), say(f"reason.{g['places'][0]['reason']}", **g["places"][0]["params"])] for g in unsure], [4.5, 6, 6.5])
    else:
        w.paragraph("ありません。")
    wrong = [g for g in d["findings"] if g["final"] == "false"]
    w.heading("5. 誤報として外したもの")
    if wrong:
        w.table(["警報", "か所", "外した理由"], [[g["name"], str(g["count"]), "人の判断：" + (g["note"] or "理由の記入なし") if g["said"] else "\n".join(dict.fromkeys(say(f"reason.{p['reason']}", **p["params"]) for p in g["places"]))[:500]] for g in wrong], [6, 1.6, 9.4])
    else:
        w.paragraph("ありません。")
    w.heading("6. この診断で分からないこと")
    for line in ("ツールが見に行かなかったページと、ログインしたあとのページの弱点は、分かりません。", "業務の決まりに反する使い方（ほかの人の注文が見える、など）は、ツールでは見つけにくい弱点です。", "この診断書は、調べた日の状態を示すものです。弱点がないことを保証するものではありません。", "誤報の判断は、記録された応答だけを読んで行いました。迷うものは「人の確認が必要なもの」に残しています。"):
        w.paragraph("・" + line)
    return w.save()
