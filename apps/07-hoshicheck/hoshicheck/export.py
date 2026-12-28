"""Files to hand on: the official sheet filled in, the plan and the draft clauses for Word, and the list of evidence with hashes."""
from __future__ import annotations

import csv
import io
from functools import lru_cache
from pathlib import Path

from ai_core import i18n
from ai_core.wordfile import Word

from . import official, plan
from .desk import Desk

HERE = Path(__file__).resolve().parent
FACES = {"ja": "Yu Gothic", "zh": "Microsoft YaHei", "en": "Calibri"}


@lru_cache(maxsize=8)
def _texts(lang: str) -> dict:
    return i18n.bundle(lang, HERE / "locales")


class T:
    def __init__(self, lang: str):
        self.lang, self.texts = lang, _texts(lang)

    def __call__(self, key: str, **params) -> str:
        text = self.texts.get(key, key)
        for name, value in params.items():
            text = text.replace("{" + name + "}", str(value))
        return text

    def title(self, key: str) -> str:
        titles = plan.about(key)["title"]
        return titles.get(self.lang) or titles.get("ja") or key

    def list(self, items) -> str:
        return self("common.comma").join(items)

    def day(self, iso: str) -> str:
        y, m, d = (int(x) for x in iso.split("-"))
        return iso if self.lang not in ("ja", "zh") else f"{y}年{m}月{d}日"

    def why(self, code: str, params: dict) -> str:
        p = {k: v for k, v in params.items()}
        if "items" in p:
            p["items"] = self.list(self(f"need.{i}") for i in p["items"])
        if "groups" in p:
            p["groups"] = self.list(self(f"people.{g}") for g in p["groups"])
        if "things" in p:
            p["things"] = self.list(self(f"things.{x}") for x in p["things"])
        if "names" in p:
            p["names"] = self.list(p["names"])
        if "day" in p:
            p["day"] = self.day(p["day"])
        return self(f"why.{code}", **p)


def sheet(desk: Desk, pid: int) -> bytes:
    """The official form of IPA with the decisions and answers in it. Signatures are left for people."""
    form, project, said = desk.sheet(), desk.project(pid), desk.answers(pid)
    col, cells = form["columns"], {}
    for c in form["checks"]:
        a = said.get(c["key"])
        if not a:
            continue
        for row in c["rows"]:
            if a["state"] == "out":
                cells[f"{col['out']}{row}"] = official.OUT
                cells[f"{col['why']}{row}"] = a["reason"]
            elif a["state"]:
                cells[f"{col['result']}{row}"] = official.OK if a["state"] == "ok" else official.NG
        if a["state"] != "out":
            for q in c["questions"]:
                if text := a["answers"].get(str(q["row"]), "").strip():
                    cells[f"{col['answer']}{q['row']}"] = text
    about = project["about"]
    for label, value in (("登録組織の名称", about.get("company", "")), ("登録組織の住所", about.get("address", "")), ("取得単位", about.get("unit", "")), ("適用範囲", about.get("range", "")),
                         ("参照した要求事項・評価基準のバージョン", official.SOURCE["criteria_version"]), ("参照した自己評価等ガイドのバージョン", official.SOURCE["version"])):
        if value and label in form["fields"]:
            cells[f"P{form['fields'][label]}"] = value
    scope = {f"D{q['row']}": project["scope"][q["no"]] for q in form["scope"] if project["scope"].get(q["no"], "").strip()}
    return official.fill(desk.sheet_bytes(), {form["sheet"]: cells, form["scope_sheet"]: scope})


def evidence_list(desk: Desk, pid: int, lang: str) -> bytes:
    """One line per paper with its hash, and the criteria for which it speaks. CSV that Excel opens."""
    t, found = T(lang), desk.findings(pid)
    used: dict[str, list[str]] = {}
    for key, f in found.items():
        for e in f["evidence"]:
            if e["need"] != "concern" and key not in used.setdefault(e["doc"], []):
                used[e["doc"]].append(key)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([t("evidence.name"), t("evidence.level"), t("evidence.added"), "SHA-256", t("evidence.used")])
    for p in desk.papers(pid):
        name = p["name"]
        w.writerow(["'" + name if name[:1] in "=+-@" else name, t(f"level.{p['level']}"), p["added"].replace("T", " "), p["sha"], " ".join(used.get(str(p["id"]) if p["kind"] == "paper" else "pc", []))])
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")


def plan_file(desk: Desk, pid: int, s: dict, lang: str) -> bytes:
    t, project = T(lang), desk.project(pid)
    form, found, said = desk.sheet(), desk.findings(pid), desk.answers(pid)
    w = Word(FACES.get(lang, FACES["ja"]), t("plan.file_title"), "HoshiCheck")
    w.heading(t("plan.file_title"), 0)
    w.paragraph(t("plan.file_intro", company=project["about"].get("company") or project["name"], day=t.day(desk.day(pid).isoformat())))
    w.paragraph(t("legal.short"))
    if project["sample"]:
        w.paragraph(t("sample.fictional"))
    count = {k: 0 for k in ("ok", "ng", "out", "")}
    for c in form["checks"]:
        count[(said.get(c["key"]) or {}).get("state", "")] += 1
    w.heading(t("plan.now"))
    w.table([], [[t("state.ok"), str(count["ok"])], [t("state.ng"), str(count["ng"])], [t("state.out"), str(count["out"])], [t("state.none"), str(count[""])], [t("plan.hours_all"), t("plan.hours_n", n=f"{s['hours']:g}")],
                 [t("plan.end"), t.day(s["end"])], [t("plan.target"), t.day(s["target"]) if s["target"] else t("plan.no_target")]], [6, 10.8])
    w.heading(t("plan.order"))
    w.table([t("plan.no"), t("plan.what"), t("plan.criteria"), t("plan.hours"), t("plan.until"), t("plan.owner")],
            [[str(i), t(f"product.{g['product']}"), str(g["criteria"]), f"{g['hours']:g}", t.day(g["due"] or g["to"]), g["owner"]] for i, g in enumerate(s["tasks"], 1)], [1, 6.6, 1.8, 1.5, 3.3, 2.6])
    w.heading(t("plan.details"))
    for i, g in enumerate(s["tasks"], 1):
        w.heading(f"{i}. " + t("product." + g["product"]), 2)
        rows = []
        for key in g["keys"]:
            f = found[key]
            why = t.list(t.why(code, params) for code, params in f["why"]) or t(f"found.{f['status']}")
            rows.append([key, t.title(key), why])
        w.table([t("plan.check"), t("plan.do"), t("plan.missing")], rows, [2.5, 6.3, 8])
    w.paragraph(t("plan.source", title=official.SOURCE["title"], version=official.SOURCE["version"], publisher=official.SOURCE["publisher"], page=official.SOURCE["page"]))
    return w.save()


def clause_file(desk: Desk, pid: int, lang: str) -> bytes:
    """The clauses themselves are Japanese, because the company's rules are."""
    t = T(lang)
    parts = plan.drafts(desk.sheet()["checks"], desk.findings(pid), desk.answers(pid))
    w = Word(FACES["ja"], t("clause.file_title"), "HoshiCheck")
    w.heading(t("clause.file_title"), 0)
    w.paragraph(t("clause.file_intro"))
    for product, items in parts.items():
        w.heading(t(f"product.{product}"))
        for x in items:
            w.heading(f"{x['no']}　{t.title(x['key'])}", 2)
            for line in x["text"].split("\n"):
                w.paragraph(line)
    if not parts:
        w.paragraph(t("clause.none"))
    return w.save()
