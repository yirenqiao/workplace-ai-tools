"""Files to hand on: the papers as Word, the story as CSV, lists of addresses for a firewall, and the package of evidence."""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile

from . import __version__, report
from .desk import Desk, now


def harmless(v):
    """Text from a log is text from an attacker: a cell that begins like a formula gets a ' in front."""
    if isinstance(v, str):
        v = "".join(c for c in v if c in "\n\t" or ord(c) >= 32)
        if v[:1] in ("=", "+", "-", "@", "\t") and not re.fullmatch(r"-?\d[\d,.]*", v):
            return "'" + v
    return v


_HEAD = {"en": ["Time", "End", "Event", "Count", "Weight", "File", "Line", "Command (passwords covered)"], "ja": ["時刻", "終わり", "できごと", "件数", "重さ", "ファイル", "行", "命令（パスワードは伏せ字）"]}
_CHECK = {"en": "{n} addresses. Check that no staff, customers or suppliers are on this list before you use it.", "ja": "{n}件。社員や取引先の住所が入っていないか、確かめてから使ってください。"}
_READ_ME = {"en": ("Read me first.txt", "Evidence copy\r\n\r\n- Made: {now} (LogSentinel AI {version})\r\n- The folder logs holds the files exactly as they were read. sha256.txt holds the fingerprints taken at that moment.\r\n- Keep the logs on their own machines as well. This copy does not replace securing the machine itself.\r\n- The logs contain names and IP addresses of users. Be sure whom you give them to.\r\n"),
            "ja": ("はじめにお読みください.txt", "証拠の控え\n\n・作った日時：{now}（LogSentinel AI {version}）\n・logs の中は、読み込んだファイルそのままです。sha256.txt は、読み込んだときの指紋です。\n・もとの機器のログも、消さずに残してください。この控えは、機器そのものの保全の代わりにはなりません。\n・ログには、利用者の名前や住所（IPアドレス）が入っています。渡す相手を確かめてください。\n")}


def timeline(i: dict, logs: list[dict], lang: str = "en") -> bytes:
    lang, names, out = report.law(lang).LANG, {x["id"]: x["name"] for x in logs}, io.StringIO()
    w = csv.writer(out)
    w.writerow(_HEAD[lang])
    for s in i["steps"]:
        w.writerow([harmless(x) for x in (s["time"], s["end"] or "", report.sentence(s, lang), s["count"], s["weight"], names.get(s["log"], ""), s["line"], report.hide(s["params"].get("cmd", "")))])
    return out.getvalue().encode("utf-8-sig")


def blocklist(i: dict, form: str, lang: str = "en") -> bytes:
    """A proposal for a person to look through. Addresses inside the own network are left out: blocking them would hit one's own people."""
    from .read import is_inside
    ips = [ip for ip in i["who"] if re.fullmatch(r"[0-9a-f:.]+", ip) and not is_inside(ip)]
    head = f"# LogSentinel AI {now()}  {_CHECK[report.law(lang).LANG].replace('{n}', str(len(ips)))}"
    if form == "nginx":
        body = [head, *(f"deny {ip};" for ip in ips)]
    elif form == "windows":
        body = [head.replace("#", "rem", 1), *(f'netsh advfirewall firewall add rule name="LogSentinel {ip}" dir=in action=block remoteip={ip}' for ip in ips)]
    else:
        body = [head, *ips]
    return ("\r\n" if form == "windows" else "\n").join([*body, ""]).encode("utf-8")


def evidence(desk: Desk, key: str, lang: str = "en") -> bytes:
    """The original files with their fingerprints, the story and the papers. Whoever gets it can check that nothing was changed."""
    i, case, company, logs = desk.incident(key), desk.case(key), desk.company(), desk.logs()
    used = {s["log"] for s in i["steps"]}
    out, seen, sums = io.BytesIO(), set(), []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for x in logs:
            if x["id"] not in used:
                continue
            name, raw = desk.original(x["id"])
            base = name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)
            n = 2
            while name in seen:
                name, n = f"{n}_{base}", n + 1
            seen.add(name)
            z.writestr(f"logs/{name}", raw)
            sums.append(f"{x['sha']}  logs/{name}")
        z.writestr("sha256.txt", "\n".join([*sums, ""]))
        z.writestr("timeline.csv", timeline(i, logs, lang))
        law = report.law(lang)
        for kind in report.KINDS:
            z.writestr(f"{law.TITLE[kind]}.docx", report.word(kind, report.write(kind, i, case, company, logs, lang), company, lang))
        name, text = _READ_ME[law.LANG]
        z.writestr(name, text.replace("{now}", now()).replace("{version}", __version__).encode("utf-8-sig"))
        z.writestr("judgement.json", json.dumps({"program": f"LogSentinel AI {__version__}", "incident": i, "case": case}, ensure_ascii=False, indent=1))
    return out.getvalue()
