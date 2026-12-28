"""Files to hand on: the customer's questionnaire with the confirmed answers in it, an overview for oneself, the plan and the drafts for Word."""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

from ai_core import i18n
from ai_core.wordfile import Word

from . import NAME, draft, forms, plan, topics
from .desk import Desk

HERE = Path(__file__).resolve().parent
FACES = {"ja": "Yu Gothic", "zh": "Microsoft YaHei", "en": "Calibri"}


@lru_cache(maxsize=8)
def _texts(lang: str) -> dict:
    return i18n.bundle(lang, HERE / "locales")


class T:
    """The texts of one language, for files."""

    def __init__(self, lang: str):
        self.lang = lang if lang in FACES else "en"
        self.texts = _texts(self.lang)

    def __call__(self, key: str, **params) -> str:
        text = self.texts.get(key, key)
        for name, value in {"name": NAME, **params}.items():
            text = text.replace("{" + name + "}", str(value))
        return text

    def pick(self, texts: dict | str) -> str:
        return texts if isinstance(texts, str) else texts.get(self.lang) or texts.get("en", "")

    def list(self, items) -> str:
        return self("common.comma").join(items)

    def day(self, iso: str) -> str:
        y, m, d = (int(x) for x in iso[:10].split("-"))
        return f"{y}年{m}月{d}日" if self.lang in ("ja", "zh") else f"{d} {['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][m - 1]} {y}"

    def why(self, code: str, params: dict) -> str:
        p = dict(params)
        for key, prefix in (("items", "need"), ("things", "things")):
            if key in p:
                p[key] = self.list(self(f"{prefix}.{i}") for i in p[key])
        for key in ("names", "words"):
            if key in p:
                p[key] = self.list(p[key])
        if "what" in p:
            p["what"] = self(f"wants.{p['what']}")
        if "day" in p:
            p["day"] = self.day(p["day"])
        return self(f"why.{code}", **p)


def _sources(found: dict, a: dict, m) -> list[str]:
    return list(dict.fromkeys(draft.cite(m, e) for e in found["evidence"] if e["need"] != "concern" and e["source"] != "pc"))[:3] if a["state"] in ("yes", "partly") else []


def filled(desk: Desk, fid: int) -> bytes:
    """The customer's own file. Only confirmed answers go in, and only into the cells for answers."""
    form, said, m = desk.form(fid), desk.answers(fid), desk.material(desk.form(fid)["project"])
    cells: dict[str, str] = {}
    for x, found in zip(desk.items(fid), desk.findings(fid)):
        a = said.get(x["key"])
        if a and a["state"]:
            cells |= draft.cells({**x, "open": found["open"]}, a, _sources(found, a, m), form["sources"])
    return forms.write(form["name"], desk.original(form), cells)


def overview(desk: Desk, fid: int, lang: str) -> bytes:
    """Question by question: the answer, what it rests on, what is still open. For the company itself, not for the customer."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    t, form = T(lang), desk.form(fid)
    pid = form["project"]
    said, found, items = desk.answers(fid), desk.findings(fid), desk.items(fid)
    book = openpyxl.Workbook()

    def sheet(title: str, heads: list[str], rows: list[list], widths: list[int]) -> None:
        s = book.create_sheet(title)
        s.append(heads)
        for row in rows:
            s.append(["'" + v if isinstance(v, str) and v[:1] in "=+@" else v for v in row])
        for c, w in zip(s[1], widths):
            c.font, c.fill = Font(bold=True, name=FACES[t.lang]), PatternFill("solid", fgColor="E8EDF4")
            s.column_dimensions[c.column_letter].width = w
        for row in s.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        s.freeze_panes = "A2"
    rows = []
    for x, f in zip(items, found):
        a = said.get(x["key"]) or {}
        proof = "\n".join(f"“{e['quote']}” ({draft.cite(desk.material(pid), e)})" for e in f["evidence"] if e["need"] != "concern")
        rows.append([x["no"], t.pick(x["text"]), t(f"state.{a.get('state') or 'none'}"), a.get("text", ""), t(f"found.{f['status']}"), proof, "\n".join(t.why(c, p) for c, p in f["why"]) or ("" if f["status"] == "met" else t(f"found.{f['status']}_long")), a.get("owner", ""), a.get("due", ""), a.get("memo", "")])
    sheet(t("overview.answers"), [t(f"overview.{k}") for k in ("no", "question", "decision", "answer", "papers", "evidence", "open", "owner", "due", "memo")], rows, [8, 46, 14, 46, 16, 60, 40, 16, 12, 30])
    used: dict[str, list[str]] = {}
    for x, f in zip(items, found):
        for e in f["evidence"]:
            if e["need"] != "concern" and x["no"] not in used.setdefault(e["doc"], []):
                used[e["doc"]].append(x["no"] or str(x["n"] + 1))
    sheet(t("overview.evidence_list"), [t("overview.paper"), t("overview.level"), t("overview.added"), "SHA-256", t("overview.used")],
          [[p["name"], t(f"level.{p['level']}"), p["added"].replace("T", " "), p["sha"], ", ".join(used.get(str(p["id"]) if p["kind"] == "paper" else "pc", []))] for p in desk.papers(pid)], [44, 14, 20, 66, 40])
    book.remove(book.worksheets[0])
    book.properties.creator = NAME
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def plan_file(desk: Desk, fid: int, s: dict, lang: str) -> bytes:
    t, form = T(lang), desk.form(fid)
    project, items, found, said = desk.project(form["project"]), desk.items(fid), desk.findings(fid), desk.answers(fid)
    w = Word(FACES[t.lang], t("plan.file_title"), NAME)
    w.heading(t("plan.file_title"), 0)
    w.paragraph(t("plan.file_intro", company=project["name"], form=form["name"] or t("form.basics"), day=t.day(desk.day(form["project"]).isoformat())))
    w.paragraph(t("legal.short"))
    if project["sample"]:
        w.paragraph(t("sample.fictional"))
    count = {k: 0 for k in ("yes", "partly", "no", "out", "")}
    for x in items:
        count[(said.get(x["key"]) or {}).get("state", "")] += 1
    w.heading(t("plan.now"))
    w.table([], [*([t(f"state.{k or 'none'}"), str(n)] for k, n in count.items()), [t("plan.hours_all"), t("plan.hours_n", n=f"{s['hours']:g}")], [t("plan.end"), t.day(s["end"])], [t("plan.target"), t.day(s["target"]) if s["target"] else t("plan.no_target")]], [6, 10.8])
    w.heading(t("plan.order"))
    w.table([t("plan.no"), t("plan.what"), t("plan.questions"), t("plan.hours"), t("plan.until"), t("plan.owner")],
            [[str(i), t(f"product.{g['product']}"), str(len(g["items"])), f"{g['hours']:g}", t.day(g["due"] or g["to"]), g["owner"]] for i, g in enumerate(s["tasks"], 1)], [1, 6.2, 1.9, 1.5, 3.6, 2.6])
    w.heading(t("plan.details"))
    for i, g in enumerate(s["tasks"], 1):
        w.heading(f"{i}. " + t("product." + g["product"]), 2)
        w.table([t("plan.question"), t("plan.do"), t("plan.missing")], [[items[n]["no"] or str(n + 1), t.pick(topics.about(found[n]["topic"])["title"]), t.list(t.why(c, p) for c, p in found[n]["why"]) or t(f"found.{found[n]['status']}")] for n in g["items"]], [1.9, 6.9, 8])
    if form["kind"] == "basics":
        w.paragraph(sources(t))
    return w.save()


def sources(t: T) -> str:
    csf, ncsc = topics.data()["csf"], topics.data()["ncsc"]
    return f"{t('source.csf')} {csf['cite']} {csf['courtesy']}\n{t('source.ncsc', title=ncsc['title'], url=ncsc['url'])}"


def clause_file(desk: Desk, fid: int, lang: str) -> bytes:
    """The drafts themselves are English, like the company's papers."""
    t = T(lang)
    parts = plan.drafts(desk.items(fid), desk.findings(fid), desk.answers(fid))
    w = Word(FACES[t.lang], t("clause.file_title"), NAME)
    w.heading(t("clause.file_title"), 0)
    w.paragraph(t("clause.file_intro"))
    for product, keys in parts.items():
        w.heading(t(f"product.{product}"))
        for key in keys:
            c = topics.clauses()[key]
            w.heading(t.pick(topics.about(key)["title"]), 2)
            for line in c["text"].split("\n"):
                w.paragraph(line)
            if c.get("columns"):
                n = len(c["columns"])
                w.table(c["columns"], [[""] * n] * 4, [16.8 / n] * n)
    if not parts:
        w.paragraph(t("clause.none"))
    return w.save()
