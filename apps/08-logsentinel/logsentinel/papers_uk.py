"""The papers for the United Kingdom, in English: used for every screen that is not Japanese.

Articles 33 and 34 of the UK GDPR: the regulator hears of a breach within 72 hours after the firm became aware of it, unless a risk to people is unlikely;
the people concerned are told without undue delay when the risk to them is high; every breach is written down, reported or not. Read on legislation.gov.uk on
28 December 2026. The regulator is the Information Commission since 30 September 2026 and is still called the ICO.
"""
from __future__ import annotations

import datetime as dt
import re

from .read import UK, in_zone, is_inside
from .report import deeds, hints, reason, say, sentence, texts, todo

LAW, LANG, FACE, HEAD, BULLET = "uk", "en", "Calibri", "# ", "- "
LINKS = {"ask_expert": "https://www.ncsc.gov.uk/schemes/cyber-incident-response/find-a-provider", "tell_ico": "https://ico.org.uk/for-organisations/report-a-breach/", "tell_police": "https://www.reportfraud.police.uk/", "tell_ncsc": "https://www.gov.uk/report-cyber", "form": "https://ico.org.uk/for-organisations/report-a-breach/"}
TITLE = {"tech": "Security incident - technical report", "boss": "Security incident - briefing for management", "customer": "Security incident - notice to customers (draft)", "form": "Security incident - notes for the ICO breach report"}
FOOT = "Drafted by LogSentinel AI from the logs. A person has to check the facts and decide what is sent to whom. This is not legal advice."


def made(company: dict, day: dt.date) -> str:
    return ", ".join(x for x in (company.get("name"), f"written on {_day(day)}") if x)


def when(iso: str, short: bool = False) -> str:
    t = dt.datetime.fromisoformat(iso)
    return f"{t.day} {t:%B}{'' if short else f' {t.year}'}, {t:%H:%M}"


def _day(d: dt.date) -> str:
    return f"{d.day} {d:%B %Y}"


# what an engineer calls by its name, for people who are no engineers
WAY = {"password": "with a password they had guessed", "stolen_account": "with the account of a member of staff", "webshell": "through a weak spot in our website", "web_attack": "through a weak spot in our website"}
TYPE = {"password": "Unauthorised access (a password was guessed)", "stolen_account": "Unauthorised access (a genuine account was misused)", "webshell": "Unauthorised access (weakness in a web application, program for remote control planted)", "web_attack": "Unauthorised access (attack on a web application)",
        "exposed_file": "Unauthorised access (a file left in public reach was downloaded)", "inside": "Suspected unauthorised access (unusual activity on an internal machine)"}
PLAIN = {"erase_logs": "tried to delete the logs", "erase_backups": "tried to delete the backups", "stop_guard": "tried to switch off the virus protection or firewall", "new_user": "created a new user account", "new_admin": "gave an account administrator rights", "password_set": "changed a password",
         "stay": "left a way to come back later", "dump_passwords": "tried to read stored passwords", "read_db": "read from the database", "send_out": "tried to send data outside", "pack": "packed files into one", "reverse_shell": "opened a way for remote control", "fetch_tool": "fetched another tool from outside",
         "hidden_command": "ran a disguised command", "remote_run": "worked on another machine from there", "crack": "tried to crack passwords", "read_settings": "read a settings file", "scan_inside": "looked for other machines on our network", "list_users": "looked at the list of users",
         "log_cleared": "cleared the log", "defender_off": "switched off the virus protection", "malware": "brought a harmful program, which the virus protection found", "share": "opened files in a shared folder", "download": "downloaded files", "config_changed": "changed the settings of a network device", "traffic": "sent a large amount of data outside ({bytes})"}
# what is written about a thing that was done; the button on the page says it as an order
DONE = {"keep_logs": "Copied the logs", "no_reboot": "Left the machine switched on, so that no traces are lost", "disconnect": "Took the machine off the network", "lock_account": "Locked the accounts", "stop_site": "Took the website down", "take_down": "Moved the file out of public reach", "change_secrets": "Changed the passwords that may have been read",
        "block_ip": "Blocked the attacker's addresses", "strong_login": "Turned on two-step verification", "update_site": "Updated the website", "tell_boss": "Told the person in charge", "ask_expert": "Asked a specialist company to investigate", "check_backup": "Checked the backups", "record_breach": "Wrote the breach down in our own register",
        "tell_ico": "Reported to the ICO", "tell_police": "Reported to the police (Report Fraud)", "tell_ncsc": "Reported to the NCSC", "tell_insurer": "Told the insurer", "tell_customer": "Told customers and partners"}
# the same for customers: only what was really recorded
_FOR_CUSTOMERS = {"disconnect": "We have taken the affected system off our network.", "stop_site": "We have taken our website down for now.", "take_down": "We have removed the file from public reach.", "lock_account": "We have locked the accounts that were misused.", "change_secrets": "We have changed the passwords that may have been read.",
                  "keep_logs": "We have secured the records that show what happened.", "ask_expert": "We have asked a specialist company to investigate.", "tell_ico": "We have reported the incident to the Information Commission (ICO).", "tell_police": "We have reported it to the police.", "tell_ncsc": "We have reported it to the National Cyber Security Centre."}


# ---------------------------------------------------------------- deadlines
def deadlines(facts: dict) -> dict | None:
    """72 hours after the firm became aware of it, by the clock: the law makes no exception for nights, weekends or holidays."""
    if facts.get("personal") not in ("yes", "unsure") or not facts.get("noticed"):
        return None
    end = (in_zone(dt.datetime.fromisoformat(facts["noticed"]), UK) + dt.timedelta(hours=72)).astimezone(UK)
    return {"from": facts["noticed"], "ico": end.isoformat(), "risk": facts.get("risk") or ""}


def tell(facts: dict) -> list[str]:
    """Who has to know. Sources: UK GDPR, articles 33 and 34, and the NCSC's advice for organisations that are under attack."""
    personal, risk = facts.get("personal") in ("yes", "unsure"), facts.get("risk")
    return [*(["record_breach"] if personal else []), *(["tell_ico"] if personal and risk != "unlikely" else []), "tell_police", "tell_ncsc", "tell_insurer", *(["tell_customer"] if personal and risk != "unlikely" else [])]


# ---------------------------------------------------------------- the papers
def _open(i: dict, facts: dict) -> list[str]:
    """What nobody knows yet. Said openly in every paper."""
    out = []
    if facts.get("personal") in (None, "", "unsure"):
        out.append("Whether personal data of customers or staff was seen or taken")
    if i["got"] == "maybe":
        out.append("Whether this really was an intruder, or work done by our staff or a contractor")
    if i["kind"] == "stolen_account":
        out.append("How somebody else came by the account and its password")
    if i["kind"] in ("webshell", "web_attack") and not facts.get("cause"):
        out.append("Which program on the website was used, and which weak spot in it")
    if i["kind"] == "webshell":
        out.append("What was in the data that was sent to the site (an access log does not keep it)")
    return [*out, "What happened on machines, and at times, for which there are no logs"]


def acts(case: dict) -> list[str]:
    out = []
    for a in case["acts"]:
        done = DONE.get(a["code"]) or (say(LANG, f"act.{a['code']}") if a["code"] != "other" and f"act.{a['code']}" in texts(LANG) else "")
        out.append(f"{when(a['at'], True)}: {done}{' - ' if done and a['note'] else ''}{a['note']}")
    return out


def _sure(i: dict) -> str:
    sure = i["got"] == "yes"
    if i["kind"] == "exposed_file":
        return f"a file that had been left on our website {'was' if sure else 'may have been'} downloaded by somebody outside the company"
    if i["kind"] == "inside":
        return "things were done on one of our own machines that nobody has explained yet. It may have been an intruder"
    return f"somebody from outside {'got' if sure else 'may have got'} into our systems {WAY[i['kind']]}"


def _list(items) -> list[str]:
    return [BULLET + x for x in items]


PERSONAL = {"yes": "Data about customers or staff is involved.", "unsure": "It is possible that personal data is involved. We are checking.", "no": "We have checked: no personal data is involved."}
RISK = {"unlikely": "Harm to the people concerned is unlikely.", "likely": "Harm to the people concerned is likely.", "high": "The risk to the people concerned is high."}


def boss(i: dict, case: dict, _company: dict) -> str:
    f = case["facts"]
    if i["got"] not in ("yes", "maybe"):
        return "\n".join(["# In one sentence", f"We were attacked from outside between {when(i['start'], True)} and {when(i['end'], True)}. The logs show no sign that anybody got in.", "", "# Figures", f"- Addresses the attacks came from: {i['addresses']:,}", f"- Log lines: {i['lines']:,}", "",
                          "# What we are doing", *_list(acts(case) or ["We keep watching the logs."]), "", "# Decisions needed", "- None at present."])
    did, end, start = deeds(i), deadlines(f), dt.datetime.fromisoformat((i["entry"] or i["steps"][0])["time"])
    ask = ["Keep the affected machine off the network (some work cannot be done meanwhile)", "Hire a specialist company to investigate (this costs money)"]
    if f.get("personal") != "no":
        ask.append("Who assesses the risk to people and reports to the ICO, and who tells customers and partners, and when")
    ask.append("Report the crime to the police (Report Fraud) and tell our insurer")
    seen = ["the database" if h == "DB" else h for h in hints(i)]
    out = ["# In one sentence", f"At about {start:%H:%M} on {_day(start)}, {_sure(i)}.", "",
           "# What happened", f"- We noticed it on: {when(f['noticed']) if f.get('noticed') else '[date and time]'}", *([f"- The intruder {'then ' if n else ''}{x}" for n, x in enumerate(did[:8])] or ["- The logs do not show what was done afterwards."]), "",
           "# What it affects", f"- Personal data: {PERSONAL.get(f.get('personal') or '', 'We are still checking.')}{' Kinds of data: ' + str(f['data']) + '.' if f.get('data') else ''}{' ' + RISK[f['risk']] if f.get('risk') in RISK and f.get('personal') != 'no' else ''}",
           *([f"- Opened by the intruder: {', '.join(seen)} (please check whether personal data is in it)"] if seen and f.get("personal") in (None, "", "unsure") else []), *([f"- People concerned: {f['people']}"] if f.get("people") else []), f"- Our business: {f.get('business') or 'We are still checking.'}", "",
           "# What we do not know yet", *_list(_open(i, f)), "", "# What has been done", *_list(acts(case) or ["Nothing has been recorded yet."]), "", "# Decisions needed", *[f"{n}. {x}" for n, x in enumerate(ask, 1)]]
    if end:
        due = f"{dt.datetime.fromisoformat(end['ico']):%A} {when(end['ico'])}"
        out += ["", "# Deadline (UK GDPR)", *([f"- We judge a risk to people to be unlikely. Then no report to the ICO is needed, but the breach and the reasons for this judgement have to be written down. If that changes, the report is due by {due}."] if end["risk"] == "unlikely" else
                [f"- Report to the ICO: by {due}, 72 hours after we noticed it. Nights and weekends count. It is not needed only if a risk to people is unlikely.", "- What is not known by then may follow later.", f"- {'The risk to people is high, so they have to be told' if end['risk'] == 'high' else 'If the risk to people is high, they have to be told as well,'} without undue delay."])]
    return "\n".join([*out, "", "# Next update", f"- {f.get('next') or '[date and time]'}"])


def customer(i: dict, case: dict, company: dict) -> str:
    f, sure, left = case["facts"], i["got"] == "yes", i["kind"] == "exposed_file"
    name, data = company.get("name") or "[name of the company]", str(f.get("data") or "")
    t = dt.datetime.fromisoformat((i["entry"] or i["steps"][0])["time"])
    noticed = _day(dt.datetime.fromisoformat(f["noticed"])) if f.get("noticed") else "[date]"
    what = f"a file that should not have been public {'was' if sure else 'may have been'} downloaded from our website by somebody outside our company" if left else f"somebody outside our company {'gained' if sure else 'may have gained'} access to one of our systems without permission"
    out = ["[date]", "", "Dear customer,", "", f"Security incident at {name}", "", f"We are writing to tell you that {what}. We are sorry about this and for any worry it causes you.", "Our investigation is still going on. This is what we know today.", "",
           "# What happened", f"- {_day(t)}: {'the file was downloaded' if left and sure else 'the file may have been downloaded' if left else 'unauthorised access to our system' if sure else 'possible unauthorised access to our system'}", f"- {noticed}: we noticed it and began to investigate", "", "# Your information"]
    if f.get("personal") == "yes":
        out.append(f"- This information {'could be seen by the person who got in' if sure and not left else 'was in the file' if sure else 'may have been seen'}: {data or '[kinds of information]'}")
        if f.get("people"):
            out.append(f"- People concerned: {f['people']}")
    elif f.get("personal") == "no":
        out.append("- We have checked, and no information about our customers is involved.")
    else:
        out.append("- We do not know yet whether information about our customers is involved. We are checking and will tell you as soon as we know.")
    if f.get("personal") != "no":
        out += ["", "# What this could mean for you", f"- {f.get('effects') or ('Somebody could use this information' if f.get('personal') == 'yes' else 'If information about you is involved, somebody could use it') + ' to send you fake messages that look genuine, or to call you and pretend to be us.'}"]
    done = [_FOR_CUSTOMERS[a["code"]] for a in case["acts"] if a["code"] in _FOR_CUSTOMERS]
    out += ["", "# What we are doing", *_list(dict.fromkeys(done) or ["[what has been done]"]), "", "# What you can do"]
    if re.search(r"(?i)\bcards?\b|\bbank|account number|sort code", data):
        out.append("- Check your bank and card statements for payments you do not know. If you find one, call your bank at once.")
    if re.search(r"(?i)password", data):
        out.append("- If you use the same password anywhere else, change it there too.")
    out += ["- Be careful with unexpected calls, e-mails and texts that mention us. We will never ask you for a password or a card number.", "- You can forward a suspicious e-mail to report@phishing.gov.uk, a service of the National Cyber Security Centre.", "",
            "# What happens next", f"- We will write to you again{' by ' + f['next'] if f.get('next') else ''} with what the investigation has found.", "", "# Questions", f"{name}, {company.get('department') or '[department]'}", f"Phone: {company.get('phone') or '[phone number]'}", f"E-mail: {company.get('mail') or '[e-mail address]'}"]
    return "\n".join(out)


def tech(i: dict, case: dict, _company: dict, logs: list[dict]) -> list[dict]:
    names, f = {x["id"]: x["name"] for x in logs}, case["facts"]
    found = {"yes": "File taken (shown by the logs)" if i["kind"] == "exposed_file" else "Got in (shown by the logs)", "maybe": "Perhaps got in", "watch": "No success shown, but something reacted", "no": "No sign that anybody got in"}[i["got"]]
    out: list[dict] = [{"h": "Summary"}, {"head": [], "rows": [["Finding", found], ["Kind", TYPE.get(i["kind"]) or say(LANG, f"kind.{i['kind']}")], ["First line", when(i["start"])], ["Way in", f"{when(i['entry']['time'])}: {sentence(i['entry'])}" if i["entry"] else "-"], ["Last line", when(i["end"])], ["Noticed", when(f["noticed"]) if f.get("noticed") else "[not filled in]"],
                       ["Machines", ", ".join(i["hosts"]) or "-"], ["Accounts", ", ".join(i["accounts"]) or "-"], ["Log lines involved", f"{i['lines']:,}"]]}, {"h": "Reasons for this finding"}, {"ul": [reason(c, p) for c, p in i["reasons"]]}]
    rows = [[when(s['time'], True) + dt.datetime.fromisoformat(s['time']).strftime(':%S'), sentence(s) + (f" (x{s['count']:,})" if s["count"] > 1 and s["code"] not in ("tries", "looked_for_holes", "browsed") else ""), f"{names.get(s['log'], '?')}, line {s['line']:,}"] for s in i["steps"][:250]]
    out += [{"h": "Timeline"}, {"head": ["Time", "Event", "Evidence"], "rows": rows, "widths": [3.6, 9.0, 4.4]}]
    if len(i["steps"]) > 250:
        out.append({"p": f"There are {len(i['steps']) - 250:,} more (the CSV file has all of them)."})
    marks = [["IP addresses", "\n".join(i["who"][:40]) + (f"\nand {len(i['who']) - 40} more" if len(i["who"]) > 40 else "")]] if i["who"] else []
    if i["agents"]:
        marks.append(["Browser names given", "\n".join(a[:150] for a in i["agents"])])
    paths = list(dict.fromkeys(s["params"]["path"] for s in i["steps"] if s["params"].get("path") and s["weight"] >= 4))
    if paths:
        marks.append(["Paths used", "\n".join(paths[:20])])
    if marks:
        out += [{"h": "Indicators of compromise"}, {"head": [], "rows": marks}]
    out += [{"h": "Not known yet"}, {"ul": _open(i, f)}, {"h": "To do now"}, {"ul": [f"{say(LANG, 'act.' + x['code'])}: {say(LANG, 'act.' + x['code'] + '_why')}" for x in todo(i, f)[:9]]}, {"h": "Done"}, {"ul": acts(case) or ["Nothing has been recorded yet."]},
            {"h": "Logs examined (fingerprints of the originals)"}, {"head": ["File", "Period", "SHA-256"], "rows": [[x["name"], f"{when(x['info']['first'], True)} to {when(x['info']['last'], True)}" if x["info"].get("first") else "", x["sha"]] for x in logs], "widths": [4.6, 4.6, 7.8]}]
    holes = [f"{x['name']}: {when(a, True)} to {when(b, True)}" for x in logs for a, b in x["info"].get("gaps", [])]
    return out + ([{"h": "Gaps in the logs"}, {"ul": holes}] if holes else [])


def form(i: dict, case: dict, company: dict, _logs: list[dict]) -> list[dict]:
    """What a report to the ICO has to contain: article 33(3) of the UK GDPR, letters (a) to (d), and what the ICO's own form asks besides."""
    f, blank, entry, end = case["facts"], "[not filled in]", i["entry"] or i["steps"][0], deadlines(case["facts"])
    story = "\n".join(f"{when(s['time'], True)}: {sentence(s)}" for s in i["steps"] if s["weight"] >= 5)[:3500]
    done, told = acts(case), {a["code"] for a in case["acts"]}
    yes = lambda code, name: f"{name}: {'yes' if code in told else 'no, not yet'}"          # noqa: E731
    plan = {"done": "done or under way", "planned": "planned", "thinking": "being considered", "none": "not planned"}
    rows = [["The report", "First or later report", "First report. More will follow as the investigation goes on (article 33(4) allows this)."], ["The report", "Due by", when(end["ico"]) if end else blank], ["The report", "If it is sent later than 72 hours: why", "[fill in only if it is late]"],
            ["Your organisation", "Name", company.get("name") or blank], ["Your organisation", "ICO registration number", company.get("ico") or blank], ["Your organisation", "Address", company.get("address") or blank],
            ["(b) Contact", "Data protection officer or other person to ask", ", ".join(x for x in (company.get("person"), company.get("department")) if x) or blank], ["(b) Contact", "Phone, e-mail", ", ".join(x for x in (company.get("phone"), company.get("mail")) if x) or blank],
            ["(a) What happened", "When it happened", when(entry["time"])], ["(a) What happened", "When you became aware of it", when(f["noticed"]) if f.get("noticed") else blank], ["(a) What happened", "How you found out", "By examining our logs."], ["(a) What happened", "Kind of breach", TYPE.get(i["kind"], blank)],
            ["(a) What happened", "What the logs show", story or blank], ["(a) What happened", "Systems affected", f.get("systems") or ", ".join(i["hosts"]) or blank], ["(a) What happened", "Cause", f.get("cause") or "Still being investigated."],
            ["(a) The data", "Kinds of personal data", f.get("data") or blank], ["(a) The data", "People concerned: how many, and who (customers, staff ...)", f.get("people") or "Not known yet."], ["(a) The data", "Records concerned: how many", f.get("records") or "Not known yet."],
            ["(c) Consequences", "What could happen to the people concerned", f.get("effects") or blank], ["(c) Consequences", "How likely that is", RISK.get(f.get("risk") or "", "Not assessed yet.")],
            ["(d) Measures", "What has been done", "\n".join(done) or blank], ["(d) Measures", "Investigation by specialists", plan.get(f.get("expert") or "", "done or under way" if "ask_expert" in told else blank)], ["(d) Measures", "What will be done so that it does not happen again", "[not filled in]"],
            ["Others", "Told about it", "\n".join([yes("tell_customer", "The people concerned"), yes("tell_police", "Police (Report Fraud)"), yes("tell_ncsc", "NCSC")])]]
    out: list[dict] = [{"p": "Notes to copy from. The report itself is made on the ICO's website; this program sends nothing."}, {"head": ["Part", "Item", "What to write"], "rows": rows, "widths": [3.0, 4.6, 9.4]}]
    if marks := [x for x in i["who"][:15] if not is_inside(x)]:
        out += [{"h": "If the ICO, the NCSC or the police ask for technical details"}, {"head": [], "rows": [["IP addresses", "\n".join(marks)], ["Logs", "The list of the logs with their fingerprints is in the technical report."]]}]
    return out


# ---------------------------------------------------------------- what must not stand in a paper
OPEN = re.compile(r"\[[a-z][^\]\n]{2,60}\]")
JARGON = {r"SQL injections?": "an attack through an input field", r"cross[- ]site scripting|XSS": "an attack through our website", r"(?:remote )?code execution|RCE": "a way to run programs from outside", r"web ?shells?": "a program for remote control", r"back ?doors?": "a hidden way in", r"brute[- ]forc(?:e|ed|ing)": "trying many passwords",
          r"credential stuffing": "trying passwords stolen elsewhere", r"credentials?": "passwords", r"(?:multi|two)[- ]factor authentication|[M2]FA": "a second check at login", r"privilege(?:d accounts?| escalation)|domain admins?(?:istrators?)?": "administrator rights", r"payloads?": "harmful data", r"reverse shells?": "a way for remote control",
          r"command[- ]and[- ]control|C2": "the attacker's own server", r"indicators? of compromise|IOCs?|TTPs?": "traces of the attack", r"lateral(?:ly)? mov(?:ement|ed)|mov(?:ed|ing) laterally": "going on to other machines", r"forensics?(?:ally)?": "an investigation by specialists", r"RDP": "remote desktop", r"SSH|VPN": "remote access",
          r"malware|trojans?|rootkits?": "harmful software", r"exploit(?:s|ed|ing|ation)?": "using a weak spot", r"vulnerabilit(?:y|ies)|zero[- ]days?": "a weak spot", r"(?:un)?patch(?:es|ed|ing)?": "updates", r"(?:directory|path) traversal": "reading files that are not meant for visitors", r"exfiltrat\w+": "copied out", r"threat actors?": "the attacker",
          r"end-?points?": "computers", r"hash(?:es|ed|ing)?|salted": "fingerprints of data", r"SIEM|SOC|EDR|XDR|IDS": "our monitoring", r"Active Directory|domain controllers?": "our user directory", r"pen(?:etration)?[- ]?tests?(?:ing)?": "a security test", r"DDoS|denial[- ]of[- ]service": "a flood of requests", r"tokens?|certificates? (?:re)?issued|(?:TLS|SSL)(?: certificates?)?|encryption keys?": "keys of our systems", r"servers?? logs?|audit logs?|log files?": "our records", r"firmware|hypervisors?|kernel|middleware|API(?:s| keys?)?|subnets?|prox(?:y|ies)|host ?names?|registry|tenants?|on-?prem(?:ises)?": "a part of our systems",
          r"attack (?:vectors?|surface)|foothold|persistence|dwell time|botnets?|beacon(?:s|ing)?|spoof(?:ed|ing)?|social engineering|enumerat\w+|escalat\w+ (?:their |its )?(?:privileges|rights)": "how the attacker worked", r"telemetry|triage|remediat\w+|quarantin\w+|sandbox\w*|harden(?:ed|ing)?|segment(?:ed|ation)|air[- ]gapped|perimeter": "what we have done to stop it"}
# other abbreviations in capitals, except those that everybody in Britain knows
_CAPITALS = re.compile(r"(?<![\w.@/-])(?!(?:ICO|NCSC|GDPR|UK|EU|GB|IT|HR|PC|PCs|PIN|PINs|TV|ID|IDs|USB|PDF|CD|DVD|VAT|HMRC|NHS|FAQ|FAQs|CEO|MD|AGM|GMT|BST|UTC|AM|PM|OK|PO|PLC|LTD|LLP|BACS|CHAPS|IBAN|ATM|SMS|DVLA|DOB|BBC|RSPB|MOT|DIY|CCTV|GP|GPs|II|III)(?![\w]))[A-Z]{2,5}s?(?![\w@-])")
_SAID = r"(?:lost|stolen|taken|accessed|compromised|leaked|affected|exposed|misused|copied|seen|viewed|opened|breached|disclosed|involved|touched|harmed|at risk|in danger|part of (?:this|it|the))"
_THINGS = r"(?:data|information|details|records?|accounts?|files?|documents?|names|addresses|passwords|payments?|orders?)"
# claims that all is well. The first kind is one whatever stands beside it; the second is none when the sentence says itself that the question is still open
_SAFE = re.compile(rf"(?i)\b(?:no|none of (?:your|our|the)) (?!(?:\w+ )?(?:evidence|indications?|signs?|suggestion)\b)(?:[\w-]+ ){{0,3}}?{_THINGS} (?:\w+ ){{0,3}}?{_SAID}\b|\b{_THINGS} (?:\w+ ){{0,3}}?(?:not|never) (?:\w+ ){{0,2}}?{_SAID}\b|\b{_THINGS} (?:is|are|was|were|as|remains?|stays?|stayed) (?:[\w-]+ ){{0,2}}?(?:safe|secure|unaffected|untouched|protected|fine|all right|intact)\b|\b(?:in|into) safe hands\b"
                   r"|\brest assured\b|\bno (?:need|reason|cause) (?:for you )?(?:to (?:worry|be (?:concerned|worried|alarmed)|panic|act|do anything)|for (?:concern|alarm|worry|action))\b|\bnothing (?:for (?:you|our customers|anyone) )?to (?:worry|be concerned|fear)\b|\b(?:do not|don't|need not|needn't) (?:have to |need to )?(?:worry|be (?:concerned|worried|alarmed))\b|\bno (?:\w+ )?(?:effect|impact|harm|damage|consequences?|danger|risk|threat)\b|\b(?:carry on|continue|shop|order) (?:exactly |just )?as (?:before|normal|usual)\b"
                   r"|\bbefore (?:anything|any|he|she|they|it|the intruder)\b[^.]{0,40}\b(?:could|was|were|got|had)\b|\bin time\b|\bin good (?:time|hands)\b|\bnothing to do with (?:you|our customers)\b|\b(?:we are|we're) (?:certain|confident|sure|satisfied|pleased)\b|\b(?:nothing|not one|nobody|no one|no customers?) (?:\w+ ){0,3}?(?:taken|stolen|lost|left|leaked|affected|happened|seen|copied|harmed)\b|\bnever left\b|\bat no (?:point|time|stage)\b|\byou are not affected\b"
                   rf"|\bonly (?:[\w-]+ ){{1,4}}?(?:was|were|is|are|has been|have been) {_SAID}\b|\b(?:did|could) not (?:\w+ ){{0,2}}?(?:access|reach|take|see|get|obtain|copy|read|open|leave)\b|\b(?:matter|incident|case|attack) (?:is |as |has been |was )?(?:now )?(?:fully |completely )?(?:closed|over|resolved|contained|dealt with)\b|\bfully (?:secure|contained|resolved|under control)\b|\bcompletely (?:safe|secure|harmless)\b|\bharmless\b|\bnothing (?:has|had|will) change[d]?\b|\b(?:go|goes|going|carry|carries) on as (?:before|normal|usual)\b"
                   r"|\b(?:assure|guarantee) you\b|\bempty[- ]handed\b|\bwithout (?:taking|copying|reading|seeing|touching|opening)\b|\bof no (?:use|value|interest)\b|\ball clear\b|\bunder control\b|\bback to normal\b|\b(?:threat|danger|risk|intruder|attacker|problem) (?:has been|is|was) (?:now )?(?:removed|gone|eliminated|over|shut out|stopped|dealt with|fixed)\b|\bremain(?:s|ed)? (?:private|confidential|safe|secure)\b|\b(?:a handful|a small number|very few) of\b[^.]{0,40}\b(?:affected|involved|concerned)\b")
_NO_SIGN = re.compile(r"(?i)\bno (?:\w+ )?(?:evidence|indications?|signs?|suggestion|reason to (?:believe|think|suspect))\b|\b(?:do not|don't) (?:believe|think)\b")
_OPEN_QUESTION = re.compile(r"(?i)\b(?:whether|if|once|when|as soon as|should|unless|until|promise|too early|wrong (?:of us )?to|not say|(?:do(?:es)?|did) not (?:yet )?know|don't (?:yet )?know|not (?:yet )?(?:known|clear|certain|sure)|unclear|cannot|can't)\b")
_STILL_OPEN = re.compile(r"(?i)\brul(?:e|ed|ing) (?:\w+ )?out\b|\bnot (?:yet )?(?:finished|complete|over|certain|sure)\b|\bstill (?:\w+ )?(?:checking|looking|investigating|going on|open|under way)\b|\b(?:cannot|can't) be (?:sure|certain)\b")
_OTHERS = r"(?:suppliers?|providers?|contractors?|vendors?|developers?|agency|partners?|consultants?|(?:IT|hosting|software|telephone|web|cleaning|security|computer|outside|courier|temp(?:ing)?) (?:\w+ )?(?:company|firm|people|team|agency)|(?:company|firm|people|man|woman) (?:that|who|which) \w+)"
_FAULT = r"(?:faults?|mistakes?|errors?|fail(?:ed|ure|ing|s)?|negligen\w+|careless\w*|let (?:\w+ ){0,3}?down|to blame|sloppy|faulty|blunder\w*|forgot(?:ten)?|(?:left|leaving) [^.]{0,30}open|done (?:its|their|his|her) job|should have|responsible|poor(?:ly)?)"
BLAME = re.compile(rf"(?i)\b(?:russian?s?|chinese|china|north korean?s?|iranian?s?|eastern europe(?:an)?|nigerian?s?|foreign (?:government|power|state)s?)\b|\b(?:state|government)[- ](?:sponsored|backed)\b|\bhack(?:er|tivist)s?\b|\bgangs?\b|\b(?:competitors?|rivals?|insiders?|inside job|disgruntled)\b"
                   r"|(?<!who is )(?<!who was )\bbehind (?:this|it|the (?:attack|break-in|incident))\b|\b(?:careless|negligent|reckless|sloppy)(?:ly|ness)?\b|\b(?:used|once) (?:to )?work(?:ed)? (?:for|in|with|at)\b|\b(?:disloyal|vindictive|grudge|dishonest)\b|\bto blame\b|\bweak (?:point|link|spot) (?:was|is|were)\b|\bmust have been\b|\bwe (?:strongly |firmly )?suspect\b|\b(?:traces?|trails?|evidence|signs?|clues?|everything) (?:leads?|points?) (?:back )?(?:to|towards)\b|\b(?:angry|bitter|unhappy|sacked|dismissed) \w+\b|\b(?:apprentice|trainee|temp|intern|cleaner|driver|accountant|receptionist|manager|director|secretary)\b[^.]{0,40}\b(?:left|gave away|lost|forgot|clicked|let)\b|\b(?:culprits?|perpetrators?|thie(?:f|ves))\b"
                   rf"|\b(?:former|ex)[- ](?:\w+ )?(?:employees?|colleagues?|workers?|contractors?|staff|members? of staff)\b|\b(?:colleagues?|employees?|members? of staff|workers?)\b[^.]{{0,40}}\b(?:bad terms|grudge|dismissed|sacked|clicked|fell for|{_FAULT[3:-1]})\b|\b{_OTHERS}\b[^.]{{0,60}}?\b{_FAULT}\b|\b{_FAULT}\b[^.]{{0,40}}\b(?:by|of) (?:\w+ ){{0,3}}?{_OTHERS}\b")


def unproven(text: str) -> list[str]:
    """Claims that nobody has checked. "We do not know whether your data is safe" is none."""
    out = []
    for part in re.split(r"(?<=[.!?])\s+|\n", text):
        out += [m[0] for m in _SAFE.finditer(part) if not _OPEN_QUESTION.search(part[:m.start()])]
        out += [m[0] for m in _NO_SIGN.finditer(part) if not _OPEN_QUESTION.search(part[:m.start()]) and not _STILL_OPEN.search(part)]
    return out


def hard_words(text: str) -> list[tuple[str, str]]:
    """Words that customers may not know, with what could stand there instead."""
    return [*((m[0], better) for word, better in JARGON.items() for m in re.finditer(rf"(?i)(?<![A-Za-z])(?:{word})(?![A-Za-z])", text)), *((m[0], "say it in everyday words") for m in _CAPITALS.finditer(text) if not re.fullmatch(rf"(?i)(?:{'|'.join(JARGON)})", m[0]))]
