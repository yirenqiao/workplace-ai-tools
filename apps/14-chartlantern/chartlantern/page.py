"""The article as one HTML file: text, style, charts, d3 and the cells it was calculated from. Nothing is loaded when it is opened.

The text stands in the HTML itself, so it can be read without JavaScript. The Content-Security-Policy in the file allows exactly the two
scripts that are in it, by their hash, and no connection to anywhere.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import re
from pathlib import Path

from .calc import Cube
from .read import column
from .words import Words

HERE = Path(__file__).resolve().parent / "article"
esc = html.escape


def key_of(x: dict) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()[:10]


def ranges(q: Cube, m: int, cells: list[int], most: int = 8) -> str:
    """F2:F32, F40"""
    at: dict[int, list[int]] = {}
    for i in cells:
        at.setdefault(q.cells[m][i][1], []).append(q.cells[m][i][0] + 1)
    out = []
    for c in sorted(at):
        rows = sorted(set(at[c]))
        start = last = rows[0]
        for r in [*rows[1:], None]:
            if r != (last or 0) + 1:
                out.append(f"{column(c)}{start}" + (f":{column(c)}{last}" if last > start else ""))
                start = r
            last = r
    return ", ".join(out[:most]) + (" …" if len(out) > most else "")


def full(q: Cube, x: dict) -> dict:
    """An expression with every value on the way, and where the cells are."""
    out = {**x, "v": q.value(x)}
    if x["op"] == "k":
        return out
    if x["op"] in ("val", "per"):
        cells = q.cells_of(x)
        return {**out, "cells": len(cells), "where": ranges(q, x["m"], cells)}
    return out | {k: full(q, x[k]) for k in ("a", "b") if k in x}


def _cells(q: Cube, used: set[int]) -> tuple[dict, dict, list]:
    """The columns of the cells that the article uses; nothing else of the file travels with it."""
    cells, raw, texts, places = {}, {}, [], {}
    time = q.config["time"][0] if len(q.config["time"]) == 1 and q.config["layout"] != "periods" else None
    for m in sorted(used):
        rows = q.cells[m]
        cells[m] = {"r": [c[0] for c in rows], "c": [c[1] for c in rows], "t": [c[2] for c in rows], "d": [[c[3 + k] for c in rows] for k in range(len(q.dims))], "v": [c[-1] for c in rows]}
        if time is not None:
            w = []
            for c in rows:
                text = q.table["raw"].get((c[0], time), "")
                if text not in places:
                    places[text] = len(texts)
                    texts.append(text)
                w.append(places[text])
            cells[m]["w"] = w
        if not q.measures[m]["count"]:
            raw |= {f"{c[0]},{c[1]}": t for c in rows if (t := q.table["raw"].get((c[0], c[1])))}
    return cells, raw, texts


def _uses(x: dict) -> set[int]:
    return ({x["m"]} if "m" in x else set()) | ({x["m2"]} if "m2" in x else set()) | (_uses(x["a"]) | _uses(x["b"]) if "a" in x else set())


# A browser may break the line on either side of a button, so a line could begin with 「、」. These stay together with the number.
NUMBER = re.compile(r'([（「『(]*)<button type="button" class="n[^>]*>[^<]*</button>([、。，．；：！？）」』,.;:!?)]*)')


def _text(parts: list) -> str:
    out = ""
    for p in parts:
        if isinstance(p, str):
            out += esc(p)
        elif p.get("cause"):
            out += f'<mark class="cause">{esc(p["text"])}</mark>'
        else:
            more = "".join(f' data-{k}="{esc(str(p[k]), quote=True)}"' for k in ("x", "note", "why") if p.get(k))
            out += f'<button type="button" class="n{" bad" if p.get("bad") else " open" if p.get("unsure") else " own" if p.get("note") is not None else ""}"{more}>{esc(p["text"])}</button>'
    return NUMBER.sub(lambda m: f'<span class="keep">{m[0]}</span>' if m[1] or m[2] else m[0], out)


def build(q: Cube, w: Words, story: dict, blocks: dict[str, dict], source: dict, edit: bool = False) -> str:
    """blocks: {key: {parts: [text | {text, x, …}], exprs: {key: expression}}}"""
    w = w.like(q.table)
    on = [c for c in story["chapters"] if c["on"]]
    exprs = {k: x for key, b in blocks.items() for k, x in b["exprs"].items() if edit or "." not in key or key.split(".")[0] in {c["id"] for c in on} | {"figure"}}
    used = set().union(*map(_uses, exprs.values())) if exprs else set()
    if edit:          # the next word that is typed may speak of another measure
        used = set(range(len(q.measures)))
    with_rows = edit or not story.get("no_rows")
    cells, raw, texts = _cells(q, used) if with_rows else (None, {}, [])
    line = q.line(q.main) if q.n >= 3 else []
    data = {"lang": w.lang, "edit": edit, "words": {k: v for k, v in w.texts.items() if k.startswith("page.")}, "gap": "" if w.lang in ("ja", "zh") else w("num.gap"), "comma": w("common.comma"), "scales": w.scales,
            "times": [w.period(t) for t in q.times], "dims": [{"name": d["name"], "groups": d["groups"]} for d in q.dims], "measures": [{k: m[k] for k in ("name", "unit", "agg", "count")} for m in q.measures], "rowwise": q.rowwise,
            "cells": cells, "raw": raw, "texts": texts, "exprs": {k: full(q, x) for k, x in exprs.items()}, "source": {k: source[k] for k in ("file", "sheet", "sha")},
            "chapters": [{"id": c["id"], "chart": c["chart"], "states": [s["state"] for s in c["steps"]]} for c in on], "horizon": {"values": line, "zero": bool(line) and min((v for v in line if v is not None), default=0) >= 0 and max((v for v in line if v is not None), default=0) > 1.4 * min((v for v in line if v is not None), default=0)}}
    T = lambda key: _text(blocks[key]["parts"])          # noqa: E731, N806
    body = []
    for c in on:
        steps = "".join(f'<div class="step"><p data-key="{c["id"]}.{i}">{T(f"{c["id"]}.{i}")}</p></div>' for i in range(len(c["steps"])))
        label = esc(w("page.chart_label", head=c["head"]), quote=True)
        body.append(f'<section class="chapter" id="{c["id"]}"><div class="wrap"><h2 data-key="{c["id"]}.head">{T(c["id"] + ".head")}</h2><div class="scene"><figure class="stage"><figcaption class="cap"></figcaption>'
                    f'<div class="chart" role="img" tabindex="0" aria-label="{label}"></div></figure><div class="steps">{steps}</div></div><details class="data"><summary>{esc(w("page.table"))}</summary></details></div></section>')
    figures = "".join(f'<div><dt>{esc(f["label"])}</dt><dd data-key="figure.{i}">{T(f"figure.{i}")}</dd></div>' for i, f in enumerate(story["figures"]))
    asks = [c["ask"] for c in on if c.get("ask")]
    about = [(w("page.about.file"), " / ".join(x for x in (source["file"], source["sheet"]) if x)), (w("page.about.rows"), w("page.about.rows_text", rows=f"{len({c[0] for c in q.cells[q.main]}):,}", cells=f"{len(q.cells[q.main]):,}")), *[(w("page.about.left_out"), t) for t in source["left_out"]],
             *([(w("page.about.repaired"), w("common.comma").join(source["repaired"]))] if source["repaired"] else []), *[(w("page.about.note"), n) for n in source["notes"]],
             (w("page.about.numbers"), w("page.about.numbers_text")), (w("page.about.words"), w(f"page.about.by.{story.get('by', 'rules')}") + (w("page.about.hand", n=len(hand)) if (hand := [k for k in story.get("hand", []) if k in blocks]) else "")), ("SHA-256", source["sha"])]
    meta = [f'<span class="made-up">{esc(w("page.made_up"))}</span>' if source["sample"] else "", esc(story.get("author", "")), f'<time>{esc(story.get("day", ""))}</time>' if story.get("day") else "", esc(w("page.source", file=source["file"]))]
    d3, script = (HERE / "d3.min.js").read_text("utf-8"), (HERE / "story.js").read_text("utf-8")
    hashes = " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in (d3, script))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    title = blocks["title"]["text"]
    return f"""<!DOCTYPE html>
<html lang="{esc(w.lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src {hashes}; img-src data:; base-uri 'none'; form-action 'none'">
<title>{esc(title)}</title>
<meta name="description" content="{esc(blocks['lead']['text'], quote=True)}">
<meta name="generator" content="ChartLantern">
<style>{(HERE / "story.css").read_text("utf-8")}</style>
</head>
<body>
<a class="skip" href="#text">{esc(w("page.skip"))}</a>
<div class="bar"><div class="wrap"><b>{esc(story.get("kicker") or w("page.kicker"))}</b><button type="button" class="plain" id="still" aria-pressed="false">{esc(w("page.still"))}</button></div></div>
<main id="text">
<header class="hero"><div class="wrap"><h1 data-key="title">{T("title").replace(chr(0x3000), "<br>")}</h1><p class="lead" data-key="lead">{T("lead")}</p><p class="meta">{"".join(m if m.startswith("<") else f"<span>{m}</span>" for m in meta if m)}</p>
{f'<dl class="figures">{figures}</dl>' if figures else ""}<p class="hint">{w("page.hint", number='<span class="n">' + esc(w("page.hint_number")) + "</span>")}</p></div>{'<div class="horizon" aria-hidden="true"></div>' if line else ""}</header>
{"".join(body)}
</main>
<footer class="after"><div class="wrap">
<section><h2>{esc(w("page.limits"))}</h2><p>{esc(w("page.limits_text"))}</p>{f"<ul>{''.join(f'<li>{esc(a)}</li>' for a in asks)}</ul>" if asks else ""}</section>
<section><h2>{esc(w("page.about"))}</h2><dl class="about">{"".join(f"<dt>{esc(a)}</dt><dd>{esc(b)}</dd>" for a, b in about)}</dl></section>
</div></footer>
<script type="application/json" id="story">{payload}</script>
<!-- D3 (https://d3js.org)
{(HERE / "d3.LICENSE.txt").read_text("utf-8").strip()}
-->
<script>{d3}</script>
<script>{script}</script>
</body>
</html>
"""
