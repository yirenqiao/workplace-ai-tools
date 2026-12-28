"""Compares what the papers say with what one 適合基準 asks for. Plain rules, no AI.

Every judge gets the material and returns the same thing:
{"status": met / partly / none, "why": [[code, params]], "need": {id: found?}, "evidence": [...], "facts": {...}}

It never says 適合. It says what was found, word for word, and what is still missing. The decision stays with a person.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .reading import DONE, IS, RULE, WEAK, Paper, Unit, days, filled, negated, norm

MET, PARTLY, NONE = "met", "partly", "none"
YEAR = 366
QUOTE = 160

PEOPLE = {
    "officers": r"役員|役職員|取締役|執行役|経営(?:者|層|陣)|代表者|社長|理事",
    "staff": r"(?<!派遣)(?<!契約)(?<!パート)社員|従業員|職員|スタッフ|メンバー|所員|正社員|就業者|働く人|働く方|嘱託|パート|アルバイト|各課|各部|各位",
    "temps": r"派遣|非正規|外部人材|社外要員|業務委託|協力会社|パートナー",
    "seconded": r"出向|社外要員|受入(?:者|れ)|常駐|外部人材|協力会社|業務委託|パートナー",
}
_EVERYBODY = re.compile(r"(?:全|すべて|全て|あらゆる)の?(?:役職員|要員|従事者|関係者|者|人|利用者|ユーザ|就業者)|(?:業務に)?(?:従事|関わ|携わ|使用|利用)(?:する|る)(?:すべて|全て|全)の?(?:者|人|方)|雇用形態(?:を問わず|にかかわらず|に関わらず)|役職員等|全員|全スタッフ|全メンバー|誰でも|みんな")


_NOT_THEM = re.compile(r"対象外|対象(?:に|とは)?(?:入ってい?(?:ない|ません|おりません)|なりません|していません|しません|ならない)|除[くき]|含まない|含めない|届きません|届かない|受けていない|適用しない|別途|別に|折を見て|口頭|決まっていない")


def who(text: str) -> set[str]:
    """Which of the four groups that the scheme names are covered by a text."""
    text = norm(text)
    left = {k for k, p in PEOPLE.items() for s in re.split(r"[。\n]", text) if re.search(p, s) and _NOT_THEM.search(s)}
    if _EVERYBODY.search(text):
        return set(PEOPLE) - left
    return {k for k, p in PEOPLE.items() if re.search(p, text)} - left


@dataclass
class Material:
    papers: list[Paper]
    base: date
    pcs: list[dict] = field(default_factory=list)          # results of the check of single PCs

    def __post_init__(self):
        self.by_id = {p.id: p for p in self.papers}
        self.units = [u for p in self.papers for u in p.units]


def cells(row: str, pattern: re.Pattern) -> str:
    """A line of a list, cut down to its name and the cells that were meant."""
    parts = row.split(" / ")
    meant = [p for p in parts[1:] if pattern.search(norm(p))]
    return row if len(parts) <= 4 or not meant else " / ".join([parts[0], *meant])


def quote(text: str) -> str:
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    return text if len(text) <= QUOTE else text[:QUOTE - 1] + "…"


# 「まだ書けていません」 right next to the evidence: the person who wrote it says that it is not finished
_UNFINISHED = re.compile(r"まだ[^。\n]{0,24}(?:ない|ません|考え中)|聞き取り中|調査中|載っていな|載っておら|書きかけ|作りかけ|(?:とく|特)に(?:設定|決め|止め)[^。\n]{0,8}(?:ない|ません)|忘れてい|考え中|見送り|見送っ|余裕があるとき|買ったときのまま|空欄|未(?:記入|作成|策定|整備|定稿)|追って(?:記載|定め)|守られていな|できていな|届いていな|(?:説明|周知|実施|確認|対応)(?:して|でき)(?:い)?(?:ない|ません)")


def beside(m: Material, found: dict) -> dict:
    """Reads the surroundings of the evidence once more. 「met」 stays only when nothing there takes it back."""
    if found["status"] != MET:
        return found
    for e in found["evidence"]:
        unit = next((u for u in m.units if u.doc == e["doc"] and u.label == e["label"]), None)
        if unit is None:
            continue
        if unit.rows:            # remarks above or below a list belong to it
            for near in m.units:
                if near.doc == unit.doc and near.sentences and near.label and near.label in unit.label:
                    for s, _ in near.sentences:
                        if _UNFINISHED.search(norm(s)):
                            return {**found, "status": PARTLY, "why": [*found["why"], ["concern", {}]], "evidence": [*found["evidence"][:7], {**e, "quote": quote(s), "need": "concern"}]}
        lines = [s for s, _ in unit.sentences] if unit.sentences else [t for r in unit.rows if (t := " / ".join(f"{n}：{c}" for n, c in zip(unit.columns, r) if c)) and e["quote"].rstrip("…")[:40] in quote(t)]
        for s in lines if len(unit.sentences) <= 40 else ():
            if _UNFINISHED.search(norm(s)):
                return {**found, "status": PARTLY, "why": [*found["why"], ["concern", {}]], "evidence": [*found["evidence"][:7], {**e, "quote": quote(s), "need": "concern"}]}
    return found


class Result:
    def __init__(self, needs: list[str]):
        self.need = {n: False for n in needs}
        self.evidence: list[dict] = []
        self.why: list[list] = []
        self.facts: dict = {}
        self.status = NONE

    def add(self, unit: Unit | None, text: str, need: str = "", kind: str = "", day: date | None = None, **more) -> None:
        doc, name, label, source = (unit.doc, unit.name, unit.label, unit.source) if unit else ("pc", "", "", "pc")
        item = {"doc": doc, "name": name, "label": label, "source": source, "quote": quote(text), "need": need, "kind": kind or (unit.kind if unit else "setting"), "day": day.isoformat() if day else "", **more}
        for old in self.evidence:
            if (old["doc"], old["quote"]) == (item["doc"], item["quote"]):
                if need and need not in old["need"].split(","):
                    old["need"] = ",".join(filter(None, (old["need"], need)))
                return
        self.evidence.append(item)

    def say(self, code: str, **params) -> None:
        if [code, params] not in self.why:
            self.why.append([code, params])

    def out(self) -> dict:
        return {"status": self.status, "why": self.why, "need": self.need, "evidence": self.evidence[:8], "facts": self.facts}


# ---------------------------------------------------------------- looking for sentences
def _lines(u: Unit) -> list[tuple[str, str]]:
    if u.sentences:
        return u.sentences
    kind = RULE if u.kind == "rule" else DONE if u.kind == "record" else IS
    out = []
    for r in u.rows:
        cells = [(f"{c}：{v}文字" if v.strip().isdigit() and re.search(r"文字数|桁数", c) else f"{c}：{v}") if c else v for c, v in zip(u.columns, r) if v]
        out.append((" / ".join(cells), WEAK if re.search(r"未実施|未対応|予定|延期|検討中", " ".join(r)) else kind))
    return out


def sentences(m: Material, topic: str, kinds: tuple[str, ...], where: tuple[str, ...] = (), draft: bool = False, lists: bool = True):
    """(unit, sentence, kind of sentence) for every sentence in a passage about the topic."""
    t = re.compile(topic, re.I)
    for u in m.units:
        if u.draft != draft or where and u.kind not in where or not lists and u.rows and not u.ruled:
            continue
        about = norm(u.about())
        if not t.search(about):
            continue
        for s, k in _lines(u):
            if k in kinds:
                yield u, s, k


_OTHER_KEYS = re.compile(r"来客|ゲスト|来訪者用|お客(?:様|さん)用|Wi-?Fi|社用車|駐車場|郵便受|金庫", re.I)
# accidents of another kind: at a care home, in a lorry, on the shop floor
_OTHER_ACCIDENTS = re.compile(r"^(?!.*(?:情報|セキュリティ|ウイルス|パソコン|PC|サーバ|メール|サイバー|不正)).*(?:介護|転倒|誤薬|けが|ケガ|負傷|医師|治療|救急|労災|交通|車両|運転|火災|地震|台風|水害|停電)")
_OFF = re.compile(r"(?:無効|オフ|OFF|未購入|未契約|未導入|未設定)(?:のため)?[。)）]?$|(?:未購入|未契約)[^。]{0,12}(?:無効|オフ)")
OWN = ("rule", "notice", "record", "ledger", "setting")          # a contract with a customer is not a rule of the company


def find(m: Material, r: Result, topic: str, needs: dict[str, str], kinds: tuple[str, ...], where: tuple[str, ...] = (), near: str = "", prefer: tuple[str, ...] = ("rule", "contract"), lists: bool = True, skip: str = "") -> None:
    """Fills r.need with the best sentence for each thing that is asked for. ``near``: must stand in the same sentence or the heading.

    A paper that covers several of the needs goes before one that has only a word in common."""
    close = re.compile(near, re.I) if near else None
    other = _OTHER_KEYS if "パスワード" in topic or "鍵" in topic else _OTHER_ACCIDENTS if "インシデント" in topic else None
    kept = lambda p, line: not (_OFF.search(line) and not p.search("無効"))  # noqa: E731 - 「…の遮断：無効」 is no evidence of blocking
    # a line of a list is read together with its heading: 「使っちゃダメなもの」 → 「誕生日、会社名」
    pool = [(u, s, k, norm(s), norm(f"{u.label} {s}")) for u, s, k in sentences(m, topic, kinds, where or OWN, lists=lists) if not (negated(s) and not u.rows) and not (other and other.search(norm(s) + (u.label if u.kind == "notice" else "")))]
    if skip:
        pool = [x for x in pool if not re.search(skip, x[3], re.I)]
    if close:
        pool = [x for x in pool if close.search(x[3]) or close.search(norm(x[0].head))]
    hits: dict[str, list] = {}
    for need, pattern in needs.items():
        p = re.compile(pattern, re.I)
        hits[need] = [((u.kind in prefer) * 2 + (k == kinds[0]) + bool(re.search(topic, norm(u.head), re.I)) * 2 + min(len(line), 80) / 200 + (2 if p.search(line) else 0), u, s) for u, s, k, line, whole in pool if p.search(whole) and kept(p, line)]
        if not hits[need]:          # a heading says it: 「4.1 発見・報告」 with the steps below it
            for u in {id(x[0]): x[0] for x in pool}.values():
                if p.search(norm(u.label)) and u.sentences:
                    hits[need].append((0, u, f"{u.label}　{next((s for s, k in u.sentences if k in kinds), u.sentences[0][0])}"))
    covers: dict[str, int] = {}
    for found in hits.values():
        for doc in {u.doc for _, u, _ in found}:
            covers[doc] = covers.get(doc, 0) + 1
    for need, found in hits.items():
        if found:
            _, u, s = max(found, key=lambda h: covers[h[1].doc] * 2 / len(needs) * 2 + h[0])
            r.need[need] = True
            r.add(u, cells(s, re.compile(needs[need], re.I)) if u.rows else s, need, day=u.day)


_GAP = re.compile(r"見られ(?:ない|ていな|ず)|(?<!と)入れない(?!よう|設定)|閲覧できない|届かない|空欄|未(?:実施|対応|設定|受講|記入|提出|変更|導入|適用|完了|了)|守られていな|(?:でき|して|知らせて|届いて|決めて|見て|入って|つけて|付けて|行って|残して)(?:い|お)(?:な|ら)[いかず]|していませ|漏れてい|抜けてい|遅れてい|間に合わ|失敗|(?:その|初期(?:値)?の|納入時の|出荷時の|購入時の|古い)まま|残っている|止まってい|宿題|課題|指摘|対象外|当面|暫定|当分の間|例外|できていな|未提出|戻(?:って|り)(?:い)?(?:な|ま)|管理者(?:だけ|のみ|3名|2名)(?:に|が)?(?:有効|設定|使)|秘密の質問|合言葉|制限なし|各自の判断|自動(?:サインイン|ログイン|ログオン)|入力なし|だれが使ったか|誰が使ったか")
_BAD_CELL = re.compile(r"^(?:なし(?:[（(].*)?|無効(?:[（(].*)?|制限なし.*|未.{1,12}|×|失敗.*|エラー.*|NG|.{0,14}(?:その|初期|納入時の|出荷時の|購入時の).{0,6}まま.*|.{0,10}[（(]未(?:対応|設定|実施|変更)[）)]|各自.{0,8}|不可|OFF|オフ|任意|停止中|入力なし.*|しない|していない)$", re.I)


def concerns(m: Material, r: Result, watch: str, skip: str = "", most: int = 2, within: str = "") -> None:
    """The other side: does any paper say that this is not so everywhere? One such line weighs more than ten that say it is."""
    w, no = re.compile(watch, re.I), re.compile(skip, re.I) if skip else None
    found = 0
    for u in m.units:
        if found >= most or u.draft or u.kind == "contract" or within and not re.search(within, norm(u.about()), re.I):
            continue
        for row in u.rows:
            text = norm(" / ".join(row))
            if no and no.search(text):
                continue
            cell = None
            for c, name in zip(row, u.columns):
                if c and _BAD_CELL.match(norm(c).strip()) and not re.search(r"備考|メモ|結果|未受講|例外", name) and (w.search(norm(f"{name}：{c}")) or w.search(text) and re.search(r"設定|値|状態|内容|対応|有無|可否|^現", name)):
                    cell = c
                    break
            gap = w.search(text) and _GAP.search(text)
            if cell or gap and not re.search(r"該当(?:機|なし)|対象外の", text):
                r.add(u, cells(" / ".join(f"{n}：{c}" for n, c in zip(u.columns, row) if c), re.compile(f"{watch}|{re.escape(cell or gap.group())}", re.I)), "concern", day=u.day)
                r.say("concern")
                found += 1
                break
        for s, k in u.sentences:
            line = norm(s)
            if k != RULE and w.search(line) and _GAP.search(line) and not (no and no.search(line)) and not re.search(r"(?:直|改|対応|解消|完了)(?:し|され|済)", line):
                r.add(u, s, "concern", day=u.day)
                r.say("concern")
                found += 1
                break


def _people(m: Material, r: Result) -> None:
    """Limits that are written down: 「正社員に適用する」 leaves out the temporary staff."""
    said, seen, left = set(), False, set()
    for e in r.evidence:
        paper, unit = m.by_id.get(e["doc"]), next((u for u in m.units if u.doc == e["doc"] and u.label == e["label"]), None)
        for text in filter(None, (paper.people if paper else "", unit.text if unit else "", unit.context if unit and unit.kind == "notice" else "")):
            found = who(text)
            seen, said = seen or bool(found), said | found
            for s in re.split(r"[。\n]", norm(text)):
                if _NOT_THEM.search(s):
                    left |= {k for k, p in PEOPLE.items() if re.search(p, s)} - {"staff"}
    said -= left
    r.facts["people"] = sorted(said)
    if seen and len(said) < 4:
        r.need["people"] = False
        r.say("people", groups=[k for k in PEOPLE if k not in said])
    elif seen:
        r.need["people"] = True


def close(r: Result, need_all: bool = True) -> dict:
    """The status from what was found."""
    got = [k for k, v in r.need.items() if v]
    if not r.evidence:
        r.status = NONE
    elif all(r.need.values()) and not any(w[0] in _BAD for w in r.why):
        r.status = MET
    else:
        r.status = PARTLY if got or r.evidence else NONE
        told = {n for w in r.why for n in _SAID.get(w[0], ())}          # 「4台のうち3台だけ」 already says what is missing
        missing = [k for k, v in r.need.items() if not v and k != "people" and k not in told]
        if missing and need_all:
            r.say("missing", items=missing)
    return r.out()


_SAID = {"old": ("yearly", "done", "held", "told", "scanned"), "count": ("all", "mfa", "lock", "length", "set", "scanned", "fresh", "off"), "low": ("length", "guard", "lock", "set"), "expired": ("supported",), "late": ("fast",), "late_n": ("fast",)}
_HELPERS = {"soon", "cyber", "yes"}         # words that prove nothing alone
_BAD = {"concern", "failed", "late_removal", "late_n", "things", "all_top", "people", "missing", "old", "rule_only", "weak", "low", "blanks", "says_no", "late", "count", "expired", "future", "draft"}


def _fallback(m: Material, r: Result, topic: str, needs: dict[str, str], near: str = "") -> None:
    """Nothing firm was found: is it only wished for, only a draft, or does a paper say that it is not done?"""
    pattern = re.compile("|".join(f"(?:{p})" for p in needs.values()), re.I)
    close_to = re.compile(near, re.I) if near else None

    def fits(u: Unit, s: str) -> bool:
        return bool(pattern.search(norm(s))) and (not close_to or bool(close_to.search(norm(s)) or close_to.search(norm(u.head))))
    for u, s, _ in sentences(m, topic, (RULE, IS, DONE, WEAK)):
        if not u.rows and negated(s) and fits(u, s):
            r.add(u, s, "concern", day=u.day)
            r.say("says_no")
            return
    for u, s, _ in sentences(m, topic, (WEAK,), lists=False):
        if fits(u, s):
            r.add(u, s, "concern", day=u.day)
            r.say("weak")
            return
    for u, s, _ in sentences(m, topic, (RULE, IS, DONE, WEAK), draft=True, lists=False):
        if fits(u, s):
            r.add(u, s, "concern", day=u.day)
            r.say("draft")
            return


# ---------------------------------------------------------------- the judges
Judge = Callable[[Material], dict]


def rule(topic: str, needs: dict[str, str], people: bool = False, near: str = "", where: tuple[str, ...] = (), optional: tuple[str, ...] = (), watch: str = "", skip: str = "") -> Judge:
    """「…を定めていること」: a rule that contains all of ``needs``."""
    def run(m: Material) -> dict:
        r = Result([n for n in needs if n not in optional])
        find(m, r, topic, needs, (RULE, IS), where, near, lists=False, skip=skip)          # a list of devices is not a rule about them
        for n in optional:
            if not r.need.get(n):
                r.need.pop(n, None)
        if r.need.get("soon") and r.evidence:           # 「速やかに」 counts only in the clause that it belongs to
            main = {(e["doc"], e["label"]) for e in r.evidence if set(e["need"].split(",")) - {"soon"}}
            if main and not any((e["doc"], e["label"]) in main for e in r.evidence if "soon" in e["need"].split(",")):
                again = Result(["soon"])
                only = Material([], m.base)
                only.units, only.by_id = [u for u in m.units if (u.doc, u.label) in main], m.by_id
                find(only, again, topic, {"soon": needs["soon"]}, (RULE, IS), where, "", lists=False)
                r.evidence = [e for e in r.evidence if set(e["need"].split(",")) - {"soon"}] + again.evidence
                r.need["soon"] = again.need["soon"]
        if {n for n, ok in r.need.items() if ok} <= _HELPERS:
            r.need, r.evidence = dict.fromkeys(r.need, False), []
        if not any(r.need.values()):
            r.need = {n: False for n in needs if n not in optional}
            _fallback(m, r, topic, needs, near)
        else:
            missing = {n: needs[n] for n, ok in r.need.items() if not ok}
            for u, s, _ in sentences(m, topic, (WEAK,)) if missing else ():
                if any(re.search(p, norm(s), re.I) for p in missing.values()):
                    r.say("weak")
                    r.add(u, s, "concern")
                    break
            if people:
                _people(m, r)
                if r.need.get("people") is False and len(m.papers) > 1:         # an older paper for the staff only does not spoil a newer one for all
                    for p in m.papers:
                        alone = run(Material([p], m.base)) if not p.draft else None
                        if alone and alone["status"] == MET:
                            return alone
            if watch:
                concerns(m, r, watch)
        return close(r, need_all=any(r.need.values()) or not r.why)
    return run


def practice(topic: str, needs: dict[str, str], near: str = "", people: bool = False, within: int = 0, where: tuple[str, ...] = (), extra: Callable[[Material, Result], None] | None = None, rule_ok: bool = False, watch: str = "", calm: str = "", within_topic: bool = False) -> Judge:
    """「…していること」: something that shows it is really done. A rule alone is only half of it."""
    def run(m: Material) -> dict:
        r = Result(list(needs))
        find(m, r, topic, needs, (DONE, IS), where, near, prefer=("setting", "record", "notice", "ledger"))
        if extra:
            extra(m, r)
        if within and any(r.need.values()):
            newest = max((date.fromisoformat(e["day"]) for e in r.evidence if e["day"]), default=None)
            if newest and (m.base - newest).days > within:
                r.say("old", day=newest.isoformat(), days=(m.base - newest).days)
        if not all(r.need.values()):
            left = {n: p for n, p in needs.items() if not r.need[n]}
            only = Result(list(left))
            find(m, only, topic, left, (RULE,), where, near)
            if any(only.need.values()):
                for e in only.evidence:
                    r.evidence.append(e)
                if rule_ok:
                    r.need.update({k: v for k, v in only.need.items() if v})
                else:
                    r.say("rule_only")
            elif not r.evidence:
                _fallback(m, r, topic, needs, near)
        if people and any(r.need.values()):
            _people(m, r)
        if any(r.need.values()) and watch:
            concerns(m, r, watch, calm, within=topic if within_topic else "")
        return close(r, need_all=not any(w[0] in ("rule_only", "weak", "says_no", "draft") for w in r.why))
    return run


_DO = r"点検|見直|見なお|(?:全部|順に|通して)見た|確認|レビュー|棚卸|監査|チェック|照合|更新|評価|改善"
_SKIP = re.compile(r"(?:点検票|用紙|案内|様式)[^。]{0,16}(?:送り|送付|配り|配布)|(?:提出|点検|確認)(?:して|を)?(?:ください|お願い)|未実施|予定|延期|中止|未了|見送")


def yearly(topic: str, act: str = _DO, also: str = "") -> Judge:
    """「年1回以上の頻度で…点検していること」: a record with a date in the last twelve months."""
    t, a = re.compile(topic, re.I), re.compile(act, re.I)

    def run(m: Material) -> dict:
        r, hits = Result(["done"]), []
        for u in m.units:
            if u.draft or u.kind in ("rule", "contract", "setting") and not u.rows:
                continue
            head = norm(f"{u.head} {u.label}")
            when = column(u, r"(?:最後|最終|直近|前回)[^/]{0,6}(?:見直|見なお|確認|点検|棚卸)|(?:見直|見なお|点検|棚卸)[^/]{0,6}日") if u.rows and t.search(head) else -1
            if when >= 0 and (seen := [d for x in u.rows for d in days(x[when]) if d <= m.base]):      # the list says itself when it was looked through
                hits.append((max(seen), u, f"{u.columns[when]}：{max(seen).isoformat()}"))
                continue
            if u.rows:
                if u.kind not in ("record", "ledger"):
                    continue
                for row in u.rows:
                    text = norm(" / ".join(row))
                    found = [d for d in days(text) if d <= m.base]
                    if not found or _SKIP.search(text):
                        continue
                    log = u.kind == "record" and re.search(r"記録|結果|実施|議事|履歴|点検表", head)
                    if t.search(text) and (a.search(text) or a.search(head) and log) or t.search(head) and a.search(head) and log and not t.search(" ".join(u.columns)):
                        hits.append((max(found) if len(found) < 3 else found[0], u, " / ".join(c for c in row if c)))
            else:
                body = norm(f"{u.label}\n{u.text}")
                if not u.day or not (t.search(body) and a.search(body)):
                    continue
                whole = t.search(norm(u.label)) and a.search(norm(u.label))         # an item of the minutes: 「体制の年次確認」
                for s, k in u.sentences:
                    if (k in (DONE, IS) and a.search(norm(s)) or whole and k != WEAK) and (t.search(norm(s)) or t.search(head)) and not negated(s) and not _SKIP.search(norm(s)):
                        found = ([u.day] if whole and u.day <= m.base else []) or [d for d in days(s) if d <= m.base] or [d for d in days(u.label + u.text[:200]) if d <= m.base]
                        if found:
                            hits.append((max(found), u, s))
                            break
        if hits:
            day, u, text = max(hits, key=lambda h: h[0])
            r.need["done"] = True
            r.add(u, text, "done", day=day)
            r.facts["last"] = day.isoformat()
            if (m.base - day).days > YEAR:
                r.say("old", day=day.isoformat(), days=(m.base - day).days)
        rule_ = Result(["cycle"])
        find(m, rule_, topic, {"cycle": r"年\s*(?:に)?\s*(?:1|一|2|二|４|4)\s*回|毎年|年次|半期|四半期|毎月|月(?:次|1回)|(?:1|一)年(?:に|ごと)|定期"}, (RULE, IS), near=act)
        if rule_.need["cycle"]:
            r.evidence += [dict(e, need="cycle") for e in rule_.evidence]
            r.facts["cycle"] = _cycle(rule_.evidence[0]["quote"])
            if not hits:
                r.say("rule_only")
        elif not hits:
            for u, s, _ in sentences(m, topic, (WEAK, DONE, IS)):
                if a.search(norm(s)) and (negated(s) or _SKIP.search(norm(s))):
                    r.add(u, s, "concern", day=u.day)
                    r.say("says_no")
                    break
        return close(r, need_all=False)
    return run


def _cycle(text: str) -> str:
    text = norm(text)
    for pattern, said in ((r"毎月|月次|月\s*(?:に)?\s*(?:1|一)\s*回", "毎月"), (r"四半期|年\s*(?:に)?\s*(?:4|四)\s*回", "年4回"), (r"半期|半年|年\s*(?:に)?\s*(?:2|二)\s*回", "年2回"), (r"年|毎年", "年1回")):
        if re.search(pattern, text):
            return said
    return ""


def column(u: Unit, pattern: str) -> int:
    return next((i for i, c in enumerate(u.columns) if re.search(pattern, norm(c), re.I)), -1)


def first(*judges: Judge) -> Judge:
    """The first way that finds anything at all: the list itself before a sentence about lists."""
    def run(m: Material) -> dict:
        out = None
        for j in judges:
            out = j(m)
            if out["evidence"]:
                return out
        return out
    return run


def ledger(topic: str, cols: dict[str, str], rows: str = "", skip_rows: str = "", full: bool = False, least: int = 1, never: str = "") -> Judge:
    """「把握していること」: a list with these columns; ``full``: the cells must be filled in as well."""
    t = re.compile(topic, re.I)

    def run(m: Material) -> dict:
        r, best = Result(list(cols)), None
        for u in m.units:
            if not u.rows or u.draft or not t.search(norm(f"{u.head} {u.label} {' '.join(u.columns)}")) and not (rows and any(re.search(rows, norm(" ".join(x)), re.I) for x in u.rows)):
                continue
            if never and column(u, never) >= 0:
                continue
            mine = [x for x in u.rows if (not rows or re.search(rows, norm(" ".join([u.label, *x])), re.I)) and not (skip_rows and re.search(skip_rows, norm(" ".join(x)), re.I))]
            if len(mine) < least:
                continue
            at = {k: column(u, p) for k, p in cols.items()}
            score = (sum(i >= 0 for i in at.values()), len(mine))
            if best is None or score > best[0]:
                best = (score, u, mine, at)
        if best and not best[0][0] and rows:            # the list is there, but none of the columns that are asked for
            r.add(best[1], f"{best[1].label}：{'、'.join(c for c in best[1].columns if c)}（{len(best[2])}行）", day=best[1].day)
        if best and best[0][0] >= max(1, len(cols) // 3):
            _, u, mine, at = best
            r.facts.update(rows=len(mine), table=u.label)
            blanks = 0
            if at.get("version") == -1 and at.get("os", -1) >= 0 and sum(bool(re.search(r"\d", x[at["os"]])) for x in mine) > len(mine) / 2:
                at["version"] = at["os"]            # 「Windows 11 Pro 25H2」 in one cell
            for k, i in at.items():
                r.need[k] = i >= 0
                if i >= 0:
                    blanks += sum(not filled(x[i]) for x in mine)
            r.add(u, f"{u.label}：{'、'.join(c for c in u.columns if c)}（{len(mine)}行）", ",".join(k for k, v in r.need.items() if v), day=u.day, rows=len(mine))
            r.facts["blanks"] = blanks
            # words such as 「調査中」 in any column mean that somebody still has to find out
            open_ = [x for x in mine if any(re.search(r"^[（(]?(?:調査中|確認中|不明|追って|要確認|未確認|空欄)", norm(c).strip()) for c in x)]
            if full and (blanks or open_):
                worst = open_[0] if open_ else next(x for x in mine if any(i >= 0 and not filled(x[i]) for i in at.values()))
                r.add(u, " / ".join(f"{n}：{c or '（空欄）'}" for n, c in zip(u.columns, worst)), "concern")
                r.say("blanks", cells=max(blanks, len(open_)), rows=len(mine))
        return close(r)
    return run


def either(*judges: Judge) -> Judge:
    """The best answer of several ways to show the same thing."""
    order = {MET: 2, PARTLY: 1, NONE: 0}

    def run(m: Material) -> dict:
        return max((j(m) for j in judges), key=lambda x: (order[x["status"]], sum(x["need"].values())))
    return run


def number(m: Material, topic: str, pattern: str, kinds=(IS, DONE, RULE), where: tuple[str, ...] = ()) -> list[tuple[int, Unit, str, str]]:
    """Values such as 「10文字以上」 together with the sentence they stand in."""
    out = []
    for u, s, k in sentences(m, topic, kinds, where):
        for x in re.finditer(pattern, norm(s)):
            value = next((g for g in x.groups() if g), None)
            if value:
                out.append((int(value), u, s, k))
    return out
