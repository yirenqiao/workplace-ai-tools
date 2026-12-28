"""One incident, one list of facts, four papers: for the engineer, for the boss, for the customers, and a draft for the authority.

All four are written from the same facts, so times and numbers cannot differ. What must not go to a reader is stopped by a check.
What stands in the papers depends on the law of the country: papers_uk (English, for every screen that is not Japanese) and papers_japan.
The program drafts, a person decides.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

from ai_core import verify
from ai_core.wordfile import Word

HERE = Path(__file__).resolve().parent
KINDS = ("tech", "boss", "customer", "form")


def law(lang: str):
    """The papers for a language of the screen."""
    from . import papers_japan, papers_uk
    return papers_japan if lang == "ja" else papers_uk


@lru_cache(maxsize=4)
def texts(lang: str) -> dict:
    return json.loads((HERE / "locales" / f"{lang}.json").read_text(encoding="utf-8"))


def say(lang: str, key: str, **p) -> str:
    text = texts(lang)[key]
    for k, v in p.items():
        text = text.replace("{" + k + "}", str(v))
    return text


# ---------------------------------------------------------------- small helpers
_SECRET = re.compile(r"(?i)((?:^|\s)-p)(?!\s|ath)(\S+)|((?:password|passwd|pwd|pass|secret|token|api_?key)\s*[=:]\s*)(\S+)|(/user:\S+\s+)(\S+)|(\bnet1?(?:\.exe)?\s+user\s+\S+\s+)(?!/)(\S+)|(://[^:/\s]+:)([^@/\s]+)(?=@)")


def hide(cmd: str) -> str:
    """A command as it may be shown: passwords inside it are covered."""
    return _SECRET.sub(lambda m: next(a for a in (m[1], m[3], m[5], m[7], m[9]) if a) + "****", cmd)


def size(n, lang: str = "en") -> str:
    n, units = float(n or 0), ("バイト", "KB", "MB", "GB") if lang == "ja" else (" bytes", " KB", " MB", " GB")
    for unit in units:
        if n < 1000 or unit == units[-1]:
            return f"{n:,.0f}{unit}" if unit == units[0] or n >= 100 else f"{n:,.1f}{unit}"
        n /= 1000
    return ""


def sentence(s: dict, lang: str = "en") -> str:
    """A step of the story in words."""
    p, comma, unknown = dict(s["params"]), *(("、", "（不明）") if lang == "ja" else (", ", "(unknown)"))
    if "cats" in p:
        p["cats"] = comma.join(say(lang, f"cat.{c}") for c in p["cats"]) or say(lang, "cat.none")
    if "cat" in p:
        p["cat"] = say(lang, f"cat.{p['cat']}")
    if "bytes" in p:
        p["bytes"] = size(p["bytes"], lang)
    if "size" in p:
        p["size"] = size(p["size"], lang) if int(p["size"]) >= 0 else unknown.strip("（）()")
    code = s["code"]
    if code == "cmd":
        return say(lang, "step.cmd", deed=say(lang, f"deed.{p['deed']}"), cmd=hide(p["cmd"])[:200])
    for k in ("user", "host", "ip", "name", "group", "as", "path", "to", "port", "text"):
        p.setdefault(k, unknown)
    return say(lang, f"step.{code}", **p | {"n": f"{p['n']:,}" if isinstance(p.get("n"), int) else p.get("n", ""), "count": f"{s['count']:,}"})


def reason(code: str, p: dict, lang: str = "en") -> str:
    q = dict(p)
    if "cat" in q:
        q["cat"] = say(lang, f"cat.{q['cat']}")
    for k in ("size", "usual"):
        if k in q and code in ("file_fetched", "other_answer"):
            q[k] = size(q[k], lang)
    if "hour" in q and lang == "en":
        q["hour"] = f"{q['hour']:02d}"
    return say(lang, f"proof.{code}", **q)


# how much a step has to weigh before a person who is no engineer hears of it; the words stand in the papers
def deeds(i: dict, lang: str = "en") -> list[str]:
    """What the intruder did, in plain words and in order, each thing once."""
    plain, out = law(lang).PLAIN, []
    for s in i["steps"]:
        code, w = s["code"], s["weight"]
        key = {"user_added": "new_user", "service_installed": "stay", "task_created": "stay", "cron_edit": "stay", "password_reset": "password_set", "password_changed": "password_set"}.get(code, code)
        if code == "cmd":
            key = s["params"]["deed"] if w >= 4 else ""
        elif code == "group_added":
            key = "new_admin" if w >= 8 else ""
        elif code == "traffic" and w < 6:
            key = ""
        t = plain.get(key, "").replace("{bytes}", size(s["params"].get("bytes"), lang))
        if t and t not in out:
            out.append(t)
    return out


_PERSON = re.compile(r"(?i)customers?\b|clients?\b|member|employee|staff|personnel|applica(?:nt|tion)s?\b|candidate|recruit|patient|clinic|recalls?\b|appointment|pupil|student|tenant|resident|donor|volunteer|guest|visitor|attend|delegate|subscriber|\bsubs\b|newsletter|mailing|card.list|invitation|sign-?ups?\b|contacts\b|contact.(?:list|detail|sheet)s?|next of kin"
                     r"|pay(?:roll|slip)|salar(?:y|ies)|\bwages|pension|sick|absence|\brotas?\b|timesheet|apprais|disciplin|grievance|warning|settlement.agreement|redundan|\bnames\b|starters|leavers|first.aid(?:ers|.certif)|menu.choices|allerg|dietary|(?<![a-z])(?:CV|P45|P60|P11D|DBS|NINO|GDPR|HR)s?(?![a-z])|\b(?:Mr|Mrs|Ms|Miss)\b|passport|licen[cs]e.checks?|driving.?licen[cs]e|right.to.work|national.insurance|bank.details|reg(?:istration)?.numbers?|permits"
                     r"|expense.?claims?|bonus|emergency|key.?holders?|responses|enquir|consent|signature|carers?\b|delivery drivers|drivers.?hours|apprentice|trainee|interview.?notes|references?\b|famil(?:y|ies)|\bbirths?|loyalty|raffle|sponsor|outlook|mailbox|\.(?:pst|ost|msg|eml)$|address|phone.?(?:number|list|book)|birthday|medical|accident.?book|recording|cctv|personal|user_?list|logins?\b|passwords?|complaint"
                     r"|名簿|顧客|得意先|会員|社員|従業員|個人|マイナンバー|番号台帳|給与|給料|履歴書|住所|連絡先|年賀|患者|カルテ|生徒|児童|契約者")
_NO_PERSON = re.compile(r"(?i)polic(?:y|ies)|template|blank|budget|\bcosts?\b|chart|summary|slides|risk.assessment|procedure|guide(?:lines)?\b|handbook|\bmenu|\bterms\b|conditions|\brules\b|constitution|questions|leaflet|flyer|poster|adverts?\b|equipment|holidays\b.*\d{4}|brochure|catalogue|\blogo|\.(?:msi|exe|dll|dwg|ai|css|js)$")
_SURELY = re.compile(r"(?i)apprais|disciplin|grievance|redundan|sick|medical|pay(?:roll|slip)|salar|bank.details|passport|menu.choices")          # about people even if the name says summary or template

def hints(i: dict) -> list[str]:
    """Names of files and tables in the intruder's steps that sound like data about people. A hint for the person who has to find out, no finding."""
    out = []
    for s in i["steps"]:
        p = s["params"]
        for text in [*p.get("files", []), p.get("file", ""), p.get("path", "") if s["code"] == "download" else "", *(re.split(r"[\s\"';,]+", p.get("cmd", "")) if s["code"] == "cmd" else [])]:
            parts = [x.strip() for x in re.split(r"[\\/]", str(text)) if x.strip()]
            if not parts or _NO_PERSON.search(str(text)) and not _SURELY.search(str(text)):
                continue
            if "." not in parts[-1] and (s["code"] != "cmd" or len(parts[-1]) < 4):          # a folder: its files follow
                continue
            name = parts[-1] if _PERSON.search(parts[-1]) else "\\".join(parts[-2:]) if len(parts) > 1 and s["code"] != "cmd" and _PERSON.search("\\".join(parts[-3:-1])) else ""
            if name and len(name) < 80 and name not in out:
                out.append(name)
        if s["code"] == "cmd" and s["params"]["deed"] == "read_db" and "DB" not in out:
            out.append("DB")
    return out[:8]


# ---------------------------------------------------------------- what to do now
def todo(i: dict, facts: dict, lang: str = "en") -> list[dict]:
    """Advice in the order of urgency: first keep the traces and stop the intruder, then tell those who have to know (this part depends on the country)."""
    if i["got"] not in ("yes", "maybe"):
        return [{"code": c} for c in (["block_ip", "strong_login"] if i["kind"].endswith("guess") else ["update_site", "block_ip"])]
    out = ["keep_logs", "no_reboot", "disconnect"]
    if i["accounts"]:
        out.append("lock_account")
    if i["kind"] in ("webshell", "web_attack"):
        out.append("stop_site")
    if i["kind"] == "exposed_file":
        out += ["take_down", "change_secrets"]
    if any(s["code"] == "cmd" and s["params"]["deed"] in ("read_settings", "dump_passwords", "read_db", "crack") for s in i["steps"]):
        out.append("change_secrets")
    if i["who"]:
        out.append("block_ip")
    return [{"code": c} for c in dict.fromkeys([*out, "tell_boss", "ask_expert", "check_backup", *law(lang).tell(facts)])]


# ---------------------------------------------------------------- the papers
def slot(kind: str, lang: str) -> str:
    """Where the text that a person changed is kept: each language has its own."""
    return kind if law(lang).LANG == "ja" else f"{kind}.en"


def write(kind: str, i: dict, case: dict, company: dict, logs: list[dict], lang: str = "en") -> str | list[dict]:
    paper = getattr(law(lang), kind)
    if kind in ("boss", "customer"):
        return case["reports"].get(slot(kind, lang)) or paper(i, case, company)
    return paper(i, case, company, logs)


# ---------------------------------------------------------------- what must not stand in a paper
_VERSION = re.compile(r"(?i)\b(?:apache|nginx|php|wordpress|joomla|drupal|magento|openssh|openvpn|forti(?:os|gate|net)|cisco asa|sonicwall|citrix|vmware|esxi|iis|windows(?: server)?|exchange(?: server)?|sql server|sharepoint|tomcat|mysql|log4j)\s*/?\s*(?:version )?v?\d[\d.]*|\bversion \d+(?:\.\d+)+|\bport \d{2,5}\b|\bCVE-\d{4}-\d+")


def check(kind: str, text: str, i: dict, case: dict, company: dict, lang: str = "en") -> list[dict]:
    """Reads a paper before it leaves: secrets of the company, claims that nobody has checked, words that the reader does not know, other numbers than the facts."""
    out, f, own = [], case["facts"], law(lang)

    def tell(code: str, word: str, **p) -> None:
        if not any(x["code"] == code and x["word"] == word for x in out):
            out.append({"code": code, "word": word, **p})
    if kind == "customer":
        for m in re.finditer(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\d)|(?<![\w:])(?:[0-9a-fA-F]{1,4}:){3,}[0-9a-fA-F:]+", text):
            tell("address", m[0])
        for h in i["hosts"]:
            if len(h) >= 3 and re.search(rf"(?i)(?<![\w-]){re.escape(h)}(?![\w-])", text):
                tell("host", h)
        for a in i["accounts"]:
            if len(a) >= 3 and re.search(rf"(?i)(?<![\w.@-]){re.escape(a)}(?![\w@-])", text):
                tell("account", a)
        for m in re.finditer(r"(?<![\w:/.])/(?:[\w.-]+/)+[\w.-]*|[A-Za-z]:\\[\w\\.-]+|\\\\[\w.-]+\\[\w\\$.-]*|\b[\w-]+\.(?:php|aspx?|jsp|log|conf|sql|exe|ps1|bak|xlsx?|docx?|pptx?|csv|pdf|zip|7z|rar|mdb|accdb|pst|msg)\b", text):
            tell("path", m[0])
        for m in _VERSION.finditer(text):
            tell("version", m[0])
        for m in own.BLAME.finditer(text):
            tell("blame", m[0])
    if kind in ("customer", "boss") and f.get("personal") != "no":
        for m in own.unproven(text):
            tell("unproven", m)
    if kind in ("customer", "boss"):
        for found, better in own.hard_words(text.replace(company.get("name") or "\0", " ")):
            tell("jargon", found, better=better)
        fresh = {**case, "reports": {}}
        known = [own.boss(i, fresh, company), own.customer(i, fresh, company), json.dumps(f, ensure_ascii=False), json.dumps(company, ensure_ascii=False), *own.acts(case), f"{i['lines']} {i['addresses']}"]
        for n in verify.check_numbers(re.sub(r"\d{1,3}(?:\.\d{1,3}){3}", " ", text), known):          # addresses have an alarm of their own
            tell("number", n["number"])
    if kind == "customer" and (m := own.OPEN.search(text)):
        tell("open", m[0])
    return out


# ---------------------------------------------------------------- Word
def word(kind: str, body: str | list[dict], company: dict, lang: str = "en") -> bytes:
    own, mark = law(lang), law(lang).HEAD
    w = Word(own.FACE, own.TITLE[kind], company.get("name") or "LogSentinel AI")
    w.heading(own.TITLE[kind], 0)
    if kind != "customer":
        w.paragraph(own.made(company, dt.date.today()))
    if isinstance(body, str):
        for line in body.split("\n"):
            if line.startswith(mark):
                w.heading(line[len(mark):].strip(), 2)
            else:
                w.paragraph(line)
    else:
        for b in body:
            if "h" in b:
                w.heading(b["h"], 2)
            elif "p" in b:
                w.paragraph(b["p"])
            elif "ul" in b:
                for x in b["ul"]:
                    w.paragraph(own.BULLET + x)
            else:
                w.table(b["head"], [[str(c) for c in r] for r in b["rows"]], b.get("widths") or [4.4, 12.6])
    w.paragraph("")
    if kind != "customer":
        w.paragraph(own.FOOT)
    return w.save()
