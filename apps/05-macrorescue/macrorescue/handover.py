"""The handover document as a Word file: what the macro does, the rules buried in it, what is still open."""
from __future__ import annotations

import datetime as dt

from ai_core.wordfile import Word

from .tell import Texts

FONT = {"ja": "Yu Gothic", "zh": "Microsoft YaHei", "en": "Calibri"}


def open_points(report: dict, run: dict | None, t: Texts) -> list[str]:
    """What nobody has answered yet"""
    out = []
    notes = report["notes"]
    out += [t(f"open.{k}") for k in ("purpose", "owner", "when") if not notes.get(k)]
    waiting = [r for r in report["rules"] if r["state"] == "ask" or not r["state"] and not r["comment"] and r["kind"] in ("condition", "constant", "number")]
    out += [t("open.rule", n=r["line"], text=r["text"]) for r in waiting]
    out += [t("open.risk", n=", ".join(map(str, r["lines"][:5])), text=r["text"]) for r in report["risks"] if r["level"] == "high"]
    out += [t("open.not_converted", n=p["line"], what=p["what"]) for p in report["problems"] if p["kind"] != "outside"]
    if run is None or not run.get("compare"):
        out.append(t("open.compare"))
    elif not run["compare"]["same"]:
        out.append(t("open.differ", n=run["compare"]["differ"]))
    if run and run.get("missed"):
        out.append(t("open.missed", n=", ".join(str(m["line"]) for m in run["missed"][:12])))
    return out


def day(iso: str, lang: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}" if lang == "en" else iso


def starts_words(starts: list[dict], t: Texts) -> str:
    return " / ".join(t(f"start.{s['how']}", label=s.get("label", ""), sheet=s.get("sheet", "")) for s in starts)


def areas_words(areas: list[dict], t: Texts) -> str:
    return "\n".join(f"{a['sheet'] or t('area.open_sheet')}" + (": " + t("x.comma").join(f"{c['name']}({c['col']})" if c["name"] else c["col"] for c in a["cols"]) if a["cols"] else "") for a in areas)


def build(report: dict, run: dict | None, lang: str = "en") -> bytes:
    t = Texts(lang)
    d = Word(FONT.get(lang, FONT["en"]), t("doc.title"), "MacroRescue")
    table = d.table
    notes = report["notes"]
    d.heading(t("doc.title"), 0)
    d.paragraph(t("doc.made", date=day(dt.date.today().isoformat(), lang), title=report["title"]))
    if report["sample"]:
        d.paragraph(t("sample.fictional"))

    d.heading(t("doc.basic"), 1)
    first = [[t("doc.file"), report["file"]], [t("doc.size"), t("doc.size_text", lines=report["lines"], procs=report["procs_n"])],
             *[[t(f"note.{k}"), notes.get(k) or t("doc.blank")] for k in ("purpose", "owner", "when", "contact", "memo")]]
    if report["author"]:
        first.append([t("doc.author"), "\n".join(report["author"])])
    table([], first, [4, 13])

    d.heading(t("doc.how"), 1)
    for e in report["entries"]:
        p = next(x for x in report["procs"] if x["name"] == e["name"])
        d.heading(e["name"], 2)
        seen = [p, *[x for x in report["procs"] if x["name"] in p["calls"]]]
        merged = {k: list({a["sheet"]: a for x in seen for a in x[k] if a["known"] or not a["sheet"]}.values()) for k in ("reads", "writes")}
        table([], [[t("doc.start"), starts_words(e["starts"], t)], [t("doc.reads"), areas_words(merged["reads"], t) or "–"], [t("doc.writes"), areas_words(merged["writes"], t) or "–"], [t("sum.clears"), "\n".join(dict.fromkeys(c for x in seen for c in x["clears"])) or "–"], [t("doc.outside"), ", ".join(sorted({w["what"] for w in e["why"] if w["kind"] == "outside" and not w["member"]})) or t("doc.outside_none")]], [4, 13])

    d.heading(t("doc.rules"), 1)
    d.paragraph(t("doc.rules_text"))
    if report["rules"]:
        table([t("rules.line"), t("rules.rule"), t("rules.reason"), t("rules.state")],
              [[", ".join(str(x["line"]) for x in r["lines"][:6]), r["text"] + ("\n→ " + "\n→ ".join(r["then"]) if r["then"] else "") + (f"\n{r['who']}" if r["who"] else ""), r["comment"] or t("rules.no_reason"), t(f"rules.state_{r['state'] or 'none'}") + (f"\n{r['memo']}" if r["memo"] else "")] for r in report["rules"]], [1.8, 8.4, 3.8, 3])
    else:
        d.paragraph(t("rules.none"))

    d.heading(t("doc.risks"), 1)
    if report["risks"]:
        table([t("rules.line"), t("risks.what"), t("risks.todo")], [[", ".join(map(str, r["lines"][:6])), f"[{t('risks.' + r['level'])}] {r['text']}", r["todo"]] for r in report["risks"]], [1.8, 8.2, 7])
    else:
        d.paragraph(t("risks.none"))

    d.heading(t("doc.compare"), 1)
    if run and run.get("compare"):
        c = run["compare"]
        rows = [[t("cmp.day"), day(run["day"], lang)], [t("cmp.old"), t(f"cmp.old_{run['old']}")], [t("cmp.new"), t(f"cmp.new_{run['new']}")],
                [t("cmp.result"), t("cmp.same_text", cells=c["cells"], changed=c["changed"]) if c["same"] else t("cmp.differ_text", n=c["differ"], cells=c["cells"])]]
        if run.get("covered"):
            rows.append([t("cmp.covered"), t("cmp.covered_text", passed=run["covered"]["passed"], all=run["covered"]["all"])])
        table([], rows, [4, 13])
        if c["diffs"]:
            table([t("cmp.cell"), t("cmp.old"), t("cmp.new"), t("rules.line")], [[f"{x['sheet']} {x['cell']}", x["old"], x["new"], str(x["at"][1]) if x["at"] and x["at"][1] else "–"] for x in c["diffs"][:30]], [5, 4.5, 4.5, 3])
    else:
        d.paragraph(t("open.compare"))

    d.heading(t("doc.run_new"), 1)
    for n, line in enumerate(t("doc.run_new_text").split("\n"), 1):
        d.paragraph(f"{n}. {line}")

    d.heading(t("doc.open"), 1)
    points = open_points(report, run, t)
    for x in points or [t("doc.open_none")]:
        d.paragraph(("□ " if points else "") + x)
    d.paragraph()
    d.paragraph(t("doc.sign"))
    d.page_break()
    d.heading(t("doc.steps"), 1)
    d.paragraph(t("doc.steps_text"))
    for p in report["procs"]:
        d.heading(p["name"], 2)
        table([t("rules.line"), t("code.explain")], [[str(s["line"]), "\u2003" * s["depth"] + s["text"]] for s in p["steps"] if s["kind"] not in ("quiet", "look")], [1.6, 15.4])
    return d.save()
