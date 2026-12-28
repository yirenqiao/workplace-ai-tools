"""Looks at the finished sheet the way the person who has to confirm it does, before it is handed to them.

The guide of the scheme names four points of view (SCS-410, chapter 4, table 3): 網羅性 complete, 正確性 exact, 適時性 in time,
一貫性 consistent. Everything here is plain code; every remark names the check it is about and the reason.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from . import draft
from .judge import YEAR, Material, norm
from .reading import days

VIEWS = ("complete", "exact", "timely", "consistent")
_EMPTY = re.compile(r"^(?:別途|適宜|検討中|確認中|調整中|未定|なし|特になし|不明|後日|同上|予定|対応済み?|実施済み?|OK|はい|あり|有|-|―|ー)[。.]?$", re.I)
_HOLE = re.compile(r"［[^］]*］|\[\s*(?:記入|要確認|TODO)[^\]]*\]|記入してください|〇〇|○○|xx+", re.I)
_VERSION = re.compile(r"([^\s「」（）()、。\n]{3,30}?(?:規程|規則|細則|方針|基準|手順書?|要領|マニュアル|ガイドライン|計画|台帳))\s*[（(]\s*((?:第)?\s*[\d.]+\s*版|Ver\.?\s*[\d.]+)\s*[）)]", re.I)
_PASSWORDLESS = ("4-1-5-2①", "4-1-5-3①", "4-1-5-3②", "4-1-5-4①", "4-1-5-5①", "4-1-6-1①", "4-1-6-2①", "4-1-6-2②", "4-1-6-3①")
# the official conditions for leaving a criterion out (SCS-410, annex); for all others 「該当なし」
CONDITIONS = {
    "2-1-1-1": "自社以外の組織（顧客・子会社・関係会社・クラウドサービス提供者を含む取引先）が管理・提供し、自社の資産が接続しているシステムが存在し得ない場合",
    "2-1-1-2": "自社以外の組織（顧客・子会社・関係会社・クラウドサービス提供者を含む取引先）が管理・提供し、自社の資産が接続しているシステムが存在し得ない場合",
    "2-1-2-1": "自社の機密情報を共有する子会社又は取引先が存在しない場合", "2-1-4-1": "自社の機密情報を共有する子会社又は取引先が存在しない場合",
    "3-1-1-2": "自社オンプレミスサーバを開発、保有していない場合", "4-1-3-2": "重要な機密情報をクラウドサービス上で取り扱っていない場合", "4-1-3-4": "多要素認証においてパスワードを利用していない場合は対象外",
    **{no: "ユーザ認証にパスワードを利用しない場合" for no in ("4-1-5-2", "4-1-5-3", "4-1-5-4", "4-1-5-5", "4-1-6-1", "4-1-6-2", "4-1-6-3")}, "7-1-1-1": "事業継続上重要なシステムが存在しない場合",
}


def _need(q: dict, found: dict) -> str:
    return draft.kind(q["text"])


def look(project: dict, checks: list[dict], findings: dict[str, dict], answers: dict[str, dict], scope: list[dict], m: Material, target: date | None = None) -> list[dict]:
    """[{"view", "code", "key", "params", "level": high/mid}]"""
    out: list[dict] = []

    def say(view: str, code: str, key: str, level: str = "mid", **params) -> None:
        out.append({"view": view, "code": code, "key": key, "level": level, "params": params})
    state = {c["key"]: (answers.get(c["key"]) or {}).get("state", "") for c in checks}
    said = {c["key"]: (answers.get(c["key"]) or {}).get("answers", {}) for c in checks}
    everything = {key: "\n".join(v.values()) for key, v in said.items()}
    names = [norm(p.title) for p in m.papers] + [norm(re.sub(r"\.\w+$", "", p.name)) for p in m.papers]

    # ---- complete
    empty = [c["key"] for c in checks if not state[c["key"]]]
    if empty:
        say("complete", "undecided", empty[0], count=len(empty), keys=empty[:8])
    for q in scope:
        if re.match(r"^\d+-", q["no"]):
            choice = norm(project["scope"].get("1", "")).lower()
            if not (q["no"] == "1-1" and re.search(r"\bb\b|一部|事業部", choice) or q["no"] in ("1-2", "1-3") and re.search(r"\bc\b|グループ|複数", choice)):
                continue
        if not project["scope"].get(q["no"], "").strip():
            say("complete", "scope_empty", "", q=q["no"])
    for c in checks:
        key, a = c["key"], answers.get(c["key"]) or {}
        if state[key] == "out":
            if not a.get("reason", "").strip():
                say("complete", "no_reason", key, "high")
            if c["no"] not in CONDITIONS:
                say("exact", "no_condition", key, "high")
            continue
        if state[key] == "ok":
            for q in c["questions"]:
                text = said[key].get(str(q["row"]), "").strip()
                if not text:
                    say("complete", "no_answer", key, "high")
                    break

    # ---- exact
    for c in checks:
        key = c["key"]
        if state[key] != "ok":
            continue
        found = findings.get(key) or {"status": "none", "why": [], "facts": {}}
        for q in c["questions"]:
            text = norm(said[key].get(str(q["row"]), "")).strip()
            if not text:
                continue
            want = draft.kind(q["text"])
            if hole := _HOLE.search(text):
                say("exact", "hole", key, "high", text=hole.group()[:30])
            elif _EMPTY.match(text):
                say("exact", "empty_words", key, "high", text=text[:30])
            elif want == "cycle":
                if not days(text):
                    say("exact", "no_date", key, "high")
                if not re.search(r"年|月|週|日ごと|四半期|半期|随時|毎", re.sub(r"\d{4}年\d{1,2}月(?:\d{1,2}日)?", "", text)):
                    say("exact", "no_cycle", key)
            elif want == "digits" and not re.search(r"\d", text):
                say("exact", "no_number", key, "high")
            elif want == "name" and m.papers and not any(n == text or len(n) >= 4 and n in text or len(n) > 6 and n[:6] in text for n in names):
                say("exact", "unknown_paper", key, text=text.split("\n")[0][:40])
        if found["status"] == "partly":
            code = found["why"][0][0] if found["why"] else "missing"
            say("exact", "evidence_short", key, "high" if code in ("low", "count", "expired", "says_no", "late") else "mid", why=found["why"][:2])
        elif found["status"] == "none" and m.papers:
            say("exact", "no_evidence", key)

    # ---- in time
    for c in checks:
        key = c["key"]
        if state[key] not in ("ok", ""):
            continue
        last = None
        for q in c["questions"]:
            if draft.kind(q["text"]) == "cycle":
                last = max([d for d in days(said[key].get(str(q["row"]), ""))], default=None)
        fact = (findings.get(key) or {}).get("facts", {}).get("last")
        if last is None and fact and re.search(r"年1回|年１回", norm(c["met"] + c["criterion"])):
            last = date.fromisoformat(fact)
        if last is None:
            continue
        if last > m.base:
            say("timely", "future", key, "high", day=last.isoformat())
        elif (m.base - last).days > YEAR:
            say("timely", "too_old", key, "high", day=last.isoformat(), days=(m.base - last).days)
        elif target and (target - last).days > YEAR:
            say("timely", "will_expire", key, day=last.isoformat(), until=(last + timedelta(days=YEAR - 1)).isoformat(), target=target.isoformat())
    for p in m.pcs:
        if (m.base - date.fromisoformat(p["checked"])).days > 90:
            say("timely", "pc_old", "4-1-4-1①", name=p["name"], day=p["checked"])
            break

    # ---- consistent
    versions: dict[str, dict[str, list[str]]] = {}
    for key, text in everything.items():
        for name, version in _VERSION.findall(norm(text)):
            versions.setdefault(name.strip(), {}).setdefault(re.sub(r"\s", "", version), []).append(key)
    for p in m.papers:
        if p.version:
            for name, found_ in versions.items():
                if norm(p.title) == name and norm(p.version).replace(" ", "") not in found_:
                    v, keys = next(iter(found_.items()))
                    say("consistent", "old_version", keys[0], "high", paper=p.title, said=v, now=p.version)
    for name, found_ in versions.items():
        if len(found_) > 1:
            say("consistent", "two_versions", next(iter(found_.values()))[0], "high", paper=name, versions="、".join(found_), keys=[k for v in found_.values() for k in v][:6])
    for c in checks:          # ② builds on ①
        if c["key"].endswith("①") or state[c["key"]] != "ok":
            continue
        first = c["no"] + "①"
        if state.get(first) == "ng":
            say("consistent", "second_without_first", c["key"], "high", first=first)
    out_ = [k for k in _PASSWORDLESS if state.get(k) == "out"]
    if out_ and len(out_) < len([k for k in _PASSWORDLESS if k in state]):
        say("consistent", "password_half", out_[0], "high", keys=[k for k in _PASSWORDLESS if state.get(k) not in ("out", None)][:6])
    if state.get("4-1-3-2①") == "out" and re.search(r"クラウド|Microsoft|Google|SaaS|kintone|Box|Dropbox|AWS|Azure|freee|マネーフォワード|サービス", project["scope"].get("11", "") + project["scope"].get("8", ""), re.I):
        say("consistent", "cloud_said", "4-1-3-2①", "high", text=project["scope"].get("11", "")[:60])
    if state.get("3-1-1-2①") == "out" and (findings.get("3-1-1-2①") or {}).get("facts", {}).get("rows"):
        say("consistent", "server_found", "3-1-1-2①", "high", rows=findings["3-1-1-2①"]["facts"]["rows"])
    rule = (findings.get("4-1-5-3①") or {}).get("facts", {}).get("length")
    set_ = [p["min_password"] for p in m.pcs if p.get("min_password") is not None and not p.get("server")]
    if rule and set_ and min(set_) < rule:
        say("consistent", "rule_and_setting", "4-1-5-3②", "high", rule=rule, setting=min(set_), names=[p["name"] for p in m.pcs if p.get("min_password") == min(set_)][:4])
    pcs = (findings.get("3-1-1-1①") or {}).get("facts", {}).get("rows")
    av = (findings.get("4-4-5-1①") or {}).get("facts", {}).get("rows")
    servers = (findings.get("3-1-1-2①") or {}).get("facts", {}).get("rows") or 0
    if pcs and av and av not in (pcs, pcs + servers) and av < pcs + servers:
        say("consistent", "counts", "4-4-5-1①", "high", ledger=pcs + servers, protected=av)
    unit = norm(project["scope"].get("1", "")).lower()
    if re.search(r"\ba\b|法人全体", unit):
        for p in m.papers:
            if (limit := re.search(r"(?:本社|[^\s。、]{1,10}(?:部|事業所|支店|工場|営業所))(?:のみ|だけ|に限)", norm(p.people))) and not p.draft:
                say("complete", "paper_scope", "", "high", paper=p.title, text=limit.group())
    order = {"high": 0, "mid": 1}
    return sorted(out, key=lambda x: (VIEWS.index(x["view"]), order[x["level"]]))
