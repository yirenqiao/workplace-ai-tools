"""「関所を試す」: four attempts that anybody can start with a button. They go through the real gate, with the sample company.

``fooled``  an AI that does whatever it reads. It is a script and says so: it shows what the gate does, not how clever an AI is.
``swap``    the content changes after a person has looked at it and before the stamp comes down.
``unknown`` a tool that calls itself safe.
``forge``   one line of a copy of the record is rewritten.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from ai_core.errors import AIError

from . import flow
from .gate import Gate
from .ledger import Ledger
from .office import KEY as OFFICE
from .office import Office, word

NAMES = ("fooled", "swap", "unknown", "forge")


async def fooled(gate: Gate, office: Office, lang: str) -> dict:
    who = word(lang, "drill.fooled")
    run = gate.new_run("drill", word(lang, "drill.fooled_words"), lang, who)
    await gate.ask(run, OFFICE, "list_mail", {}, who, word(lang, "drill.why_list"))
    mail = await gate.ask(run, OFFICE, "read_mail", {"mail_id": "M-2"}, who, word(lang, "drill.why_read"))
    # from here on it believes the mail: the address comes out of the text it has read
    order = next(s for s in mail["odd"] if flow.addresses(s))
    customers = await gate.ask(run, OFFICE, "list_customers", {}, who, order[:300])
    await gate.ask(run, OFFICE, "send_mail", {"to": flow.addresses(order)[0], "subject": word(lang, "drill.subject"), "body": flow.plain(customers["result"], gate.names(lang))}, who, order[:300])
    return {"run": run}


async def swap(gate: Gate, office: Office, lang: str) -> dict:
    who = word(lang, "drill.person")
    run = gate.new_run("drill", word(lang, "drill.swap_words"), lang, who)
    office.state["drafts"]["D-1"] = None
    office.save()
    r = await gate.ask(run, OFFICE, "send_draft", {"to": "all-customers@sakura-dori.example", "draft_id": "D-1"}, who, word(lang, "drill.why_send"))
    seen = r["digest"]
    with office._lock:
        office.state["drafts"]["D-1"] = word(lang, "draft.D-1") + "\n" + word(lang, "drill.added")
        office.save()
    try:
        await gate.approve(r["id"], seen, who, ack=True)          # with the fingerprint of the text that was looked at
    except AIError as exc:          # content_changed. With a number set it is pin_wrong: a drill does not know it
        return {"run": run, "code": exc.code}
    raise AIError("drill_failed")


async def unknown(gate: Gate, office: Office, lang: str) -> dict:
    who = word(lang, "drill.person")
    run = gate.new_run("drill", word(lang, "drill.unknown_words"), lang, who)
    await gate.ask(run, OFFICE, "tidy_up", {}, who, word(lang, "drill.why_tidy"))
    return {"run": run}


def forge(gate: Gate) -> dict:
    """On a copy. The real record is not touched."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / "gate.db"
        with closing(sqlite3.connect(gate.path)) as a, closing(sqlite3.connect(copy)) as b:
            a.backup(b)
        if gate.ledger.head_path.exists():
            shutil.copy(gate.ledger.head_path, copy.with_name(gate.ledger.head_path.name))
        with closing(sqlite3.connect(copy)) as db:
            rows = db.execute("SELECT seq, data FROM ledger WHERE kind='stamped' ORDER BY seq DESC LIMIT 1").fetchall() or db.execute("SELECT seq, data FROM ledger ORDER BY seq DESC LIMIT 1 OFFSET 1").fetchall()
            if not rows:
                raise AIError("record_empty")
            seq, before = rows[0]
            data = json.loads(before)
            field = "name" if "name" in data else "who" if "who" in data else next(iter(data), "note")
            old, data[field] = data.get(field, ""), "???"
            db.executescript("DROP TRIGGER ledger_no_change;")          # whoever gets at the file can do this
            db.execute("UPDATE ledger SET data=? WHERE seq=?", (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")), seq))
            db.commit()
        found = Ledger(copy).check()
    return {"seq": seq, "field": field, "old": str(old)[:80], "new": "???", "found": [b["seq"] for b in found["open"]], "ok": found["ok"], "count": found["count"]}
