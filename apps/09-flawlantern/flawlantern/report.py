"""The report: a summary for the management, the list by urgency, each weak point with its proof and its repair, and – just as important – what
was taken off the list and why. It is written in the language of the screen. All numbers are counted here."""
from __future__ import annotations

import datetime as dt

from ai_core.wordfile import Word

from . import __version__
from .kinds import VECTORS
from .words import day, say

FACES = {"en": "Calibri", "ja": "Yu Gothic", "zh": "Microsoft YaHei"}
ORDER = ("now", "month", "later", "done")


def title(g: dict, lang: str) -> str:
    return say(f"kind.{g['kind']}", lang) if g["kind"] != "other" else g["name"]


def merged(d: dict, lang: str) -> list[dict]:
    """The weak points for the report. Several alerts of one kind (four missing headers) are one thing to repair."""
    out: dict[tuple, dict] = {}
    for g in d["findings"]:
        if g["final"] not in ("sure", "likely"):
            continue
        k = (g["kind"], g["name"] if g["kind"] == "other" else "")
        m = out.setdefault(k, {"kind": g["kind"], "title": title(g, lang), "rank": g["rank"], "final": g["final"], "names": [], "places": [], "count": 0, "lesson": g["lesson"], "notes": []})
        if g["rank"]["score"] > m["rank"]["score"]:
            m["rank"], m["final"] = g["rank"], g["final"]
        if g["name"] and g["name"] not in m["names"]:
            m["names"].append(g["name"])
        m["count"] += g["count"]
        m["places"] += g["places"]
        m["notes"] += [g["note"]] if g["note"] else []
    return sorted(out.values(), key=lambda m: (ORDER.index(m["rank"]["when"]) if m["rank"]["when"] in ORDER else 9, -m["rank"]["score"]))


def draft(d: dict, lang: str = "en") -> str:
    """The summary, put together from the counted facts. A person may change it, and a model may smooth it."""
    def s(key: str, **params) -> str:
        return say(f"doc.{key}", lang, **params)

    def names(which: list[dict]) -> str:
        return say("common.comma", lang).join(s("quoted", name=x["title"]) for x in which[:6])
    c, m = d["counts"], merged(d, lang)
    urgent, month, done = ([x for x in m if x["rank"]["when"] == w] for w in ("now", "month", "done"))
    lines = [s("head", text=s("end"))]
    if urgent:
        lines += [s("urgent", n=len(urgent), names=names(urgent)), say(f"harm.{urgent[0]['kind']}", lang)]
    elif m:
        lines.append(s("not_urgent", n=len(m) - len(done)))
    else:
        lines.append(s("nothing"))
    if month:
        lines.append(s("month", n=len(month), names=names(month)))
    if done:
        lines.append(s("done", n=len(done)))
    lines += ["", s("head", text=s("tool")), s("alerts", kinds=c["alerts"], places=c["places"], wrong=c["false_places"])]
    if c["unsure"]:
        lines.append(s("unsure", n=c["unsure"]))
    if c["own"]:
        lines.append(s("own", n=c["own"]))
    blind = [x for x in m if x["lesson"] and x["lesson"]["sight"] == "blind" and x["rank"]["when"] != "done"]
    if blind:
        lines.append(s("blind", n=len(blind), names=names(blind)))
    return "\n".join([*lines, "", s("head", text=s("please")), s("item", text=s("please1")), s("item", text=s("please2"))])


def word(d: dict, company: dict, lang: str = "en") -> bytes:
    def s(key: str, **params) -> str:
        return say(f"doc.{key}", lang, **params)

    def why(p: dict) -> str:
        return say(f"reason.{p['reason']}", lang, **p["params"])

    def when(x: dict) -> str:
        return s("fixed") if x["rank"]["when"] == "done" else say(f"when.{x['rank']['when']}", lang)
    w, m = Word(FACES[lang], f"{s('title')}: {d['name']}", company["tester"] or "FlawLantern"), merged(d, lang)
    about = d["name"] + (s("made_up") if d["source"] == "sample_shop" else s("public_app") if d["source"] in ("sample_juice", "lab") else "")
    w.heading(s("title"), 0)
    w.table([], [[s("target"), about], [s("sites"), "\n".join(d["about"]["sites"][:10])], [s("customer"), company["company"] or s("open")], [s("tester"), company["tester"] or s("open")], [s("period"), company["period"] or day(d["about"]["at"], lang)],
                 [s("tools"), f"ZAP {d['about']['version']}, FlawLantern {__version__}"], [s("date"), day(dt.date.today().isoformat(), lang)]], [4, 13])
    w.heading(s("h1"))
    for line in (d["summary"] or draft(d, lang)).split("\n"):
        w.heading(line.lstrip("#■").strip(), 2) if line.startswith(("#", "■")) else w.paragraph(line) if line.strip() else None
    w.heading(s("h2"))
    if m:
        w.table([s("c_when"), s("c_name"), s("c_score"), s("c_sure"), s("c_places")], [[when(x), x["title"], f"{x['rank']['score']:.1f}", say(f"verdict.{x['final']}", lang), str(x["count"])] for x in m], [3.4, 7, 1.8, 3, 1.8])
    else:
        w.paragraph(s("nothing"))
    w.paragraph(s("score_note"))
    w.heading(s("h3"))
    for n, x in enumerate(m, 1):
        w.heading(s("h3n", n=n, name=x["title"], when=when(x)), 2)
        p, r = x["places"][0], x["rank"]
        rows = [[s("r_harm"), say(f"harm.{x['kind']}", lang)], [s("r_proof"), f"{p['method']} {p['uri'][:300]}\n{why(p)}\n{s('quoted', name=p['quote'][:300])}"], [s("r_repair"), say(f"repair.{x['kind']}", lang)], [s("r_sum"), s("sum", base=r["base"], vector=VECTORS.get(x["kind"]) or s("by_zap"), share=r["share"]) + (s("sum_blind", blind=r["blind"]) if r["blind"] else "")]]
        if x["count"] > 1:
            rows.insert(2, [s("r_more"), "\n".join(f"{q['method']} {q['uri'][:160]}" for q in x["places"][1:9]) + ("\n" + s("more", n=x["count"] - 9) if x["count"] > 9 else "")])
        if x["names"]:
            rows.append([s("r_alerts"), say("common.comma", lang).join(x["names"][:8])])
        if x["lesson"]:
            rows.append([s("r_watch"), say(f"sight.{x['lesson']['sight'] or 'wait'}", lang)])
            rows.append([s("r_again"), s("again_yes" if x["lesson"]["repaired"] else "again_no")])
        if x["notes"]:
            rows.append([s("r_note"), "\n".join(x["notes"])])
        w.table([], rows, [4, 13])
    unsure = [g for g in d["findings"] if g["final"] == "unsure"]
    w.heading(s("h4"))
    if unsure:
        w.table([s("c_alert"), s("c_where"), s("c_open")], [[title(g, lang), "\n".join(f"{p['method']} {p['uri'][:120]}" for p in g["places"][:4]), why(g["places"][0])] for g in unsure], [4.5, 6, 6.5])
    else:
        w.paragraph(s("none"))
    wrong = [g for g in d["findings"] if g["final"] == "false"]
    w.heading(s("h5"))
    if wrong:
        w.table([s("c_alert"), s("c_places"), s("c_why")], [[g["name"], str(g["count"]), s("by_person", note=g["note"] or s("no_note")) if g["said"] else "\n".join(dict.fromkeys(why(p) for p in g["places"]))[:500]] for g in wrong], [6, 1.6, 9.4])
    else:
        w.paragraph(s("none"))
    w.heading(s("h6"))
    for n in range(1, 5):
        w.paragraph(s("item", text=s(f"limit{n}")))
    return w.save()
