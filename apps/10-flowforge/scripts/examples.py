"""Do the example sentences of the app work with a real model, in every language? The flow of the model has to do the same to the sample folder as the template.

    GENBA_AI_HOME=<folder with a model> python scripts/examples.py [en ja zh] [--all] [--save file]          (four are shown in the app, --all takes all eight)
"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

from ai_core.core import Core
from ai_core.errors import AIError

from flowforge import ai, engine, samples, words
from flowforge.space import Space

NOW = dt.datetime(2026, 12, 14, 9)


def what(r: engine.Result) -> list:
    return sorted([d["do"], d["from"], "" if d["do"] in ("write", "zip") else d["to"], (d.get("table") or {}).get("rows"), len(d.get("inside", []))] for d in r.deeds) + [[bool(r.notes)]]


core = Core("quality")
core.runtime.start("qwen3.5-4b")
right, total, seen, RAW, _shape = 0, 0, [], [], ai.shape
ai.shape = lambda raw, *a: (RAW.append(json.loads(json.dumps(raw))), _shape(raw, *a))[1]
try:
    for lang in [a for a in sys.argv[1:] if a in ("en", "ja", "zh")] or ("en", "ja", "zh"):
        root = Path(tempfile.mkdtemp()) / "s"
        samples.fill(root, NOW)
        for name in samples.TEMPLATES if "--all" in sys.argv else samples.TEMPLATES[:4]:
            want = engine.Run(samples.template(name, lang), Space(root), NOW, lang).work()
            total += 1
            try:
                got = ai.Draft(core).make(words.of(lang)(f"tpl.{name}_say"), Space(root), NOW.date(), lang)
            except AIError as exc:
                print(lang, name, exc.code, flush=True)
                continue
            seen.append({"lang": lang, "name": name, "raw": RAW[-1]})
            r = engine.Run(got["flow"], Space(root), NOW, lang).work()
            same = what(r) == what(want) and got["flow"]["schedule"] == samples.template(name, lang)["schedule"]
            right += same
            print(lang, name, "OK" if same else json.dumps([[(s["do"], s["when"], {k: v for k, v in s["set"].items() if v}) for s in got["flow"]["steps"]], got["flow"]["schedule"], r.error, what(r)], ensure_ascii=False)[:1800], flush=True)
finally:
    core.close()
print(f"{right} of {total}")
if "--save" in sys.argv:
    Path(sys.argv[sys.argv.index("--save") + 1]).write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
