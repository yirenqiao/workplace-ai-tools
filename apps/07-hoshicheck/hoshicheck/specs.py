"""What counts as evidence for each topic: the items of the self-check, and more that customers often ask about.

These patterns are this program's own reading of good practice. They decide what is shown as a candidate, never whether a
company is safe or passes anything.
"""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import date

from ai_core.textindex import tokenize

from . import lifecycle
from .judge import MET, NO, NONE, PARTLY, YEAR, Judge, Material, Result, column, concerns, dated, fallback, find, first, first_cell, from_pcs, lines, number, pairs, quote, rule, said, short_of, shown
from .reading import DONE, IS, RULE, WEAK, days, filled, negated, norm

_PC = r"\b(?:PCs?|laptops?|notebooks?|desktops?|computers?|workstations?|MacBooks?|iMacs?|Macs?|thin clients?|machines?|Chromebooks?|Surface|ThinkPad|Latitude|OptiPlex|EliteBook|ProBook|tower|all-in-one)\b"
_PHONE = r"\b(?:phones?|mobiles?|smartphones?|tablets?|iPhones?|iPads?|Android|iOS|iPadOS|handsets?|Galaxy|Pixel)\b"
_SERVER = r"\b(?:servers?|NAS|Synology|hypervisors?|ESXi|Hyper-V|VMs?|virtual machines?|domain controller)\b"
_NET = r"\b(?:routers?|firewalls?|switch(?:es)?|access points?|APs?|gateways?|UTM|FortiGate|FortiOS|Firebox|SonicWall|DrayTek|Vigor|Meraki|UniFi|Dream Machine|WatchGuard|pfSense|OPNsense|Zyxel|MikroTik|Hub [0-9])\b"
_FW = r"\b(?:routers?|firewalls?|FortiGate|Firebox|SonicWall|DrayTek|Vigor|Meraki|UniFi|WatchGuard|Sophos (?:XGS?|Firewall|UTM)|pfSense|OPNsense|Zyxel|MikroTik|gateway|broadband box|Smart Hub)\b"
_CLOUD = r"\b(?:cloud|SaaS|online (?:services?|systems?|accounts?|tools?)|web (?:services?|apps?)|hosted|subscriptions?|(?:services|logins|apps|software|systems) (?:we|list|register|used|in use)|Microsoft 365|Office 365|M365|Google Workspace)\b"
_ACCOUNT = r"\b(?:accounts?|log-?ins?|log-?ons?|user ?names?|users?|user IDs?|credentials|access|mailbox(?:es)?|profiles?)\b"
_ADMIN = r"\b(?:admin(?:istrator|istrative|s)?|privileged|super ?users?|root|global admins?|elevated|domain admins?)\b"
_PW = r"\b(?:passwords?|passphrases?|passcodes?|PINs?|pass ?codes?)\b"
_MFA = r"\b(?:MFA|2FA|multi[- ]?factor|two[- ]?(?:factor|step)|2[- ]step|second (?:step|factor)|2SV|authenticator|(?:code|prompt|tap) (?:from|on|in) (?:the|an|their|your|his|her|my) (?:app|phone)|passkeys?|security keys?|SSO)\b"
_AV = r"\b(?:anti-?virus|AV|anti-?malware|malware|virus(?:es)?|Defender|Bitdefender|Sophos|ESET|Malwarebytes|Norton|McAfee|Trend Micro|Kaspersky|Webroot|Avast|CrowdStrike|SentinelOne|Huntress|EDR|endpoint (?:protection|security))\b"
_UPDATE = r"\b(?:updates?|updated|updating|patch(?:es|ed|ing)?|hotfix(?:es)?|fixes)\b"
_REMOTE = r"\b(?:from home|at home|home ?work\w*|work\w* (?:from home|remotely|away)|remote(?:ly)?|hybrid|on the road|off-?site|travel\w*|away from the office|outside the office|WFH|out and about|on site at|caf[eé]s?|hotels?|public wi-?fi)\b"
_SUPPLIER = r"\b(?:suppliers?|contractors?|third[- ]part(?:y|ies)|vendors?|external|outside (?:people|companies|firms?)|IT (?:support|provider|company|partner|firm)|managed service\w*|MSP|engineers? from|support (?:company|provider|firm|desk))\b"
_OWN = r"\b(?:(?:personal(?:ly[- ]owned)?|private(?:ly[- ]owned)?|own|user-owned|employee-owned)(?: \w+| \([^)]*\)){0,2}? (?:phones?|mobiles?|devices?|laptops?|computers?|tablets?|iPads?|iPhones?|PCs?|equipment|kit)|BYOD|bring your own)\b"
_LOG = r"\b(?:logs?|logging|logged events?|event viewer|audit (?:log|trail)|SIEM|sign-?in (?:log|report)s?|warnings? about|odd sign-?ins?|security alerts?)\b"
_MAKER, _OS = r"\b(?:make|maker|manufacturer|model|brand|device|type|hardware|description|item|what|kit)\b", r"\b(?:OS|operating system|system|software version|platform|version|windows|build|runs)\b"
_CLOSE = r"\b(?:disabl\w+|delet\w+|clos\w+|switch\w* off|turn\w* off|remov\w+|revok\w+|deactivat\w+|suspend\w*|block\w*|cancel\w*|kill\w*|shut off|taken? (?:off|away)|stopp?\w*)\b"
_APART = r"\b(?:isolated|air-?gapped|separate (?:network|VLAN)|own (?:network|VLAN)|(?:not|never) (?:on|connected to) (?:the |any )?(?:network|internet|office network)|no (?:internet|network)(?: access| connection)?|off(?:line| the network)|standalone|stand-alone|segregated|unplugged from the network|disconnected|cut off from)\b"
_BACKUP = r"\b(?:back-?ups?|back(?:ed|s|ing)? up|cop(?:y|ies) (?:of (?:the|our|all|your|everything)|goes?|is|are|every)|restor(?:e|es|ed|ing)|Veeam|Acronis|Datto|snapshots?)\b"
_TRAIN = r"\b(?:training|trained|toolbox talk|talk on|signed as attended|course|e-?learning|awareness|refresher|induction|toolbox talk|briefing|module|webinar|phish\w* (?:test|exercise|simulation|campaign)|simulated phish\w*)\b"
_INCIDENT = r"\b(?:incidents?|breach(?:es)?|ransomware|cyber ?attacks?|hacked|data loss|something (?:goes|went|looks?) wrong|emergency|compromised|infected|outbreak)\b"
_SECURITY = r"\b(?:security|cyber\w*|data protection|IT (?:security|safety))\b"
_DATA = r"\b(?:personal data|customer (?:data|details|records|information)|staff (?:data|records|files)|payroll|HR (?:data|files|records)|confidential|sensitive|bank details|data (?:we|held|register|map|list|inventory|types?)|information (?:asset|classification|register)|records of processing|ROPA)\b"
_NOT_GIVEN = r"(?:no\b|not |none|missing|outstanding|pending|ask|tbc)"


def _live(row: list[str]) -> bool:
    """A device that has been scrapped does not count any more."""
    return not re.search(r"\b(?:disposed|scrapped|retired|recycled|sold|written off|returned to|decommissioned|destroyed)\b", norm(" ".join(row)), re.I)


def _device_lists(m: Material) -> list:
    """Lists in which every line is a device with its system."""
    out = []
    for u in m.units:
        if u.rows and not u.draft and column(u, r"\b(?:release\w*|rule|direction|port|last (?:working )?day)\b") < 0:
            devices = sum(bool(re.search(f"{_PC}|{_PHONE}|{_SERVER}", norm(f"{u.label} {' '.join(x)}"), re.I)) for x in u.rows)
            if devices >= max(1, len(u.rows) * .4) and (column(u, _OS) >= 0 or any(re.search(r"\b(?:Windows|macOS|Android|iOS|iPadOS|Ubuntu)\b", " ".join(x)) for x in u.rows)):
                out.append(u)
    return out


def _system(row: list[str]) -> str:
    return next((c for c in row if re.search(r"\b(?:Windows|Win ?1[01]|macOS|OS X|Android|iOS|iPadOS|Ubuntu|Debian|Linux|ChromeOS|Server 20\d\d)\b", norm(c), re.I)), "")


def _shape(u) -> str:
    return f"{u.label}: {', '.join(c for c in u.columns if c)} ({len(u.rows)} rows)"


def _nobody(m: Material, r: Result, need: str, pattern: str) -> bool:
    """"Nobody works from home": the paper itself says that the question does not arise."""
    for u, s, _ in said(m, pattern, (IS, RULE, DONE), lists=False):
        if re.search(pattern, norm(s), re.I):
            r.got(need, u, s, day=u.day)
            r.facts["not_here"] = True
            return True
    return False


def _share(r: Result, u, c: int, need: str, good) -> None:
    """"5 of 6" lines of a list have this column in order."""
    fine = [x for x in u.rows if good(x[c])]
    r.need[need] = len(fine) == len(u.rows)
    r.facts.update(rows=len(u.rows), ok=len(fine))
    r.add(u, f"{u.columns[c]}: {len(fine)} of {len(u.rows)}", need, day=u.day)
    if len(fine) < len(u.rows):
        r.say("count", ok=len(fine), of=len(u.rows), names=[first_cell(x) for x in u.rows if x not in fine][:6])


# ---------------------------------------------------------------- what there is
def _map(m: Material) -> dict:
    """The sentences that say which places and networks there are and who runs them, taken together."""
    needs = {"unit": r"\b(?:managed by|run by|looked after by|responsib\w+|in charge|look(?:s|ed)? after|IT (?:manager|department|team|lead)|by the \w+ (?:manager|team|department))\b",
             "network": r"\b(?:networks?|internet|broadband|firewalls?|routers?|LAN|VLANs?|VPN|leased line|fibre)\b", "place": r"\b(?:offices?|sites?|premises|branch(?:es)?|warehouses?|showrooms?|workshops?|shops?|buildings?|floors?|depots?|units?|clinics?|surger(?:y|ies)|schools?|locations?|studios?|practices?)\b"}
    r = Result(needs)
    near = r"\b(?:scope|in scope|(?:policy|document|this) (?:covers?|applies to|includes?)|whole (?:company|business|organisation|firm)|entire (?:company|business|organisation)|covers? (?:all|the|every|both|our)|everything that connects|network (?:plan|map|diagram|overview))\b"
    units = [u for u in m.units if not u.rows and not u.draft and u.kind in ("rule", "record", "notice", "setting") and (re.search(r"\b(?:scope|network|sites?)\b", norm(u.label), re.I) or re.search(near, norm(u.text), re.I))]
    for u in sorted(units, key=lambda u: -sum(bool(re.search(p, norm(u.text), re.I)) for p in needs.values())):
        for s, _ in u.sentences:
            for n, p in needs.items():
                if not r.need[n] and re.search(p, norm(s), re.I) and not negated(s):
                    r.got(n, u, s, day=u.day)
    if not r.evidence:
        find(m, r, r"\b(?:broadband|internet|network|router|IT)\b", {"network": r"\b(?:one|two|both|each|every|our|the) (?:\w+ ){0,3}(?:broadband|router|network|firewall|line)\b"}, (IS,), ("rule",), lists=False)
    return r.close()


def _computers(m: Material) -> dict:
    """The list of devices: every line with its system and version, and the phones as well."""
    r, lists = Result(["pc", "system"]), _device_lists(m)
    bare, count = [], 0
    for u in sorted(lists, key=lambda u: -len(u.rows)):
        mine = [x for x in u.rows if _live(x) and re.search(f"{_PC}|{_PHONE}", norm(f"{u.label} {' '.join(x)}"), re.I) and not re.search(_SERVER + "|" + _NET, norm(" ".join(x[:4])), re.I)]
        if not mine:
            continue
        r.got("pc", u, _shape(u), day=u.day, rows=len(mine))
        with_ = [x for x in mine if _system(x)]
        r.need["system"] = r.need["system"] or bool(with_)
        blank = [x for x in mine if not _system(x) and (column(u, _OS) >= 0 or with_)]
        if blank and not any(re.search(re.escape(first_cell(blank[0])), v.text) and v is not u for v in lists):
            r.against(u, pairs(u, blank[0]), "blanks", cells=len(blank), rows=len(mine))
        # "Windows 11" alone does not say whether it is still supported
        bare += [first_cell(x) for x in with_ if re.search(r"\bWindows 1[01]\b", norm(_system(x)), re.I) and not re.search(r"\b2[0-9]H[12]\b|LTSC|\b(?:19|2[26])\d{3}\b", norm(" ".join(x)), re.I)]
        count += len(mine)
        if len(lists) > 1 and len(mine) >= 5:
            break
    if not count:
        fallback(m, r, _PC, {"list": r"\b(?:list|register|inventory)\b"})
        return r.close()
    r.facts["rows"] = count
    if bare:
        r.say("no_version", count=len(bare), names=bare[:6])
    everything = " ".join(norm(f"{u.label} {' '.join(x)}") for u in m.units if u.rows and u.kind != "record" for x in u.rows)
    for u, s, k in said(m, _PHONE, (IS, RULE, DONE), lists=False):
        if re.search(r"\b(?:e-?mails?|files?|teams|outlook|rota|calendar|work|apps?|company phones?|issued)\b", norm(s), re.I) and not re.search(r"\b(?:must not|may not|not allowed|not permitted|no personal|do not)\b", norm(s), re.I) and not re.search(_PHONE, everything, re.I):
            r.against(u, s, "things", things=["phone"])
            break
    return r.close()


_SERVICES = {"Microsoft 365": r"Microsoft 365|Office 365|M365|O365|SharePoint|OneDrive", "Google Workspace": r"Google Workspace|G Suite|Google Drive|Gmail", **{n: re.escape(n) for n in (
    "Dropbox", "Xero", "QuickBooks", "Slack", "Trello", "Asana", "Zoom", "Mailchimp", "Canva", "Shopify", "Squarespace", "HubSpot", "Salesforce", "Zendesk", "DocuSign", "1Password", "LastPass", "Bitwarden", "Sage", "BrightHR", "WhatsApp", "Notion", "GitHub", "Monday.com")}}


def _cloud_lists(m: Material) -> list:
    out, devices = [], _device_lists(m)
    for u in m.units:
        if u.rows and not u.draft and u not in devices and column(u, r"\b(?:rule|port|released?|last (?:working )?day)\b") < 0:
            known = sum(any(re.search(rf"\b(?:{p})\b", norm(" ".join(x)), re.I) for p in _SERVICES.values()) for x in u.rows)
            named = column(u, r"\b(?:service|application|app|system|platform|tool|product|software|login)\b") >= 0
            if known and named or re.search(r"\b(?:cloud|SaaS|online)\b", norm(f"{u.head} {u.label} {' '.join(u.columns)}"), re.I) and named or known >= 2:
                out.append(u)
    return sorted(out, key=lambda u: -len(u.rows))


def _clouds(m: Material) -> dict:
    """The list of services, and services that other papers name although they are not in it."""
    r, lists = Result(["service", "purpose"]), _cloud_lists(m)
    if not lists:
        fallback(m, r, _CLOUD, {"list": r"\b(?:list|register|which|services?)\b"})
        if not r.evidence:
            names = r"\b(?:" + "|".join(_SERVICES.values()) + r")\b"
            find(m, r, names, {"service": names}, (IS, RULE, DONE), lists=False)
            if r.evidence:
                r.need["service"] = False
                r.say("no_list")
        return r.close()
    u = lists[0]
    r.need["service"] = True
    r.need["purpose"] = column(u, r"\b(?:use|used|purpose|what|for|holds?|data|does|function|description|supplier|provider|vendor|owner|contains?|information)\b") >= 0
    r.facts["rows"] = len(u.rows)
    r.add(u, _shape(u), "service", day=u.day, rows=len(u.rows))
    listed = norm(" ".join(c for v in lists for x in v.rows for c in x))
    for name, p in _SERVICES.items():
        if re.search(rf"\b(?:{p})\b", listed, re.I):
            continue
        for v, s, k in said(m, rf"\b(?:{p})\b", (IS, RULE, DONE), lists=False):
            if re.search(rf"\b(?:{p})\b", norm(s)) and not re.search(r"\b(?:not|no longer|stopped|cancelled|instead of|used to|former|old)\b", norm(s), re.I):
                r.against(v, s, "unlisted", names=[name])
                break
    return r.close()


def _own_devices(m: Material) -> dict:
    """Forbidden is an answer. Allowed needs conditions and a list of the devices."""
    r = Result(["byod"])
    texts = [(u, s, k) for u, s, k in said(m, _OWN, (RULE, IS, DONE), lists=False) if re.search(_OWN, norm(s), re.I)]
    if not texts:
        fallback(m, r, _OWN, {"byod": _OWN})
        return r.close()
    no = [x for x in texts if re.search(r"\b(?:must not|may not|cannot|can't|not (?:be )?(?:used|allowed|permitted)|do not (?:use|connect)|don't (?:use|connect)|forbidden|prohibited|never|no (?:personal|private))\b|\bonly (?:company|work)[- ]", norm(x[1]), re.I) and x[2] != DONE]
    if no:
        u, s, _ = max(no, key=lambda x: x[0].kind == "rule")
        r.got("byod", u, s)
        r.facts["forbidden"] = True
        for u, s, k in texts:          # and somebody does it all the same
            if k == IS and u.kind != "rule" and re.search(r"\b(?:uses?|using|reads?|gets?|has|have|on)\b", norm(s), re.I) and re.search(r"\b(?:e-?mails?|files?|teams|outlook|work)\b", norm(s), re.I) and not negated(s):
                r.against(u, s, day=u.day)
                break
        return r.close()
    u, s, _ = max(texts, key=lambda x: (x[0].kind == "rule", len(x[1])))
    r.got("byod", u, s, day=u.day)
    rows = [(v, x) for v in m.units if v.rows and not v.draft and v.kind != "record" for x in v.rows if re.search(r"\b(?:personal|own|BYOD|private)\b", norm(" ".join(x)), re.I) and re.search(f"{_PHONE}|{_PC}", norm(" ".join([v.label, *x])), re.I)]
    kept = [x for x in texts if re.search(r"\b(?:Intune|MDM|enrol\w*|register(?:ed)?|managed|work profile|company portal|listed)\b", norm(x[1]), re.I) and not negated(x[1])]
    if rows:
        r.add(rows[0][0], pairs(*rows[0]), "byod")
    elif kept:
        r.add(kept[0][0], kept[0][1], "byod")
    else:
        r.say("no_list")
    return r.close()


def _remote(m: Material) -> dict:
    r = Result(["guard"])
    if _nobody(m, r, "guard", r"\b(?:nobody|no[- ]one|no staff|none of us) (?:\w+ )?(?:works?|working) (?:from home|remotely|at home)\b|\b(?:home|remote) working is not (?:allowed|permitted|possible|offered)\b|\bwe (?:do not|don't) (?:work|offer|allow) (?:from home|home working|remote working)\b"):
        return r.close()
    guard = r"\b(?:VPN|firewalls?|Always On|ZTNA|virtual desktop|remote desktop gateway|Citrix|AVD)\b"
    find(m, r, _REMOTE, {"guard": guard}, (RULE, IS, DONE), lists=False, prefer=("rule",))
    if not r.evidence:
        hit = next(((u, s) for u, s, _ in said(m, _REMOTE, (RULE, IS), ("rule", "notice", "record"), lists=False) if re.search(_REMOTE, norm(s), re.I)), None)
        if hit:          # it is allowed, and nothing says what protects it
            r.add(*hit, day=hit[0].day)
        else:
            fallback(m, r, _REMOTE, {"guard": guard})
    return r.close()


def _promised(m: Material) -> dict:
    """Service by service: where the provider commits itself."""
    pattern = r"\b(?:contracts?|terms|agreement|DPA|data processing|trust cent(?:re|er)|security (?:page|statement|terms|overview|checked|white ?paper|summary|review)|ISO ?27001|SOC ?2|certificat\w+|privacy (?:statement|notice)|shared responsibility|due diligence|assurance)\b"
    for u in _cloud_lists(m):
        c = column(u, pattern)
        if c >= 0:
            r = Result(["checked"])
            _share(r, u, c, "checked", lambda v: filled(v) and not re.match(_NOT_GIVEN, norm(v).strip(), re.I))
            return r.close()
    return shown(rf"\b(?:cloud|hosting|hosted|provider|{'|'.join(_SERVICES.values())})\b", {"checked": pattern})(m)


_FIVE = {"firewall": r"\bfirewalls?\b|\brouters?\b", "settings": r"\b(?:configur\w+|settings|build|harden\w*|default passwords?)\b", "updates": _UPDATE, "access": r"\b(?:accounts?|MFA|two[- ]?(?:step|factor)|passwords?|permissions|access control|leavers?)\b", "malware": _AV, "backup": _BACKUP}


def _managed(m: Material) -> dict:
    """The contract, a report or a statement of the IT supplier: how many of the basics does it speak about?"""
    r = Result(["controls"])
    if _nobody(m, r, "controls", r"\b(?:no|without an?) (?:external|outside|outsourced) (?:IT|supplier|support|company)\b|\b(?:IT|everything) is (?:run|done|managed|looked after) (?:entirely |completely |all )?in[- ]house\b|\bwe (?:do|look after) (?:all )?(?:our|the) (?:own )?IT ourselves\b|\bnobody outside\b"):
        return r.close()
    best: tuple = ()
    for p in m.papers:
        text = norm(" ".join([p.title, p.name, *(u.about() for u in p.units)]))
        if p.draft or not (re.search(_SUPPLIER, text, re.I) or any(u.kind == "contract" for u in p.units)) or not re.search(r"\b(?:report|contract|agreement|statement|service|visit|under the contract|we (?:install|keep|monitor|manage|look after|check)|on your behalf|SLA|summary)\b", text, re.I):
            continue
        if all(u.kind == "rule" for u in p.units) and not re.search(r"\b(?:IT support|IT provider|MSP|managed service)", norm(p.title), re.I):
            continue
        named = [k for k, x in _FIVE.items() if re.search(x, text, re.I)]
        if named and (not best or len(named) > len(best[1])):
            best = p, named
    if best:
        p, named = best
        r.facts["controls"] = named
        for k in named[:4]:
            u, s = next(((u, s) for u in p.units for s in ([x for x, _ in u.sentences] or [pairs(u, x) for x in u.rows]) if re.search(_FIVE[k], norm(s), re.I)), (p.units[0], p.title))
            r.add(u, s, "controls", day=u.day)
        r.need["controls"] = len(named) >= 3
        if len(named) < 3:
            r.say("few_controls", things=[k for k in _FIVE if k not in named])
        when = max((u.day for u in p.units if u.day), default=None)
        if when and (m.base - when).days > YEAR:
            r.say("old", day=when.isoformat(), days=(m.base - when).days)
        return r.close()
    for u, s, k in said(m, _SUPPLIER, (IS, RULE, DONE), lists=False):
        if re.search(r"\b(?:looks? after|manages?|run by|supports?|maintains?|responsible)\b", norm(s), re.I) and re.search(r"\b(?:computers?|IT|router|network|servers?|laptops?|systems?)\b", norm(s)):
            r.against(u, s, "no_statement", day=u.day)
            break
    return r.close()


# ---------------------------------------------------------------- firewalls
def _inbound(m: Material) -> list[tuple]:
    """[(unit, row, reason?, approver?, active?)] for every rule that lets something in."""
    out = []
    for u in m.units:
        if not u.rows or u.draft or not (re.search(r"\b(?:firewall|router|rules?|port forward\w*|NAT|inbound|incoming)\b", norm(f"{u.head} {u.label}"), re.I) and column(u, r"\b(?:port|service|from|source|action|destination|forward\w*|opening|direction)\b") >= 0):
            continue
        why, who = column(u, r"\b(?:reason|need|purpose|why|justification|what (?:it is |it's )?for|for what|used for|comment|notes?|description)\b"), column(u, r"\b(?:approved|authorised|authorized|signed off|agreed|requested|ok'?d|by whom|who|by)\b")
        for x in u.rows:
            text = norm(pairs(u, x))
            if re.search(r"\b(?:deny|block(?:ed)?|drop|reject|outbound|outgoing|out)\b", " ".join(norm(c) for c in x), re.I) and not re.search(r"\b(?:inbound|incoming)\b.*\b(?:allow|permit|accept|open)", text, re.I) or not re.search(r"\b(?:allow|permit|accept|open|forward\w*|yes|on|active|enabled|in)\b", text, re.I) and column(u, r"\baction\b") >= 0:
                continue
            out.append((u, x, why >= 0 and filled(x[why]), who >= 0 and filled(x[who]), not re.search(r"(?:^|: )(?:disabled|off|inactive|deleted|removed|closed|no)(?: |$)|\b(?:deleted|removed|closed) (?:on|in)\b", text, re.I)))
    return out


_GONE = r"\b(?:no longer|(?:contract|project|work|job|support) (?:has )?(?:ended|finished|over)|ended|left|old|former|gone|not (?:used|needed|required)|unused|replaced|finished|used to|since moved|cancelled|expired|don't (?:use|need|have))\b"


def _approved(m: Material) -> dict:
    r, rules = Result(["reason", "approved"]), [x for x in _inbound(m) if x[4]]
    if rules:
        u = rules[0][0]
        r.need.update(reason=any(x[2] for x in rules), approved=any(x[3] for x in rules))
        r.facts.update(rows=len(rules))
        r.add(u, _shape(u), ",".join(k for k, v in r.need.items() if v), day=u.day, rows=len(rules))
        bad = [x for x in rules if not (x[2] and x[3])]
        if bad and all(r.need.values()):
            r.against(bad[0][0], pairs(*bad[0][:2]), "blanks", cells=sum((not x[2]) + (not x[3]) for x in bad), rows=len(rules))
        return r.close()
    if _nobody(m, r, "reason", r"\bno (?:inbound|incoming|open) (?:rules?|ports?|connections?|services?)\b|\bnothing is (?:open|published)\b|\bno ports? (?:are |is )?(?:open|forwarded)\b|\bno port forward\w*\b"):
        r.need["approved"] = True          # no rule, so there is nothing to approve
        return r.close()
    needs = {"approved": r"\b(?:approv\w+|authoris\w+|sign(?:ed|s)?[- ]?off|agreed (?:by|with)|permission)\b", "reason": r"\b(?:reasons?|business need|why|purpose|justif\w+|what it is for|needed for|documented)\b"}
    find(m, r, r"\b(?:firewall rules?|ports?|inbound|incoming|openings?|port forward\w*|opened? (?:up )?(?:on|in) the (?:firewall|router))\b", needs, (RULE, IS, DONE), lists=False)
    if any(r.need.values()) and all(e["kind"] == "rule" for e in r.evidence):
        r.say("rule_only")
    if not r.evidence:
        fallback(m, r, _FW, {"approved": needs["approved"]})
    return r.close()


def _old_rules(m: Material, r: Result) -> None:
    for u, x, why, _, active in _inbound(m):
        text = norm(pairs(u, x))
        if active and (re.search(_GONE, text, re.I) or not why and column(u, r"\b(?:reason|need|purpose|why|justification|what for|description)\b") >= 0):
            r.against(u, pairs(u, x))
            return


def _default_deny(m: Material) -> dict:
    """A last rule "any, any, deny", a setting, or a sentence."""
    r = Result(["deny"])
    for u in m.units:
        if u.rows and not u.draft and re.search(_FW + r"|\brules?\b", norm(f"{u.head} {u.label}"), re.I):
            for x in u.rows:
                text = norm(" / ".join(x))
                if re.search(r"\b(?:deny|block|drop|reject)\w*\b", text, re.I) and re.search(r"\b(?:any|all|everything|default|inbound|incoming)\b|\*", text, re.I):
                    r.got("deny", u, pairs(u, x), day=u.day)
                    break
    if not r.evidence:
        return shown(_FW + r"|\b(?:inbound|incoming|from (?:the )?(?:outside|internet)|coming in)\b", {"deny": r"\b(?:default(?:s)?[- ](?:deny|block)|(?:inbound|incoming|unsolicited|coming in|from (?:the )?(?:outside|internet))\b[^.]{0,60}\b(?:block\w*|den(?:y|ied)|dropp?\w*|reject\w*|closed|off|refused)|(?:block\w*|den(?:y|ies|ied)|dropp?\w*|rejects?|refuses?|stops?)\b[^.]{0,40}\b(?:inbound|incoming|coming in|everything|all (?:traffic|connections)|by default|unsolicited|from (?:the )?(?:outside|internet))|(?:no|nothing) (?:inbound|incoming|open|ports?)[^.]{0,30}|no ports? (?:are |is )?(?:open|forwarded)|stealth)\b"},
                     pc=lambda p: p.get("inbound_block"), denied=True)(m)
    if m.pcs:
        from_pcs(m, r, "deny", lambda p: p.get("inbound_block"))
    return r.close()


def _protected_by_firewall(m: Material) -> dict:
    """A firewall or router at the edge that is said to filter, or the software firewall of every computer."""
    r = Result(["firewall"])
    on = r"\b(?:on|enabled|active|installed|in place|running|protect\w*|behind|between|both|each|every|block\w*|filter\w*|sits|managed|set up|configured|joined to the internet through|switched on)\b"
    find(m, r, r"\b(?:firewalls?|Firebox|FortiGate|SonicWall|pfSense)\b", {"firewall": on}, (IS, DONE), skip=r"\brule|wall chart")
    if not r.evidence:
        find(m, r, _FW, {"firewall": r"\b(?:block\w*|filter\w*|den(?:y|ies)|built-in firewall|closed)\b"}, (IS, DONE))
    for u in m.units if not r.evidence else ():
        x = next((x for x in u.rows if re.search(r"\b(?:firewalls?|UTM|FortiGate|Firebox|SonicWall|pfSense)\b", norm(" ".join(x)), re.I)), None) if not u.draft and column(u, _MAKER) >= 0 else None
        if x:
            r.got("firewall", u, pairs(u, x), day=u.day)
            break
    if not r.evidence:
        return shown(_FW, {"firewall": r"\bfirewalls?\b"}, pc=lambda p: p.get("firewall_on"))(m)
    if m.pcs:
        from_pcs(m, r, "firewall", lambda p: p.get("firewall_on"))
    concerns(m, r, r"\bfirewalls?\b", skip=r"\b(?:rules?|password|firmware|admin)\b", cell=r"\bfirewall\b")
    return r.close()


# ---------------------------------------------------------------- settings of the devices
_TRIES = r"\b(?:after|threshold|of|to|allows?|than|at)?\W{0,3}(\d{1,2})\s*(?:invalid |failed |wrong |incorrect |unsuccessful |bad |login |log-?on |sign-in )*(?:attempts?|tries|goes|guesses|times|log-?ons?|failures)\b|\b(?:threshold|attempts?|lock-?out|tries)\b[^.\d]{0,30}(\d{1,2})\b(?!\s*(?:min|sec|hour|day|char|digit))"


def _tries(m: Material) -> dict:
    r = Result(["lock"])
    near = r"\b(?:lock(?:s|ed|out)?|lock-?outs?|attempts?|wrong|failed|tries|guess\w*|wipes?|threshold)\b"
    found = [x for x in number(m, near, _TRIES) if re.search(near, norm(x[2]), re.I) and 0 < x[0] < 100]
    if found:
        shown_ = [x for x in found if x[3] != RULE and x[1].kind in ("setting", "record", "ledger", "notice", "contract")]
        value, u, s, k = max(shown_ or found, key=lambda x: x[0])          # the weakest setting counts
        r.facts["times"] = value
        r.need["lock"] = value <= 10
        r.add(u, s, "lock", day=u.day)
        if value > 10:
            r.say("low", value=value, limit=10)
        if not shown_ and not (k == IS and u.kind == "rule"):
            r.say("rule_only")
    if m.pcs:
        from_pcs(m, r, "lock", lambda p: 0 < p["lockout_threshold"] <= 10 if p.get("lockout_threshold") is not None else None)
    if not r.evidence:
        return shown(near, {"lock": r"\b(?:lock-?out|locks? (?:itself|out|the account|you out)|throttl\w+|longer and longer|delay\w*)\b"})(m)
    concerns(m, r, r"\block(?:s|ed|out)?\b[^.]*\b(?:attempts?|tries|wrong)\b", cell=r"\b(?:lock-?out|attempts)\b")
    return r.close()


def _has_phones(m: Material) -> bool:
    if any(re.search(_PHONE, norm(" ".join(x)), re.I) for u in _device_lists(m) for x in u.rows):
        return True
    return any(re.search(_PHONE, norm(s), re.I) and re.search(r"\b(?:e-?mails?|teams|outlook|company|work|issued|apps?|files?|managed)\b", norm(s), re.I) and not re.search(r"\b(?:must not|may not|not allowed|not permitted|no personal|phone number|ring|call)\b", norm(s), re.I) for _, s, _ in said(m, _PHONE, (IS, RULE, DONE), lists=False))


def _locked(m: Material) -> dict:
    """Computers, and the phones too when there are any."""
    words = r"\b(?:locks?|locked|screen ?lock|PIN|passcode|fingerprint|face|Windows Hello|Face ID|Touch ID|biometric\w*|(?:password|sign in|log in|log on)[^.]{0,30}\b(?:to (?:open|unlock|get in|use)|again|every time))\b"
    r = Result(["pc", "phone"] if _has_phones(m) else ["pc"])
    pool = [(u, s, norm(f"{u.label} {s}")) for u, s, k in said(m, words, (RULE, IS, DONE)) if re.search(words, norm(s), re.I) and not negated(s) and not re.search(r"\b(?:door|cabinet|cupboard|drawer|safe|key ?code|alarm|padlock|bike|gate|account locks|lock-?out)\b", norm(s), re.I)]
    for need, p in (("pc", _PC + r"|\b(?:screens?|devices?|desks?|Windows|equipment)\b"), ("phone", _PHONE + r"|\b(?:all devices|every device|digits)\b")):
        if need in r.need and (hits := [x for x in pool if re.search(p, x[2], re.I)]):
            u, s, _ = max(hits, key=lambda x: (x[0].kind in ("setting", "rule"), len(x[1]) < 200))
            r.got(need, u, s, day=u.day)
    if not r.evidence:
        fallback(m, r, words, {"pc": words})
        return r.close()
    if r.need["pc"] and not r.need.get("phone", True):
        r.say("things", things=["phone"])
    concerns(m, r, r"\b(?:lock|PIN|password|passcode|sign in|log in)\b", skip=r"\b(?:firewall|router|wi-?fi|customers?|guest|account|service|MFA|expire|change)\b", cell=r"\b(?:screen ?lock|PIN|passcode)\b")
    _open(m, r, r"\b(?:without (?:a |any )?(?:password|PIN|log-?in|sign|asking)|automatically (?:logs?|signs?) (?:in|on)|auto-?(?:log-?in|log-?on|sign-?in)|stays? (?:logged in|unlocked|open)|no (?:password|PIN))\b")
    return r.close()


def _open(m: Material, r: Result, pattern: str) -> None:
    """Something that opens without a password."""
    for u, s, _ in said(m, pattern, (IS, DONE, WEAK, RULE)):
        if re.search(pattern, norm(s), re.I):
            r.against(u, s, day=u.day)
            return


def _pin(m: Material) -> dict:
    """At least 6 characters to open a device. A shorter PIN anywhere counts more than a long password."""
    r = Result(["length"])
    near = r"\b(?:PINs?|passcodes?|unlock\w*|screen ?lock|lock(?:s|ed)?|Windows Hello|passwords?|minimum)\b"
    found = [x for x in number(m, near, r"\b(\d{1,2})[- ]?(?:or more |plus |\+ ?)?(?:digits?|characters?|chars?|letters?|numbers|figures)\b|\b(?:length|PIN|passcode)\b[^.\d]{0,24}(\d{1,2})\b(?!\s*(?:min|sec|hour|day|attempt|tries|wrong|failed|invalid))", skip=r"\b(?:alarm|door|card|bank|wi-?fi|voicemail|till|admin password|passphrases? for)\b")
             if re.search(near, norm(x[2]), re.I) and 1 < x[0] < 40]
    pins = [x for x in found if re.search(r"\b(?:PIN|passcode|digits?|unlock|screen ?lock|Hello)\b", norm(x[2]), re.I)]
    if found:
        value, u, s, k = min(pins or found, key=lambda x: x[0])
        r.facts["length"] = value
        r.need["length"] = value >= 6
        r.add(u, s, "length", day=u.day)
        if value < 6:
            r.say("low", value=value, limit=6)
        elif not any(x[1].kind in ("setting", "record", "ledger", "contract") for x in pins or found):
            r.say("rule_only")
        elif not pins and _has_phones(m):
            r.say("things", things=["phone"])
    if m.pcs:
        from_pcs(m, r, "length", lambda p: p["min_password"] >= 6 if p.get("min_password") is not None else None)
    return r.close()


def _sign_in(m: Material) -> dict:
    out = rule(r"\b(?:log|sign)(?:s|ging|ging|ing)?[- ]?(?:in|on)\b|" + _ACCOUNT + "|" + _PW, {"signin": r"\b(?:(?:accounts?|log-?ins?) of (?:their|his|her|your|its|one's) own|own (?:user ?name|account|log-?in|password|credentials)|(?:log|sign)(?:s|ging|ing)?[- ]?(?:in|on)\b[^.]{0,60}\b(?:before|with|using|to (?:use|get|reach|open|access)|required|needed)|(?:unique|individual|personal|named) (?:user ?name|account|log-?in|ID|user)|authenticat\w+|(?:need|requires?|asks? for) (?:a|your|the|their) (?:password|log-?in|user ?name|PIN)|password-protected)\b"}, skip=r"\b(?:suppliers?|contractors?|external|visitors?|guests?|wi-?fi)\b", lists=True)(m)
    if not out["evidence"]:
        return out
    r = Result([])
    r.need, r.evidence, r.why, r.facts = out["need"], out["evidence"], out["why"], out["facts"]
    _open(m, r, r"\b(?:opens?|starts?|boots?|logs?|open|works?)\b[^.]{0,40}\bwithout (?:a |any )?(?:password|log-?in|sign|PIN)|\b(?:auto-?(?:log-?in|log-?on|sign-?in)|automatic (?:log-?in|sign-?in)|stays? (?:logged|signed) in|no (?:password|log-?in) (?:is |was )?(?:needed|on|set|required|for)|open to (?:everyone|everybody|anyone)|anyone (?:on the network )?can (?:open|see|get))\b")
    return r.close()


# ---------------------------------------------------------------- updates
def _expired(m: Material) -> tuple[list, list, int, int]:
    """(past its support and on the network, past but apart, lines with a known date, all lines)"""
    gone, apart, known, total, seen = [], [], 0, 0, set()
    for u in _device_lists(m):
        end_ = column(u, r"\b(?:end of (?:support|life)|EOL|EOS|support(?:ed)? (?:until|ends?|to)|supported)\b")
        for x in u.rows:
            if not _live(x) or first_cell(x).lower() in seen:
                continue
            seen.add(first_cell(x).lower())
            total += 1
            end = lifecycle.end_of(norm(" ".join(x)))
            if not end and end_ >= 0:
                end = max(days(x[end_], u.year), default=None) or (date.min if re.match(r"(?:no|ended|expired|unsupported)\b", norm(x[end_]), re.I) else None)
            known += bool(end) or bool(re.search(r"\b(?:macOS|iOS|iPadOS|Android|ChromeOS|Ubuntu)\s*\d", norm(" ".join(x)), re.I))
            if end and end < m.base:
                (apart if re.search(_APART, norm(" ".join(x)), re.I) else gone).append((u, x, end))
    for u in m.units:
        if u.rows and not u.draft and u not in _device_lists(m) and (c := column(u, r"\b(?:end of (?:support|life)|EOL|support(?:ed)? (?:until|ends?|to|by)|updates (?:until|end))\b")) >= 0:
            for x in u.rows:
                if _live(x) and (end := max(days(x[c], u.year), default=None)):
                    total, known = total + 1, known + 1
                    if end < m.base:
                        gone.append((u, x, end))
    for p in m.pcs:
        end = lifecycle.end_of(f"{p.get('os', '')} {p.get('os_version', '')}")
        if end and end < m.base and not any(p["name"].lower() in norm(" ".join(x)).lower() for _, x, _ in gone + apart):
            gone.append((None, [p["name"], p["os"], p["os_version"]], end))
    return gone, apart, known, total


_ENDED = r"\b(?:no longer supported|unsupported|out of support|end[- ]of[- ](?:life|support)|support (?:has )?(?:ended|ends|finished|ran out|stopped)|gets? no(?: more)? (?:updates|patches)|gets nothing any more|not supported)\b"


def _past(r: Result, gone: list) -> None:
    u, x, _ = gone[0]
    r.against(u, " / ".join(c for c in x if c), "expired", count=len(gone), names=[f"{first_cell(x)} ({end.isoformat() if end > date.min else '?'})" for _, x, end in gone][:6])


def _said_expired(m: Material, r: Result) -> None:
    for u, s, _ in said(m, _ENDED, (IS, DONE, WEAK), ("record", "notice", "setting", "ledger", "contract")):
        if re.search(_ENDED, norm(s), re.I) and not re.search(_APART + r"|\b(?:nothing|none|no device|removed|replaced|will be|when|before)\b", norm(s), re.I):
            r.against(u, s, day=u.day)
            return


def _supported(m: Material) -> dict:
    r = Result(["supported"])
    gone, apart, known, total = _expired(m)
    if total or gone:
        r.facts.update(rows=total, known=known, expired=len(gone), apart=len(apart))
        r.need["supported"] = known > 0 and not gone
        if gone:
            _past(r, gone)
        lists = _device_lists(m)
        if lists and total:
            u = max(lists, key=lambda u: len(u.rows))
            r.add(u, _shape(u), "supported", day=u.day)
            bare = [first_cell(x) for u in lists for x in u.rows if _live(x) and re.search(r"\bWindows 1[01]\b", norm(_system(x)), re.I) and not lifecycle.end_of(norm(" ".join(x)))]
            if bare:
                r.say("no_version", count=len(bare), names=bare[:6])
    if not gone:
        _said_expired(m, r)
    if not r.evidence:
        return rule(r"\b(?:support(?:ed)?|licen[cs]\w+|end of life)\b", {"supported": r"\b(?:only|all|must be|still) [^.]{0,40}\b(?:supported|licen[cs]ed)\b|" + _ENDED})(m)
    return r.close()


def _unsupported(m: Material) -> dict:
    """What has run out is gone or cut off. When nothing has run out, the list itself shows it."""
    r = Result(["gone"])
    gone, apart, known, total = _expired(m)
    old = r"\bWindows (?:7|8(?:\.1)?|10)\b"
    find(m, r, _ENDED + r"|\b(?:support ends|replace\w*|retired?|unsupported|Windows (?:7|8|10)|old(?:er)? (?:systems?|versions?|computers?))\b",
         {"gone": rf"(?:{_ENDED}|{old}|\bbefore (?:its )?support ends\b)[^.]*\b(?:remov\w+|replac\w+|tak\w+ (?:off|out)|isolat\w+|scrapp\w+|retir\w+|dispos\w+|swapp\w+|upgrad\w+|separate|offline)\b|\b(?:remov\w+|replac\w+|tak\w+ off|scrapp\w+|retir\w+|dispos\w+|swapp\w+|upgrad\w+)\b[^.]*(?:{_ENDED}|{old})"}, (DONE, RULE, IS))
    if gone:
        r.need["gone"] = False
        _past(r, gone)
        return r.close()
    if apart:
        r.got("gone", apart[0][0], pairs(*apart[0][:2]))
    elif total and known >= total * .6:
        u = max(_device_lists(m), key=lambda u: len(u.rows))
        r.got("gone", u, _shape(u), day=u.day)
    elif r.evidence and all(e["kind"] == "rule" for e in r.evidence):
        r.say("rule_only")
    _said_expired(m, r)
    return r.close()


def _fourteen(m: Material) -> dict:
    """Day of release and day of installation, line by line."""
    r = Result(["fast"])
    for u in m.units:
        if not u.rows or u.draft:
            continue
        a, b = column(u, r"\b(?:released?|published|issued|available|came out|out on|release date|patch tuesday)\b"), column(u, r"\b(?:installed|applied|deployed|completed?|done|rolled out|finished|patched|on all|fixed)\b")
        if a < 0 or b < 0 or a == b or re.search(_FW + r"|firmware", norm(u.label), re.I):
            continue
        done, late = [], []
        for x in u.rows:
            start, end = days(x[a], u.year), days(x[b], u.year)
            if re.search(r"\b(?:not (?:affected|applicable|needed|installed here)|n/a|low|moderate|optional|feature)\b", norm(" ".join(x)), re.I) and not (start and end and (end[-1] - start[0]).days <= 14):
                continue
            if start and end:
                (done if (end[-1] - start[0]).days <= 14 else late).append(((end[-1] - start[0]).days, x))
            elif start and (m.base - start[0]).days > 14:
                late.append(((m.base - start[0]).days, x))
        if done or late:
            r.facts.update(rows=len(done) + len(late), late=len(late), most=max(d for d, _ in done + late))
            r.need["fast"] = not late
            r.add(u, f"{u.label}: {len(done)} of {len(done) + len(late)} within 14 days", "fast", day=u.day)
            for _, x in late[:2]:
                r.add(u, pairs(u, x), "concern")
            if late:
                r.say("late", count=len(late), most=max(d for d, _ in late))
            concerns(m, r, _UPDATE, skip=_FW + r"|firmware", most=1)
            return r.close()
    fast = r"\b(?:within|in|inside|under|no (?:later|more) than|up to) (?:the )?(?:14|7|10|5|3|2|fourteen|ten|seven|five|three|two|a few|one|a) (?:\w+ )?(?:days?|weeks?|hours?|fortnight)\b|\b(?:two weeks|a fortnight|14[- ]days?|same (?:day|week)|days? after (?:release|it came out|they came out))\b"
    out = shown(_UPDATE, {"fast": fast}, watch=_UPDATE, skip=_FW + r"|firmware")(m)
    slow = [x for x in number(m, _UPDATE, r"\bwithin (\d{1,3}) (?:working |calendar )?days\b", (RULE, IS), ("rule", "contract")) if x[0] > 14]
    if slow and not out["evidence"]:
        value, u, s, _ = slow[0]
        r.add(u, s, "fast")
        r.say("late_rule", days=value)
        return r.close()
    return out


def _firmware(m: Material) -> dict:
    r = Result(["firmware"])
    near = r"\bfirmware\b|(?:" + _FW + r"[^.]*" + _UPDATE + r")|(?:" + _UPDATE + r"[^.]*" + _FW + ")"
    hits = [(u, s, k) for u, s, k in said(m, near, (IS, DONE, RULE)) if re.search(near, norm(s), re.I) and not re.search(r"\brules?\b", norm(s), re.I)]
    firm = [x for x in hits if x[2] != RULE and not negated(x[1])]
    auto = r"\b(?:automatic\w*|itself|by themselves|nightly|overnight)\b"
    if firm:
        u, s, _ = max(firm, key=lambda x: (bool(re.search(auto, norm(x[1]), re.I)), x[0].day or date.min))
        r.got("firmware", u, s, day=u.day)
        both = days(s, u.year)
        if len(both) >= 2 and 14 < (max(both) - min(both)).days < 700 and not re.search(auto, norm(s), re.I):
            r.say("late", count=1, most=(max(both) - min(both)).days)
        elif not any(re.search(auto + r"|\b(?:latest|current|up to date|within)\b", norm(x[1]), re.I) for x in firm) and len(both) < 2 and u.day and (m.base - u.day).days > 92:
            r.say("old", day=u.day.isoformat(), days=(m.base - u.day).days)
    elif hits:
        r.add(hits[0][0], hits[0][1], "firmware")
        r.say("rule_only")
    else:
        fallback(m, r, _FW + r"|\bfirmware\b", {"firmware": r"\bfirmware\b|" + _UPDATE})
    for u, s, k in said(m, _FW + r"|\bfirmware\b", (IS, DONE, WEAK)) if r.evidence else ():
        if re.search(r"\bfirmware\b|" + _FW, norm(s), re.I) and re.search(r"\b(?:out of date|(?:years?|months?) (?:old|behind)|(?:was|is|still) (?:from|on) (?:version )?(?:20[12]\d|\d+\.\d+ from)|end of life|no longer (?:supported|gets?)|not (?:been )?updated)\b", norm(s), re.I):
            r.against(u, s, day=u.day)
            break
    return r.close()


# ---------------------------------------------------------------- people
def _leavers(m: Material) -> dict:
    """The last day of a leaver against the day the account was closed."""
    r = Result(["closed"])
    for u in m.units:
        if not u.rows or u.draft:
            continue
        a, b = column(u, r"\b(?:last (?:working )?day|leaving date|left(?: on)?|leave date|end date|date left|finished|contract end)\b"), column(u, r"\b(?:account|access|log-?ins?|e-?mail|mailbox|IT|disabled|closed|deactivated|removed|M365|365)\b")
        if a < 0 or b < 0 or a == b:
            continue
        late, open_, ok = [], [], []
        for x in u.rows:
            left, shut = days(x[a], u.year), days(x[b], u.year)
            if not left or left[0] > m.base:
                continue
            if shut:
                (late if (shut[-1] - left[0]).days > 7 else ok).append(((shut[-1] - left[0]).days, x))
            elif re.match(r"(?:yes|done|same day|closed|disabled|ok|y|✓|deleted)\b", norm(x[b]).strip(), re.I):
                ok.append((0, x))
            else:
                open_.append((0, x))
        if late or open_ or ok:
            r.facts.update(rows=len(late) + len(open_) + len(ok), ok=len(ok), most=max((n for n, _ in late + ok), default=0))
            r.need["closed"] = not late and not open_
            r.add(u, f"{u.label}: {len(ok)} of {len(ok) + len(late) + len(open_)}", "closed", day=u.day)
            if late:
                n, x = max(late, key=lambda y: y[0])
                r.against(u, pairs(u, x), "late_removal", days=n)
            if open_:
                r.against(u, pairs(u, open_[0][1]))
            break
    near = r"\b(?:leavers?|leaves?|leaving|left|last (?:working )?day|resign\w*|when (?:somebody|someone|people|staff|a person)|finish(?:es|ed)|no longer (?:works?|needed|required)|inactive|unused|dormant)\b"
    other = r"\b(?:firewall|port|software|program)\b"
    if not r.evidence:
        find(m, r, near, {"closed": _CLOSE}, (DONE,), ("record", "notice", "setting", "ledger", "contract"), skip=other)
        only = Result(["closed"])
        find(m, only, near, {"closed": _CLOSE}, (RULE, IS), ("rule", "contract", "notice"), lists=False, skip=other)
        if only.evidence and not r.evidence:
            r.say("rule_only")
        r.evidence += only.evidence
    if not r.evidence:
        fallback(m, r, near, {"closed": _CLOSE + "|" + _ACCOUNT})
    # somebody who has left is still in a list of accounts
    for u, s, _ in said(m, near, (IS, DONE, WEAK), ("record", "notice", "ledger", "setting", "contract")):
        line = norm(s)
        if re.search(r"\bleft\b|\bleaver|\blast day\b|\bno longer (?:works?|here|with us)\b", line, re.I) and re.search(r"\b(?:still (?:active|open|enabled|has|there|on|works?|live)|not (?:yet )?(?:been )?(?:disabled|closed|removed|deleted))\b|: (?:active|enabled|yes)\b", line, re.I) and not re.search(r"\b(?:now|today)\b[^.]*" + _CLOSE, line, re.I):
            r.against(u, s, day=u.day)
            break
    return r.close()


def _mfa(m: Material) -> dict:
    """Every cloud service, for all users."""
    r = Result(["mfa"])
    yes = r"^(?:yes|y|on|enabled|enforced|required|active|all|✓|✔|x?done|app|sms|authenticator|passkeys?|mandatory|always)\b"
    part = r"\b(?:admin\w*|only|some|partly|partial\w*|optional|except|not (?:for|all|yet)|off for|for \w+$|\d+ of \d+|most|half)\b"

    def good(cell: str) -> bool:
        cell = norm(cell).strip()
        return bool(re.search(yes, cell, re.I) and not re.search(part, cell, re.I) or re.search(r"\b(?:all (?:users|staff)|everyone|everybody|on for all)\b", cell, re.I) and not re.search(r"\b(?:not|except|off)\b", cell, re.I))
    for u in _cloud_lists(m):
        c = column(u, _MFA + r"|\b(?:step|factor|2FA|sign-?in security)\b")
        if c >= 0:
            _share(r, u, c, "mfa", good)
            return r.close()
    out = shown(_MFA, {"mfa": rf"(?:{_MFA})[^.]*\b(?:on|enabled|enforced|active|required|switched on|turned on|set up|needed|asks?|for (?:all|every\w*))\b|\b(?:all|every\w*|use|uses|needs?|asks? for|enforced?|switched on|turned on|enabled|set up)\b[^.]*(?:{_MFA})"}, watch=_MFA)(m)
    if out["status"] == MET and not any(re.search(r"\b(?:all|every\w*|each|always|whole)\b", norm(e["quote"]), re.I) for e in out["evidence"]):
        return {**out, "status": PARTLY, "why": [*out["why"], ["not_all", {}]]}
    return out


def _separate(m: Material) -> dict:
    """The rule, and nobody who reads mail with administrator rights."""
    r = Result(["separate"])
    p = r"\b(?:separate|second|own admin|different|dedicated|only (?:for|used|when|to)|not (?:be )?(?:used? )?for (?:e-?mail|browsing|everyday|daily|day-to-day)|no (?:e-?mail|mailbox|browsing)|two accounts|(?:normal|ordinary|standard|everyday) (?:user )?account)\b"
    find(m, r, _ADMIN, {"separate": p}, (RULE, IS, DONE), denied=True, skip=r"\b(?:default|router|firewall) password\b")
    if not r.evidence:
        fallback(m, r, _ADMIN, {"separate": p + r"|\be-?mail\b"})
    if any(q.get("user_is_admin") for q in m.pcs):
        from_pcs(m, r, "separate", lambda q: None if q.get("user_is_admin") is None else not q["user_is_admin"])
    for u, s, k in said(m, _ADMIN, (IS, DONE, WEAK), ("record", "notice", "setting", "ledger", "rule", "contract")):
        line = norm(s)
        if re.search(r"\b(?:everyday|normal|daily|day-to-day|usual|same|own|main) (?:\w+ )?(?:account|log-?in|user)\b[^.]*\b(?:admin|rights)|\b(?:admin\w*|rights)\b[^.]*\b(?:(?:everyday|normal|daily|day-to-day|usual|same|main) (?:\w+ )?(?:account|log-?in)|for (?:everything|e-?mail)|reads? (?:his|her|their)? ?(?:e-?mail|mail))\b|\b(?:everybody|everyone|all (?:of us|staff|users)|we all|both of us) (?:is|are|has|have) (?:\w+ )?(?:local )?admin", line, re.I) and not re.search(r"\b(?:separate|not|removed|taken away|second|no longer)\b", line, re.I):
            r.against(u, s, day=u.day)
            break
    return r.close()


def _length(m: Material) -> dict:
    """12 characters, or 8 with a second factor or a list of forbidden passwords."""
    r = Result(["length"])
    near = _PW
    found = [x for x in number(m, near, r"\b(\d{1,2})[- ]?(?:or more |plus |\+ ?)?(?:characters?|chars?|letters?|long)\b|\b(?:minimum|length|at least)\b[^.\d]{0,24}(\d{1,2})\b(?!\s*(?:min|sec|hour|day|attempt|tries|wrong|failed|invalid|month|week|digit|times))", skip=r"\b(?:wi-?fi|PINs?|digits?|history|remember(?:ed)?|previous|max\w*|up to|firewalls?|routers?|FW-?\d+|administrator password)\b")
             if re.search(near, norm(x[2]), re.I) and 4 <= x[0] <= 40]
    if not found:
        out = rule(near, {"length": r"\b(?:long(?:er)?|length|at least)\b"})(m)
        return {**out, "status": PARTLY, "why": [["no_number", {}]]} if out["status"] == MET else out
    shown_ = [x for x in found if x[1].kind in ("setting", "ledger") or x[1].kind == "record" and x[3] != RULE]
    rules = sorted((x for x in found if x[1].kind in ("rule", "notice", "contract")), key=lambda x: (x[3] == RULE, x[1].kind == "rule", x[0]))
    value, u, s, k = min(shown_, key=lambda x: x[0]) if shown_ else rules[-1] if rules else max(found, key=lambda x: x[0])
    r.facts.update(length=value, rule=rules[-1][0] if rules else None, set=value if shown_ else None)
    guard = any(re.search(r"\b(?:deny ?list|blocks? (?:common|weak|known)|banned passwords?|common passwords? (?:are |is )?(?:blocked|rejected|refused)|password protection)\b", norm(x), re.I) and not negated(x) for _, x, _ in said(m, near, (IS, DONE, RULE))) or value >= 8 and _mfa(m)["status"] == MET
    r.need["length"] = value >= 12 or value >= 8 and guard
    r.add(u, s, "length", day=u.day)
    if rules and shown_:
        r.add(rules[-1][1], rules[-1][2], "length")
    if not r.need["length"]:
        r.say("low", value=value, limit=12)
    if m.pcs:
        from_pcs(m, r, "length", lambda p: (p["min_password"] >= 12 or p["min_password"] >= 8 and guard) if p.get("min_password") is not None else None)
    return r.close()


def _brute(m: Material) -> dict:
    """A lock after ten tries at most, or a second factor everywhere."""
    lock = _tries(m)
    if lock["status"] == MET:
        return lock
    second = _mfa(m)
    return second if second["status"] == MET or not lock["evidence"] else lock


def _good_passwords(m: Material) -> dict:
    """Guidance and a safe place. Forced changes and rules about special characters speak against it: they make passwords worse."""
    r = Result(["unique", "store"])
    find(m, r, _PW, {"unique": r"\b(?:three (?:random )?words|random words|unique|(?:different|another|not the same|don't re-?use|do not re-?use|never re-?use|re-?use\w*|not re-?use\w*)|used? (?:at home|elsewhere|privately|anywhere else)|pet'?s? names?|guess\w*|common passwords?|(?:company|bakery|your|firm's|own) names?|birthdays?)\b",
                     "store": r"\b(?:password (?:manager|app|vault|safe)|1Password|LastPass|Bitwarden|Keeper|KeePass|Dashlane|locked (?:cabinet|drawer|safe)|key vault|vault)\b"}, (RULE, IS, DONE, WEAK), lists=False, denied=True, prefer=("rule", "notice"))
    for u, s, k in said(m, _PW, (IS, DONE)):          # where they really are
        if re.search(r"\b(?:not stored safely|written in (?:its|the) code|sticky notes?|post-?its?|in (?:a|an|the) (?:spreadsheet|Excel|Word file|text file|notebook))\b", norm(s), re.I) and not negated(re.sub(r"not stored safely", "", s)):
            r.against(u, s, day=u.day)
            break
    for u, s, k in said(m, _PW, (RULE, IS, DONE)) if r.evidence else ():
        line = norm(s)
        if negated(s) or re.search(r"\b(?:do not|don't|no (?:need|regular)|not (?:have to|need|ask)|never)\b", line, re.I):
            continue
        if re.search(r"\b(?:chang\w+|expir\w+|renew\w*|reset|maximum (?:password )?age|valid for)\b[^.]{0,40}\b(?:every|each|after|:)?\s*(?:\d+|thirty|sixty|ninety|three|six|two|couple of|few)?\s*(?:days|weeks|months|quarter|month|year)\b", line, re.I) and not re.search(r"\b(?:lock|attempt|leaver|at once|same day|straight away|within)\b", line, re.I):
            r.against(u, s, "expiry", day=u.day)
        elif re.search(r"\b(?:must|need|at least|require\w*|contain|enabled|on)\b[^.]*\b(?:special characters?|symbols?|upper[- ]?case|capital letters?|complexity)\b|\bcomplexity\b[^.]*\b(?:on|enabled|required|yes)\b", line, re.I):
            r.against(u, s, "complexity", day=u.day)
    return r.close()


_KNOWN = r"(?:compromised|know[s]? (?:your|the|a) password|(?:somebody|someone|anybody|others?) (?:else )?(?:knows?|has|may|might|could|got|have)|got hold|stolen|leak\w*|phish\w+|hacked|suspect\w*|typed (?:it|your password)|gave (?:away|your)|given away|been seen|has seen|seen it|think (?:that )?(?:your|a|the) (?:password|account)|(?:lost|clicked)\b[^.]*\bpassword)"
_leaked = rule(_PW + r"|\b(?:compromised|phish\w+|clicked|suspicious|stolen|lost|hacked)\b", {"leak": rf"\b{_KNOWN}\b[^.]*\b(?:chang\w+|reset\w*|new (?:password|one))\b|\b(?:chang\w+|reset\w*)\b[^.]*\b{_KNOWN}\b"})


def _third(m: Material) -> dict:
    """Accounts of suppliers: a list or a rule that names them and says how they are controlled."""
    r = Result(["third"])
    if _nobody(m, r, "third", r"\bno (?:supplier|third part\w+|contractor|outsider|external\w*|outside \w+)\b[^.]{0,30}\b(?:has|have|account|access|log-?in)\b"):
        return r.close()
    control = r"\b(?:named|own|individual|personal|approved|switch\w* (?:on|off)|only when|on request|enabled (?:for|when|only)|disabled (?:after|when|once|between)|time-limited|expir\w+|for the job|MFA|2FA|code from an app|two[- ]?factor|supervised|until|signed|list)\b"
    access = rf"(?:{_ACCOUNT}|\bVPN\b|\bremote (?:session|support|access)\b)"
    find(m, r, _SUPPLIER, {"third": rf"{access}[^.]*(?:{control})|(?:{control})[^.]*{access}"}, (RULE, IS, DONE))
    for u in m.units:
        for x in u.rows if not u.draft and column(u, _ACCOUNT + r"|\b(?:user|name|who)\b") >= 0 else ():
            if re.search(_SUPPLIER, norm(" ".join(x)), re.I) and re.search(r"\b(?:account|admin|access|user|log-?in|VPN)\b", norm(f"{u.head} {' '.join(u.columns)}"), re.I):
                r.got("third", u, pairs(u, x), day=u.day)
                if re.search(r"\bshared\b", norm(" ".join(x)), re.I) or re.search(_GONE, norm(" ".join(x)), re.I) and not re.search(_CLOSE, norm(" ".join(x)), re.I):
                    r.against(u, pairs(u, x), day=u.day)
                break
    if not r.evidence:
        hit = next(((u, s) for u, s, _ in said(m, _SUPPLIER, (IS, DONE, RULE), lists=False) if re.search(_SUPPLIER, norm(s), re.I) and re.search(r"\b(?:log-?in|account|access|VPN|password|connects?|remote)\b", norm(s), re.I)), None)
        if hit:
            r.against(*hit, "not_controlled")
        else:
            fallback(m, r, _SUPPLIER, {"third": _ACCOUNT})
        return r.close()
    concerns(m, r, _SUPPLIER + r"[^.]*" + _ACCOUNT, most=1)
    for u, s, _ in said(m, _SUPPLIER, (IS, DONE, WEAK)):
        if re.search(_SUPPLIER, norm(s), re.I) and re.search(r"\bshare[sd]?\b[^.]*\b(?:log-?in|account|password)|\b(?:log-?in|account|password)\b[^.]*\bshared\b|\b(?:use|uses|using|has|have) (?:our|the|my) (?:admin|administrator)", norm(s), re.I):
            r.against(u, s, "shared", day=u.day)
            break
    return r.close()


def _unique(m: Material) -> dict:
    """An account for everybody, and no shared one in any paper."""
    r = Result(["own"])
    find(m, r, _ACCOUNT + "|" + _PW, {"own": r"\b(?:(?:accounts?|log-?ins?) of (?:their|his|her|your|its|one's) own|own (?:user ?names?|accounts?|log-?ins?|credentials|IDs?|sign-?in)|(?:unique|individual|personal|named) (?:user ?names?|user|accounts?|log-?ins?|IDs?|credentials)|(?:not|never|n't)(?: be)? shar\w+|no shar(?:ed|ing)|one (?:account|user ?name|log-?in) (?:each|per)|(?:keep|kept) (?:it|them) to yourself|generic (?:log-?ins?|accounts?) are not)\b"},
         (RULE, IS, DONE), denied=True, prefer=("rule",), skip=r"\bwi-?fi\b")
    if not r.evidence:
        fallback(m, r, _ACCOUNT, {"own": r"\bshar\w+|\bown\b|\bunique\b"})
    for u in m.units:
        c = column(u, r"\b(?:who|users?|used by|account|name|log-?in|person|people|type|notes?|remarks?|comments?)\b") if u.rows and not u.draft and u.kind != "contract" else -1
        for x in u.rows if c >= 0 else ():
            text = norm(" / ".join(x))
            if re.search(r"\b(?:shared (?:by|log-?in|account|user|password)|same log-?in|one log-?in|generic|shared between|we all use|everyone uses the)\b", text, re.I) and not re.search(r"\b(?:mailbox|calendar|drive|folder|removed|deleted|disabled|no longer)\b", text, re.I):
                r.against(u, pairs(u, x), "shared", day=u.day)
                break
    for u, s, k in said(m, r"\bshar(?:e|es|ed|ing)\b|\bsame (?:log-?in|password|code|PIN|account)\b|\bone (?:log-?in|account) (?:for|between)\b|\b(?:we|they) all (?:use|log in)\b|\b(?:generic|joint) (?:account|log-?in)", (IS, DONE, WEAK), lists=False):
        line = norm(s)
        if re.search(r"\b(?:shar(?:e|es|ed|ing) (?:a |an |the |one |their )?(?:\w+ )?(?:log-?in|account|password|user|PIN|code)|(?:log-?in|account|password|PIN|code)s?\b[^.]{0,40}\b(?:is |are )?shared|same (?:log-?in|password|code|PIN|account)|one (?:log-?in|account) (?:for|between)|all (?:use|log in) (?:with |as )?(?:the )?same)\b", line, re.I) and not negated(s) and not re.search(r"\b(?:no longer|stopped|removed|replaced|own|wi-?fi|mailbox)\b", line, re.I):
            r.against(u, s, "shared", day=u.day)
            break
    return r.close()


# ---------------------------------------------------------------- malware
def _devices(m: Material) -> set[str]:
    """Computers and servers in the lists of devices, by their first cell. Phones have no anti-malware software of their own."""
    out: dict[str, set[str]] = {}
    for u in _device_lists(m):
        for x in u.rows if u.kind == "ledger" else ():
            text, cells_ = norm(f"{u.label} {' '.join(x)}"), norm(" ".join(x))
            if _live(x) and (re.search(_PC + "|" + _SERVER, text, re.I) or re.search(r"\b(?:Windows|macOS)\b", text)) and not re.search(_PHONE, cells_, re.I) and not re.search(r"\b(?:printer|switch|router|firewall|access point|monitor|till)\b", norm(" ".join(x[:3])), re.I):
                out.setdefault(u.doc, set()).add(first_cell(x).lower())
    return max(out.values(), key=len, default=set())


def _console(m: Material):
    """The list of the anti-malware software: a line for every computer."""
    best, devices = None, _device_lists(m)
    for u in m.units:
        if not u.rows or u.draft or u.kind == "rule":
            continue
        own = (re.search(_AV, norm(f"{u.head} {u.label}"), re.I) or column(u, _AV + r"|\breal-?time\b|\bprotection\b|\bsignatures?\b") >= 0) and column(u, r"\b(?:device|computer|name|machine|host\w*|PC|endpoint|asset)\b") >= 0
        if (own or u in devices and column(u, _AV + r"|\bprotection\b") >= 0) and (best is None or len(u.rows) > len(best.rows)):
            best = u
    return best


_ON = r"^(?:on|yes|y|ok|active|enabled|running|healthy|protected|up to date|good|green|installed|current|✓|✔|\w+ (?:defender|antivirus))\b|\b(?:Defender|Bitdefender|Sophos|ESET|Malwarebytes|Norton|McAfee|Webroot)\b|\bactive\b"
_NO = r"\b(?:off|not|disabled|inactive|none|missing|expired|out of date|no)\b"


def _all_protected(m: Material) -> dict:
    r, u = Result(["all"]), _console(m)
    if u is not None:
        s = column(u, r"\b(?:status|state|real-?time|protection|active)\b")
        s = s if s >= 0 else column(u, _AV)
        rows = [x for x in u.rows if first_cell(x) and _live(x)]
        off = [x for x in rows if s >= 0 and (not re.search(_ON, norm(x[s]).strip(), re.I) and not days(x[s]) or re.search(_NO, norm(x[s]), re.I))]
        names, known = {first_cell(x).lower() for x in rows}, _devices(m)
        absent = sorted(known - names) if known and len(known & names) >= len(known) * .4 else []
        of = max(len(rows) + len(absent), len(known) if len(known) > len(rows) and not absent and not (known & names) else 0)
        ok = len(rows) - len(off)
        r.need["all"] = ok >= of
        r.facts.update(rows=len(rows), ok=ok, devices=len(known))
        r.add(u, f"{u.label}: {ok} of {of}", "all", day=u.day)
        if ok < of:
            r.say("count", ok=ok, of=of, names=[first_cell(x) for x in off][:6] + [a.upper() for a in absent[:max(0, 6 - len(off))]])
    elif m.pcs:
        from_pcs(m, r, "all", lambda p: p.get("av_on"))
    if not r.evidence:
        where = r"\b(?:computers?|devices?|laptops?|PCs?|servers?|machines?|endpoints?)\b"
        return shown(_AV, {"all": rf"\b(?:all|every|each|both)\b[^.]*{where}|{where}[^.]*\b(?:protected|covered|run|runs|running|have|has|with)\b|\b(?:installed|runs?|running|active|on) (?:on )?(?:all|every|each)\b"},
                     watch=_AV + r"|\bprotection\b", cell=_AV + r"|\bprotection\b")(m)
    concerns(m, r, _AV, skip=r"\b(?:phones?|signature|scan)\b", most=1)
    return r.close()


def _cells(m: Material, col: str, need: str, good: str, words: Judge, pc=None) -> dict:
    """One column of the anti-malware list in which every line has to say yes."""
    u = _console(m)
    c = column(u, col) if u is not None else -1
    if c < 0:
        return words(m)
    r = Result([need])
    rows = [x for x in u.rows if first_cell(x) and _live(x) and norm(x[c]).strip()]
    newest = max((d for x in rows for d in days(x[c], u.year)), default=None)

    def fine(cell: str) -> bool:
        cell = norm(cell).strip()
        if newest and (d := days(cell, u.year)):
            return (newest - d[-1]).days <= 7
        if n := re.search(r"\b(\d+) days?\b", cell):
            return int(n[1]) <= 7
        return bool(re.search(good, cell, re.I)) and not re.search(_NO, cell, re.I)
    ok = [x for x in rows if fine(x[c])]
    r.need[need] = bool(rows) and len(ok) == len(rows)
    r.add(u, f"{u.columns[c]}: {len(ok)} of {len(rows)}", need, day=u.day)
    if len(ok) < len(rows):
        r.say("count", ok=len(ok), of=len(rows), names=[first_cell(x) for x in rows if x not in ok][:6])
    if pc and m.pcs:
        from_pcs(m, r, need, pc)
    return r.close()


def _signatures(m: Material) -> dict:
    pc = lambda p: p["av_signature_age"] <= 7 if p.get("av_signature_age") is not None else None  # noqa: E731
    return _cells(m, r"\b(?:signatures?|definitions?|updated|version|last update|engine)\b", "fresh", r"\b(?:up[- ]to[- ]date|current|latest|today|automatic\w*|ok|yes|on)\b", shown(
        _AV, {"fresh": r"\b(?:up[- ]to[- ]date|updat\w+ (?:itself|themselves|automatically|every|daily|hourly|on (?:its|their) own|several)|automatic\w* updat\w+|(?:signatures?|definitions?)\b[^.]*\b(?:updat\w+|daily|hour\w*|current|latest|day old|automatic\w*)|kept (?:up to date|current)|latest (?:version|definitions|signatures))\b"},
        watch=r"\b(?:signatures?|definitions?|virus updates?)\b|" + _AV + r"[^.]*\bupdat", pc=pc), pc)


def _stopped(m: Material) -> dict:
    pc = lambda p: p.get("av_realtime")  # noqa: E731
    what = r"\b(?:files?|downloads?|malware|virus\w*|threats?|trojans?|attachments?|items?)\b"
    return _cells(m, r"\b(?:real-?time|on-access|live|protection|status|state)\b", "blocks", _ON, shown(
        _AV, {"blocks": rf"\b(?:real-?time|on-access|live) (?:protection|scanning|scan)?|\b(?:block\w*|quarantin\w*|stopp?\w*|caught|prevent\w*|remov\w+|clean\w*)\b[^.]*{what}|{what}[^.]*\b(?:block\w*|quarantin\w*|stopped|caught|prevented|removed)\b|\bscans? (?:files|everything|attachments|each|every)[^.]*\b(?:open\w*|download\w*|access\w*|arriv\w*)\b"},
        watch=r"\breal-?time\b", pc=pc), pc)


def _websites(m: Material) -> dict:
    pc = lambda p: p.get("web_protection")  # noqa: E731
    return _cells(m, r"\b(?:web|SmartScreen|browsing|network protection|URL|internet)\b", "web", _ON, shown(
        r"\b(?:web|websites?|browsing|browsers?|SmartScreen|DNS|links?|internet|URLs?|pages?|sites?)\b", {"web": r"\b(?:web (?:protection|filter\w*|shield|control|security|guard)|SmartScreen|safe browsing|(?:DNS|content|URL) filter\w*|safe links|network protection|(?:dangerous|malicious|bad|harmful|phishing|known) (?:web ?)?(?:sites?|pages?|links?|URLs?)[^.]*\b(?:block\w*|stopp?\w*|filter\w*|warn\w*)|(?:block\w*|stopp?\w*|filter\w*|warn\w*)\b[^.]*\b(?:dangerous|malicious|bad|harmful|phishing|known|websites?))\b"},
        watch=r"\b(?:web (?:protection|filter\w*)|SmartScreen|safe browsing)\b", pc=pc), pc)


def _apps(m: Material) -> dict:
    """A list of approved apps, and something that keeps out the others."""
    r = Result(["approved", "blocked"])
    near = r"\b(?:apps?|applications?|software|programs?|allow-?list\w*|whitelist\w*|app store|play store|managed store)\b"
    find(m, r, near, {"approved": r"\b(?:approved (?:list|apps?|applications?|software|programs?)|list of (?:approved|allowed|permitted)|allow-?list\w*|whitelist\w*|(?:apps?|programs?|software) (?:we|that are|on) (?:publish|allow|approve|approved|the (?:approved )?list)|published|only (?:the |those |these |apps |approved |software )[^.]{0,40}\b(?:installed|allowed|list|publish|approved)|managed (?:store|Google Play)|company portal)\b",
                      "blocked": r"\b(?:only\b[^.]{0,60}\b(?:can|may|be) (?:be )?(?:installed|used|run|added)|(?:cannot|can't|not|nobody can|no[- ]one can|unable to|may not|must not|stops?|prevents?|blocks?|don't|do not)\b[^.]{0,40}\binstall\w*|users may install programs: no|install\w*[^.]{0,30}\b(?:blocked|disabled|not (?:possible|allowed|permitted)|needs? (?:an )?admin|only (?:by|through|from)))\b"},
         (RULE, IS, DONE), denied=True)
    if not r.evidence:
        fallback(m, r, near, {"approved": r"\b(?:approved|allow-?list|whitelist|install)\b"})
        return r.close()
    if all(e["kind"] in ("rule", "notice") for e in r.evidence):
        r.say("rule_only")
    if _has_phones(m) and not any(re.search(_PHONE + r"|\b(?:managed store|Intune|MDM|app store|play store|devices?)\b", norm(f"{e['quote']} {e['name']} {e['label']}"), re.I) for e in r.evidence if e["need"] != "concern"):
        r.say("things", things=["phone"])
    concerns(m, r, r"\bapps?\b[^.]*\binstall|\binstall\w*[^.]*\bapps?\b", most=1)
    return r.close()


# ---------------------------------------------------------------- what goes beyond the devices
def _responsible(m: Material) -> dict:
    """A person or a role that is responsible for security. "Everybody" is nobody."""
    who = r"(?:[A-Z][a-z]+ [A-Z][a-z]+|\b(?:[Dd]irector|[Mm]anager|[Oo]fficer|[Ll]ead|[Hh]ead|[Oo]wner|[Pp]artner|[Aa]dministrator|CISO|DPO)\b)"
    r = Result(["who"])
    for u, s, k in said(m, _SECURITY + r"|\b(?:responsib\w+|accountable|in charge)\b", (RULE, IS, DONE)):
        line = norm(s)
        if u.rows and column(u, r"\b(?:responsib\w+|role|function|task|duty)\b") < 0:
            continue
        if re.search(r"\b(?:responsib\w+|accountable|in charge|looks after|leads? on|owns?|owner|(?:security|protection) (?:lead|officer|manager))\b", line, re.I) and re.search(_SECURITY, line + " " + norm(u.head) + " " + norm(m.by_id[u.doc].text[:400]), re.I) and re.search(who, line) and not negated(s) and not re.search(r"\b(?:everyone|everybody|all staff|each of us) (?:is|are) responsible", line, re.I):
            if not r.evidence or u.kind in ("rule", "ledger") and r.evidence[0]["kind"] not in ("rule", "ledger"):
                r.evidence.clear()
                r.got("who", u, s, day=u.day)
    if not r.evidence:
        fallback(m, r, _SECURITY, {"who": r"\bresponsib\w+|\bin charge\b|\bwho\b"})
    return r.close()


def _policy(m: Material) -> dict:
    """A paper with the rules for security that is in force and approved, and that somebody has looked at in the last two years."""
    r = Result(["paper", "approved"])
    names = r"\b(?:(?:information|cyber|IT|data)[ -]?(?:security|safety)|acceptable use|IT|computer|security|data protection)\b[^.]{0,30}\b(?:polic(?:y|ies)|rules|handbook|standard|guidelines)\b|\bstaff handbook\b"
    papers = [p for p in m.papers if re.search(names, norm(f"{p.title} {p.name}"), re.I) and p.units]
    live = [p for p in papers if not p.draft]
    if not live:
        if papers:
            r.against(papers[0].units[0], next((s for s, _ in papers[0].units[0].sentences), papers[0].title), "draft")
        else:
            hit = next(((u, s) for u, s, k in said(m, names, (RULE, IS, DONE, WEAK)) if re.search(names, norm(s), re.I)), None)
            if hit:
                r.against(*hit, "says_no" if negated(hit[1]) else "only_named")
        return r.close()
    p = max(live, key=lambda p: (bool(re.search(r"\bsecurity\b", norm(p.title), re.I)), len(p.units)))
    text, start = norm(p.text), next((u for u in p.units if u.sentences), p.units[0])
    r.got("paper", start, next((s for s, k in start.sentences if k in (RULE, IS)), p.title))
    if ok := re.search(r"(?m)^.*\b(?:approved|signed off|authorised|adopted|agreed)\b.*$|^.*\b(?:last )?review(?:ed)?\b.*\d{4}.*$", text, re.I):
        r.got("approved", start, ok.group().strip("| "))
    seen = [d for line in text.split("\n") if re.search(r"\b(?:approved|review(?:ed)?|effective|in force|version|updated|revised|issued|date|adopted)\b", line, re.I) and not re.search(r"\bnext\b|\bdue\b", line, re.I) for d in days(line) if d <= m.base] or [d for d in days(p.effective or "") if d <= m.base]
    for q in live:          # a review that was announced and has not happened
        head = norm("\n".join(q.text.split("\n")[:25]))
        if (due := re.search(r"next review[^\n]{0,40}", head, re.I)) and (when := days(due.group()) or days(_below(q, r"\bnext review\b"))) and max(when) < m.base:
            r.against(q.units[0], due.group(), "review_due", paper=q.title, day=max(when).isoformat())
            break
    if seen:
        r.facts["last"] = max(seen).isoformat()
        if (m.base - max(seen)).days > 2 * YEAR:
            r.say("old", day=max(seen).isoformat(), days=(m.base - max(seen)).days)
    return r.close()


def _below(p, heading: str) -> str:
    """What stands under a heading in the first table of a paper."""
    for u in p.units:
        if u.rows and (c := column(u, heading)) >= 0:
            return " ".join(x[c] for x in u.rows)
    return ""


def _data(m: Material) -> dict:
    """What data there is, where it is, and who may see it."""
    r = Result(["what", "where", "who"])
    cols = {"what": r"\b(?:data|information|type|records?|what|category|asset|description)\b", "where": r"\b(?:where|location|system|stored|held in|kept|place|folder|application)\b", "who": r"\b(?:who|access|owner|responsible|seen by|department|team|users?)\b"}
    best, devices = (), _device_lists(m)
    for u in m.units:
        if u.rows and not u.draft and u not in devices and re.search(_DATA + r"|\b(?:data|information|folders?|shares?|permissions)\b", norm(f"{u.head} {u.label} {' '.join(u.columns)}"), re.I) and column(u, r"\b(?:released|port|MFA|last (?:working )?day|backup)\b") < 0:
            at = {k: column(u, p) for k, p in cols.items()}
            n = sum(i >= 0 for i in at.values())
            if n >= 2 and (not best or n > best[0]):
                best = n, u, at
    if not best:
        best = next(((3, u, at) for u in m.units if u.rows and not u.draft and u not in devices and min((at := {k: column(u, p) for k, p in {"what": r"^(?:what|kind|type|data)\b", "where": r"^(?:where|place|location|system)\b", "who": r"^(?:who (?:may|can|has)|access|seen by)\b"}.items()}).values()) >= 0), ())
    if best:
        _, u, at = best
        r.need.update({k: i >= 0 for k, i in at.items()})
        r.facts["rows"] = len(u.rows)
        r.add(u, _shape(u), ",".join(k for k, v in r.need.items() if v), day=u.day, rows=len(u.rows))
        if empty := [x for x in u.rows if any(i >= 0 and not filled(x[i]) for i in at.values())]:
            r.against(u, pairs(u, empty[0]), "blanks", cells=sum(not filled(x[i]) for x in u.rows for i in at.values() if i >= 0), rows=len(u.rows))
        return r.close()
    find(m, r, _DATA, {"what": _DATA, "where": r"\b(?:stored|kept|held|saved|in (?:the )?(?:folder|drive|safe|cabinet|SharePoint|cloud)|on (?:the )?(?:server|drive|NAS))\b", "who": r"\b(?:only\b[^.]{0,50}\b(?:access|see|open|read|have)|(?:access|see|open|read)\b[^.]{0,40}\bonly|restricted|limited to|need[- ]to[- ]know|permissions?)\b"}, (RULE, IS, DONE), denied=True, lists=False)
    if r.evidence:
        r.say("no_list")
    else:
        fallback(m, r, _DATA, {"what": _DATA})
    return r.close()


def _backups(m: Material) -> dict:
    """Backups that really ran: a log, a report or a setting, and no failure that nobody looked at."""
    r, best, bad = Result(["done"]), None, []
    for u in m.units:
        if not u.rows or u.draft or not re.search(_BACKUP, norm(f"{u.head} {u.label} {' '.join(u.columns)}"), re.I):
            continue
        for x in u.rows:
            text, when = norm(" / ".join(x)), [d for d in days(" / ".join(x), u.year) if d <= m.base]
            if re.search(r"\b(?:fail\w*|error|incomplete|missed|not (?:run|completed|done)|aborted)\b", text, re.I):
                if when and (m.base - max(when)).days <= 60:
                    bad.append((max(when), u, x))
            elif when and re.search(r"\b(?:ok|success\w*|completed?|done|good|yes|passed|finished|✓)\b", text, re.I) and (best is None or max(when) > best[0]):
                best = max(when), u, x
    if best:
        r.got("done", best[1], pairs(*best[1:]), day=best[0])
        r.facts["last"] = best[0].isoformat()
        if (m.base - best[0]).days > 45:
            r.say("old", day=best[0].isoformat(), days=(m.base - best[0]).days)
        if len(bad) >= 2:
            r.against(bad[-1][1], pairs(*bad[-1][1:]), "failed", count=len(bad))
        return r.close()
    when = r"\b(?:every (?:night|day|evening|hour|\d+ hours|week\w*|sunday|friday|month)|nightly|daily|hourly|weekly|monthly|each (?:night|day|evening|week)|overnight|automatic\w*|at \d{1,2}[:.]\d\d)\b"
    return shown(_BACKUP, {"done": rf"{_BACKUP}[^.]*(?:{when})|(?:{when})[^.]*{_BACKUP}|\b(?:last|latest) (?:successful )?backup\b"}, watch=_BACKUP, skip=r"\b(?:phone|generator|power|router|line)\b")(m)


def _training(m: Material) -> dict:
    """Training that took place in the last year, about phishing or the like, and for everybody."""
    r, best, missing = Result(["held"]), None, []
    topic = r"\b(?:phish\w*|security|cyber\w*|data protection|GDPR|passwords?|scams?|fraud|suspicious|privacy|awareness)\b"
    for u in m.units:
        if u.draft or not re.search(_TRAIN, norm(u.about()), re.I) or not re.search(topic, norm(u.about()), re.I):
            continue
        for x in u.rows:
            text = norm(pairs(u, x))
            if not re.search(topic, f"{text} {norm(u.label)} {norm(u.head)}", re.I):
                continue
            when = [d for d in days(" / ".join(x), u.year) if d <= m.base]
            if when and not re.search(r"\b(?:booked|planned|postponed|cancelled|to do)\b", text, re.I):
                if best is None or max(when) > best[0]:
                    best = max(when), u, pairs(u, x)
            elif re.search(r"\b(?:not (?:yet )?(?:done|completed|attended|started)|outstanding|overdue|no|missed|absent|booked|to do)\b", " ".join(norm(c) for c in x), re.I) or column(u, r"\b(?:date|completed|attended|done)\b") >= 0 and not when:
                missing.append((u, x))
        for s, k in u.sentences:
            if k in (DONE, IS) and re.search(_TRAIN, norm(s), re.I) and not negated(s) and re.search(r"\b(?:did|done|held|took|ran|attended|completed|had|gave|given|sat|finished|was|were|last)\b", norm(s), re.I):
                when = [d for d in days(s, u.year) if d <= m.base] or ([u.day] if u.day and u.day <= m.base else [])
                if when and (best is None or max(when) > best[0]):
                    best = max(when), u, s
    if best:
        r.got("held", best[1], best[2], day=best[0])
        r.facts["last"] = best[0].isoformat()
        if (m.base - best[0]).days > YEAR:
            r.say("old", day=best[0].isoformat(), days=(m.base - best[0]).days)
        for u, s, k in said(m, r"\b(?:course|training|talk|session)\b", (IS, DONE), lists=False):          # "done by 29 of 34"
            if not missing and short_of(norm(s)) and re.search(topic + "|" + _TRAIN, norm(s), re.I):
                r.against(u, s, day=u.day)
                break
        if missing:
            r.against(missing[0][0], pairs(*missing[0]), "not_everybody", count=len(missing))
        concerns(m, r, _TRAIN, most=1)
        return r.close()
    find(m, r, _TRAIN, {"held": r"\b(?:every (?:year|\w+ months?)|annual\w*|yearly|once a year|must (?:complete|attend|take)|new (?:starters?|joiners?|staff)|all staff|everyone|induction)\b"}, (RULE, IS), ("rule", "notice"), lists=False)
    if r.evidence:
        r.need["held"] = False
        r.say("rule_only")
    else:
        fallback(m, r, _TRAIN, {"held": topic})
    return r.close()


def _contacts(m: Material) -> dict:
    """Numbers and addresses that are needed when something has happened, inside and outside."""
    how = r"(?:\+?\d[\d ()-]{7,}\d|\b(?:ext(?:ension)?\.?|x) ?\d{2,5}\b|[\w.+-]+@[\w.-]+)"
    groups = {"inside": r"\b(?:IT|manager|director|officer|lead|owner|head|MD|office|security|duty)\b", "outside": r"\b(?:supplier|support|provider|police|action fraud|report fraud|ICO|NCSC|insur\w+|bank|lawyer|solicitor|broadband|hosting|authority|forensic\w*|company|ltd|agency|customer)\b"}
    r = Result(groups)
    for u in m.units:
        if u.draft or not re.search(how, norm(u.text)) or not re.search(_INCIDENT + r"|\b(?:emergency|contacts?|who to (?:call|ring|tell)|call list|out of hours)\b", norm(f"{u.about()} {m.by_id[u.doc].title}"), re.I):
            continue
        for s in [pairs(u, x) for x in u.rows] or [*(x for x, _ in u.sentences), *u.text.split("\n")]:
            for need, p in groups.items() if re.search(how, norm(s)) else ():
                if not r.need[need] and re.search(p, norm(s), re.I):
                    r.got(need, u, s, day=u.day)
    if not r.evidence:
        fallback(m, r, _INCIDENT, {"inside": r"\b(?:ring|call|tell|contact|phone)\b"})
    return r.close()


def _suppliers(m: Material) -> dict:
    """A list of the suppliers that matter, and what was looked at before they were trusted."""
    r = Result(["list", "checked"])
    for u in m.units:
        if not u.rows or u.draft or not re.search(r"\b(?:suppliers?|vendors?|providers?|processors?|third part\w+|contractors?|partners?)\b", norm(f"{u.head} {u.label} {' '.join(u.columns)}"), re.I) or column(u, r"\b(?:port|released|last (?:working )?day)\b") >= 0:
            continue
        c = column(u, r"\b(?:check\w*|review\w*|assess\w*|risk|contract|DPA|agreement|certificat\w+|ISO|security|questionnaire|approved|due diligence|NDA|terms)\b")
        if not r.need["list"] or c >= 0 and not r.need["checked"]:
            r.got("list", u, _shape(u), day=u.day, rows=len(u.rows))
            if c >= 0:
                _share(r, u, c, "checked", lambda v: filled(v) and not re.match(_NOT_GIVEN, norm(v).strip(), re.I))
    if r.evidence:
        return r.close()
    find(m, r, r"\b(?:suppliers?|vendors?|providers?|processors?|third part\w+|contractors?)\b", {"checked": r"\b(?:check\w*|assess\w*|due diligence|questionnaire|references?|certificat\w+|before (?:we|they|signing)|contracts?|NDA|data processing agreement|DPA|confidentiality)\b"}, (RULE, IS, DONE), lists=False)
    if r.evidence and all(e["kind"] == "rule" for e in r.evidence):
        r.say("rule_only")
    if not r.evidence:
        fallback(m, r, _SUPPLIER, {"checked": r"\bcheck\w*|\bassess\w*"})
    return r.close()


def _recovery(m: Material) -> dict:
    """What has to work again first, how fast, and how work goes on until then."""
    near = r"\b(?:recover\w*|comes? back|back first|has to work first|back (?:within|on the same)|business continuity|disaster|BCP|DR plan|(?:systems?|server|internet|power|IT) (?:is |are |goes |go |fails?|failure|down|outage)|back up and running|carry on|priority|priorities|outage|contingency|by hand|on paper)\b"
    needs = {"order": r"\b(?:first|priority|priorities|order (?:of|in which)|critical systems?|most important|RTO)\b", "time": r"\b(?:within|in|after|up to|no longer than|maximum|RTO|RPO)\b[^.]{0,24}\b(?:\d+|one|two|three|four|half|a)\b[^.]{0,12}\b(?:hours?|days?|working days?|minutes)\b",
             "how": r"\b(?:on paper|by hand|manual\w*|paper forms?|spare|replacement|other (?:site|branch)|from home|mobile|hotspot|work-?around|in the meantime|until then|restore\w*)\b"}
    r = Result(needs)
    for u in m.units:
        if u.rows and not u.draft and re.search(near, norm(f"{u.head} {u.label}"), re.I):
            c = {"order": column(u, r"\b(?:order|priority|first|rank|no)\b"), "time": column(u, r"\b(?:RTO|within|hours|time|how (?:fast|long|soon)|max\w*|back by)\b"), "how": column(u, r"\b(?:how|until then|meantime|work-?around|manual|fallback|without)\b")}
            if any(i >= 0 for i in c.values()):
                r.need.update({k: r.need[k] or i >= 0 for k, i in c.items()})
                r.add(u, _shape(u), ",".join(k for k, i in c.items() if i >= 0), day=u.day)
    left = {k: p for k, p in needs.items() if not r.need[k]}
    find(m, more := Result(left), near, left, (RULE, IS, DONE), ("rule", "record", "notice", "contract"), lists=False, skip=r"\b(?:account|password)\b")
    r.evidence += more.evidence
    r.need.update({k: True for k, v in more.need.items() if v})
    if not r.evidence:
        fallback(m, r, near, needs)
    return r.close()


def _encrypted(m: Material) -> dict:
    """Laptops that can be lost, and what is sent out."""
    near = r"\b(?:encrypt\w*|BitLocker|FileVault|TLS|HTTPS|SFTP|S/MIME|secure (?:link|transfer|portal))\b"
    r = Result(["device", "sent"])
    for u in _device_lists(m):
        if (c := column(u, near)) >= 0:          # what can be carried away; a desktop computer is not asked
            away = [x for x in u.rows if re.search(r"\b(?:laptops?|notebooks?|tablets?|phones?|MacBooks?|Surface|ThinkPad|Latitude)\b", norm(" ".join(x)), re.I)]
            _share(r, replace(u, rows=away or u.rows), c, "device", lambda v: bool(re.search(r"^(?:yes|y|on|enabled|BitLocker|FileVault|encrypted|✓|built-in|device)\b", norm(v).strip(), re.I)))
            break
    left = {k: p for k, p in {"device": r"\b(?:laptops?|disks?|drives?|devices?|computers?|BitLocker|FileVault|phones?|hard)\b", "sent": r"\b(?:sent|send|sending|transfer\w*|e-?mail\w*|TLS|HTTPS|SFTP|portal|link|upload\w*|transit|website)\b"}.items() if not any(k in e["need"].split(",") for e in r.evidence)}
    find(m, more := Result(left), near, left, (IS, DONE, RULE), skip=r"^(?:supplier|vendor|provider|company|service)\w*: ")
    r.evidence += more.evidence
    r.need.update({k: True for k, v in more.need.items() if v})
    if not r.evidence:
        fallback(m, r, near, {"device": near})
        return r.close()
    if all(e["kind"] == "rule" for e in r.evidence):
        r.say("rule_only")
    if m.pcs:
        from_pcs(m, r, "device", lambda p: p.get("encrypted"))
    concerns(m, r, near)
    return r.close()


def _history(m: Material) -> dict:
    """What has happened in the past. "Nothing" is an answer as well."""
    r = Result(["told"])
    event = r"\b(?:wrong (?:person|address|lender|client|customer|recipient|party)|quarantin\w+|clicked (?:on )?|phish\w+|ransomware|hacked|stolen|lost (?:a |the |his |her )?(?:laptop|phone|tablet|papers|folder|stick)|breach|virus|attack\w*|fake (?:invoice|e-?mail)|made to look like|broken into|strange sign-?in)\b"
    hits = []
    for u in m.units:
        book = re.search(r"\b(?:incidents?|breach(?:es)?|near miss(?:es)?|what happened|security events?)\b(?!.*\b(?:plan|procedure|response)\b)", norm(f"{u.head} {u.label}"), re.I)
        for s, k in lines(u) if not u.draft and u.kind in ("record", "notice", "ledger") else ():
            if s.startswith("Subject"):
                continue
            day = max((d for d in [*days(s, u.year), *([u.day] if u.day else [])] if d <= m.base), default=None)
            if k in (DONE, IS) and day and (re.search(event, norm(s), re.I) or book and k == DONE):
                hits.append((bool(book) + len(m.hint & set(tokenize(norm(s)))), day, u, s))
            elif re.search(r"\bno (?:security )?(?:incidents?|breach(?:es)?)\b", norm(s), re.I):
                hits.append((0, day or date.min, u, s))
    for _, day, u, s in sorted(hits, key=lambda h: (-h[0], -h[1].toordinal()))[:4]:
        r.got("told", u, s, day=None if day == date.min else day)
    return r.close()


_CERTS = r"\b(?:ISO(?:/IEC)? ?270\d\d|SOC ?[12]|Cyber Essentials(?: Plus)?|TISAX|PCI[- ]DSS)\b"


def _certified(m: Material) -> dict:
    """Which certificates the company has itself, and until when."""
    r, no = Result(["told"]), None
    for u, s, k in said(m, _CERTS, (IS, DONE, WEAK, RULE)):
        line = norm(s)
        if m.hint and (name := next((t for t in ("27001", "tisax", "soc") if t in m.hint), "")) and not re.search(rf"\b{name}\b", line, re.I):
            continue          # the customer asks for this one
        if not re.search(_CERTS, line, re.I) or re.search(r"\b(?:suppliers?|vendors?|their|provider|hosting|data cent\w+)\b", line, re.I):
            continue
        cells_ = [c.strip() for c in re.split(r" / |: ", line)]
        if negated(s) or any(re.match(r"(?:no|none|not)\b", c, re.I) for c in cells_) or k == WEAK or re.search(r"\b(?:want us to|asks? for|would (?:need|like)|by the end of)\b", line, re.I):
            no = no or (u, s)
        elif until := days(s, u.year):
            r.got("told", u, s, day=u.day)
            if max(until) < m.base:
                r.say("ran_out", day=max(until).isoformat())
        elif not r.evidence and re.search(r"\b(?:certified|certificate|valid|passed|hold|awarded|yes)\b", line, re.I):
            r.got("told", u, s, day=u.day)
    if no and (not r.evidence or any(w[0] == "ran_out" for w in r.why)):
        r = Result(["told"])
        r.against(*no, "says_no")
    elif not r.evidence:
        fallback(m, r, _CERTS, {"told": _CERTS})
    return r.close()


def _plain(near: str, rule_ok: bool = True, skip: str = "", dated_: bool = False) -> Judge:
    """A topic that needs no more than a sentence about it. A denial is an answer as well."""
    def run(m: Material) -> dict:
        r = Result(["told"])
        hits = [(u, s, k) for u, s, k in said(m, near, (IS, DONE, RULE, WEAK)) if re.search(near, norm(s if u.sentences else f"{u.label} {s}"), re.I) and not (skip and re.search(skip, norm(s), re.I))]
        firm = [x for x in hits if x[2] != WEAK]
        if not firm:
            fallback(m, r, near, {"told": near})
            return r.close()
        late = lambda x: dated_ and bool(d := days(x[1], x[0].year)) and max(d) >= m.base  # noqa: E731 - a policy that is still running goes before one that has run out
        u, s, k = max(firm, key=lambda x: (late(x), len(m.hint & set(tokenize(norm(f"{x[0].label} {x[1]}")))), x[2] in (IS, DONE) or rule_ok, not _denies(x[0], x[1]), x[0].kind != "notice", x[0].day or date.min, min(len(x[1]), 160)))
        if _denies(u, s):
            r.against(u, s, "says_no", day=u.day)
            return r.close()
        r.got("told", u, s, day=u.day)
        if not rule_ok and (k == RULE or u.kind == "rule" and not u.rows):
            r.say("rule_only")
        if re.search(r"\bwe ask (?:them|for|that|our)\b", norm(s), re.I):
            r.say("weak")
        when = days(s, u.year) or ([u.day] if u.day else []) or days(u.head) or (days(" ".join(x.text for x in m.units if x.doc == u.doc)[:3000], u.year) if dated_ else [])
        if past := [d for d in when if d <= m.base]:
            r.facts["last"] = max(past).isoformat()
        until = r"\b(?:until|expir\w+|valid|renew\w*|runs? out|to)\b"
        if dated_ and when and max(when) < m.base:
            if re.search(until, norm(s), re.I):
                r.say("ran_out", day=max(when).isoformat())
            elif (m.base - max(when)).days > YEAR:
                r.say("old", day=max(when).isoformat(), days=(m.base - max(when)).days)
        concerns(m, r, near, skip, most=1)
        for v in m.units if len(r.evidence) < 2 else ():          # another line of a list, or the next sentence, tells another story
            told = [pairs(v, x) for x in v.rows] if re.search(near, norm(f"{v.label} {' '.join(v.columns)}"), re.I) and not v.draft else [x for x, _ in v.sentences] if v is u else []
            if odd := next((x for x in told if x != s and re.search(r"\bnever (?:got|came|returned|given)|\bnot (?:returned|given back|known|found)|\bmissing\b|\blost\b|\bno \w+ there\b|\bnot there\b", norm(x), re.I)), None):
                r.against(v, odd, day=v.day)
                break
        c = next((i for i, n in enumerate(u.columns) if u.rows and re.search(near, norm(n), re.I)), -1)
        if c > 0 and len(u.rows) > 1:          # the column is there, and not every line has something in it
            fine = [x for x in u.rows if filled(x[c]) and not re.match(_NOT_GIVEN, norm(x[c]).strip(), re.I)]
            if len(fine) < len(u.rows):
                r.say("count", ok=len(fine), of=len(u.rows), names=[first_cell(x) for x in u.rows if x not in fine][:6])
        return r.close()
    return run


def _denies(u, s: str) -> bool:
    """"We have none of our own", or a line of a form whose answer begins with "no"."""
    return negated(s) or bool(re.search(r"\b(?:none of (?:our|its|their) own|we have none|no such|not restricted|never had)\b", norm(s), re.I)) or bool(u.rows) and any(re.match(r"[\"'(]*(?:no|none|not|never)\b", v.split(": ", 1)[-1], re.I) for v in norm(s).split(" / "))


def _tells(m: Material) -> dict:
    """Are customers told when their data is affected? "The client was told the price" stands in papers about something else."""
    near = r"\b(?:customers?|clients?|people|persons)\b[^.]*\b(?:inform\w*|told|notif\w+|let know|rung|contacted)\b|\b(?:inform\w*|tell\w*|notif\w+|ring\w*|contact\w*)\b[^.]*\b(?:customers?|clients?|(?:people|persons) (?:concerned|affected))\b"
    about = r"\b(?:incidents?|breach\w*|attack\w*|affected|leak\w*|wrong (?:address|person|client|customer)|data loss|goes wrong|emergency)\b"
    return _plain(near)(replace(m, papers=[replace(p, units=[u for u in p.units if re.search(about, norm(f"{p.title} {u.label} {u.text}"), re.I)]) for p in m.papers]))


_ON_WORDS = r"\b(?:on|enabled|active|automatic\w*|itself|themselves|by themselves|on their own|overnight|switched on|turned on|yes)\b"
_RULES_IN = r"\b(?:(?:firewall|router|inbound|port|incoming)(?:\W+\w+){0,2}? (?:rules?|openings?|forward\w*)|port forward\w*|ports?|openings?|firewall rules|rules on the (?:firewall|router))\b"
_PLACE = r"\b(?:doors?|locks?|locked|keys?|key ?(?:card|fob|code)s?|fobs?|badges?|alarms?|CCTV|visitors?|reception|server (?:room|cupboard|cabinet)|entrance|sign(?:ed)? in|escort\w*)\b"

SPECS: dict[str, Judge] = {
    # Govern
    "responsible": _responsible,
    "policy": _policy,
    "it-supplier": _managed,
    "cloud-terms": _promised,
    "suppliers": _suppliers,
    # Identify
    "network-map": _map,
    "devices": _computers,
    "cloud-list": _clouds,
    "own-devices": _own_devices,
    "data": _data,
    "disposal": shown(r"\b(?:dispos\w+|recycl\w+|old (?:computers?|laptops?|PCs?|disks?|drives?|phones?|equipment|kit)|wip(?:e|ed|ing)|shred\w*|destroy\w*|destruction|WEEE|scrap\w*)\b", {
        "wiped": r"\b(?:wip(?:e|ed|es|ing)|shred\w*|destroy\w*|destruction|eras\w+|overwrit\w+|certificat\w+|drill\w*|factory reset|data (?:is |are |was )?removed)\b"}, skip=r"\b(?:tries|attempts|cardboard|pallets?)\b", watch=r"\b(?:clear\w*|wip(?:e|ed|ing)|dispos\w+|erased?|old (?:phones?|laptops?|computers?|disks?))\b"),
    "lessons": dated(_INCIDENT + r"|\b(?:near miss|exercise|table-?top|drill|rehearsal|lessons?(?: learned)?|post-?mortem)\b", act=r"\b(?:lessons?|learned|learnt|changed|since then|as a result|exercise|table-?top|drill|rehears\w+|practised|walked through|reviewed|discussed|follow(?:ed)?[- ]up|improv\w+|post-?mortem|afterwards)\b", skip=r"\b(?:fire|evacuation|first aid|accident)\b"),
    # Protect
    "joiners": rule(r"\b(?:new (?:starters?|accounts?|users?|people|joiners?|staff|employees?|log-?ins?)|joiners?|starters?|accounts? (?:must|is|are|for|will)|user accounts?|requests? (?:an? )?(?:account|access|log-?in)|access requests?|onboarding)\b", {
        "ask": r"\b(?:request\w*|ask\w*|appl(?:y|ies|ied)|forms?|tickets?|tell|emails?|fill\w* in|raised?|submit\w*|lets? \w+ know|notif\w+|sends?)\b", "yes": r"\b(?:approv\w*|authoris\w*|sign(?:s|ed)?[- ]?off|agree[sd]?|permission|says? yes|yes or no|confirm(?:s|ed)?|decides?|OKs?)\b"}),
    "own-account": _unique,
    "sign-in": _sign_in,
    "leavers": _leavers,
    "old-accounts": dated(r"\b(?:accounts?|users?|log-?ins?|guest|mailbox(?:es)?|licen[cs]es)\b", skip=r"\b(?:last (?:working )?day|leavers?|wi-?fi|firewall|ports?|software|programs?|admin rights|password)\b", watch=r"\b(?:guest|old|unused|test|former) (?:accounts?|users?|log-?ins?)\b"),
    "mfa": _mfa,
    "admin-separate": _separate,
    "admin-review": dated(_ADMIN + r"|\b(?:privileges|(?:access |special )?rights|permissions)\b", act=r"\b(?:review\w*|check\w*|went through|gone through|remov\w*|taken away|took away|revoked|withdrawn|reduced|no longer (?:has|have)|downgraded|disabled|deleted|lost (?:his|her|their))\b", skip=r"\b(?:firewall|router|password|software|programs?|interface|page)\b"),
    "supplier-accounts": _third,
    "password-length": _length,
    "guessing": _brute,
    "password-help": _good_passwords,
    "password-leak": _leaked,
    "default-passwords": first(shown(r"\b(?:default|factory|initial|out[- ]of[- ]the[- ]box|from the box|supplied|preset|pre-set|sticker)\b", {"changed": r"\b(?:chang\w+|replac\w+|reset|new (?:one|password))\b"}, watch=r"\b(?:default|factory|initial|sticker|same as always)\b[^.]*|" + _PW, skip=r"\b(?:wi-?fi|expir\w+|month|rule)\b"), rule(_PW, {"changed": r"\b(?:default|factory|initial)\b[^.]*\bchang\w+"})),
    "training": _training,
    "firewall": _protected_by_firewall,
    "inbound": _default_deny,
    "port-approval": _approved,
    "port-review": dated(_RULES_IN, also=_old_rules),
    "router-password": shown(_FW, {"changed": r"\b(?:passwords?|passphrases?|credentials|log-?in)\b[^.]*\b(?:changed|replaced|reset|new|unique|random|set to|different)\b|\b(?:changed|replaced|reset|new|unique|random)\b[^.]*\b(?:passwords?|passphrases?|credentials)\b|\bno longer the default\b"},
                             watch=rf"(?:{_FW}|\b(?:default|factory|sticker)\b)[^.]*{_PW}|{_PW}[^.]*(?:{_FW}|\b(?:default|factory|sticker)\b)", skip=r"\bwi-?fi\b", cell=r"\b(?:default|admin) password\b"),
    "router-admin": shown(_FW + r"|\b(?:admin(?:istration)?|management|configuration|web) (?:page|interface|console|panel|access|portal)\b|\bremote (?:management|administration|admin)\b", {
        "closed": r"\b(?:(?:admin\w*|management|web|remote|configuration|WAN)\b[^.]*\b(?:off|disabled|closed|blocked|only (?:from |answers? |on |reachable |works? |inside|available )|(?:not|n't|never) (?:be )?(?:reachable|available|accessible|open(?:ed)?|visible|reached|exposed|possible)|inside (?:only|the)|internal(?:ly)? only|LAN only|local(?:ly)? only|allow-?list|MFA|(?:our|the) (?:own )?IP)|(?:off|disabled|closed|turned (?:that )?off)\b[^.]*\b(?:remote (?:management|admin\w*)|WAN|from (?:the )?(?:outside|internet)))\b"},
        watch=r"\b(?:admin\w*|management|remote (?:management|admin\w*)|web interface)\b[^.]*\b(?:internet|outside|WAN)\b", denied=True, skip=r"\b(?:Defender|Bitdefender|Google|Microsoft|server|user)\b"),
    "firmware": _firmware,
    "laptop-firewall": shown(r"\b(?:Windows (?:Defender )?Firewall|software firewall|(?:built-in|personal|host|own|laptop) firewall|firewall)\b", {"on": rf"\bfirewalls?\b[^.]*{_ON_WORDS}|\b(?:on|enabled|active|runs?|switched on|turned on)\b[^.]*\bfirewalls?\b"},
                             pc=lambda p: p.get("firewall_on"), skip=r"\b(?:rules?|router|firmware|FortiGate|Firebox|SonicWall|DrayTek|office firewall|boundary|perimeter|site)\b", watch=r"\b(?:Windows|software|laptop|built-in|own) firewall\b", cell=r"\bfirewall\b"),
    "remote": _remote,
    "screen-lock": _locked,
    "lockout": _tries,
    "pin": _pin,
    "encryption": _encrypted,
    "supported": _supported,
    "retire": _unsupported,
    "auto-update": shown(_UPDATE, {"auto": rf"\bautomatic\w*\b[^.]*{_UPDATE}|{_UPDATE}[^.]*\b(?:automatic\w*|themselves|itself|on their own|by themselves|overnight|at night|switched on|turned on|enabled)\b|\bauto-?updates?\b"}, pc=lambda p: p.get("auto_update"),
                         watch=r"\b(?:automatic|auto-?)\s*updates?\b", skip=r"\b(?:firmware|firewall|router|signatures?|definitions?|virus|anti-?virus|Defender|Bitdefender)\b", cell=r"\bauto\w*[- ]updates?\b"),
    "patching": _fourteen,
    "unused-software": dated(r"\b(?:software|programs?|apps?|applications?|bloatware|trial (?:versions?|software)|toolbars?|utilit(?:y|ies)|services)\b", act=r"\b(?:remov\w+|uninstall\w*|delet\w+|clean\w*|stripp?\w*|disabled|took off|taken off|standard (?:build|image|set-?up)|clean (?:build|image|install)|got rid)\b", skip=r"\b(?:accounts?|users?|malware|virus|threats?|suspicious|quarantin\w*|firewall|download\w*)\b"),
    "apps": _apps,
    "autorun": shown(r"\bauto-?(?:run|play)\b", {"off": r"\bauto-?(?:run|play)\b[^.]*\b(?:off|disabled|blocked|enabled, all drives|no|prevented|switched off|turned off|deactivated)\b|\b(?:turn(?:ed)? off|disabl\w+|switch(?:ed)? off|no|block\w*|prevent\w*)\b[^.]*\bauto-?(?:run|play)\b"}, pc=lambda p: p.get("autorun_off"), denied=True,
                     watch=r"\bauto-?(?:run|play)\b|\b(?:USB|stick|drive)\b[^.]*\b(?:by itself|on its own|automatically)\b"),
    "malware": _all_protected,
    "malware-fresh": _signatures,
    "malware-live": _stopped,
    "bad-sites": _websites,
    "backup": _backups,
    "backup-apart": shown(_BACKUP, {"apart": r"\b(?:off-?line|off-?site|off-?premises|disconnected|unplugged|removed|taken home|different (?:building|site|place|location)|second (?:site|location|copy)|another (?:building|site|place|provider)|cloud|safe|rotat\w+|immutable|cannot be (?:changed|deleted|overwritten)|write-once|air-?gapped|tape|external (?:drive|disk)|kept (?:at|in)|not connected|go(?:es)? to the|in the safe)\b"},
                          watch=_BACKUP + r"[^.]*\b(?:same (?:room|cupboard|network|server)|plugged in|connected)\b", skip=r"\brestor\w+ test\b", rule_ok=True),
    "physical": shown(_PLACE, {"entry": r"\b(?:locked|key ?(?:card|fob|code)s?|fobs?|keys? (?:are|is|list|held)|badges?|alarm\w*|access control|code (?:lock|changed)|only [^.]{0,40}\b(?:key|enter|access|get in))\b", "visitors": r"\bvisitors?\b[^.]*\b(?:sign|book|badge|escort\w*|accompan\w*|met|collected|log)\b|\b(?:sign|escort\w*|accompan\w*)\b[^.]*\bvisitors?\b"},
                      rule_ok=True, skip=r"\b(?:account|screen|password|PIN|log-?in|laptop locks|device|keyboard|encryption)\b", watch=r"\b(?:door|key|alarm|visitors?|server (?:room|cupboard))\b"),
    # Detect, Respond, Recover
    "logs": shown(_LOG, {
        "kept": r"\b(?:logs?|audit (?:log|trail)|SIEM|sign-?in reports?)\b[^.]*\b(?:kept|stored|retained|saved|collected|recorded|on|enabled|days|months|year|sent to)\b|\b(?:keep|keeps|store|stores|retain|retains|record|records|collect|collects|logged)\b[^.]*\b(?:logs?|events?|sign-?ins?)\b",
        "looked": rf"{_LOG}[^.]*\b(?:look\w* (?:at|through|over)|check\w*|review\w*|read|reads|monitor\w*|watch\w*|go(?:es)? through|went through|come to)\b|\b(?:look\w* (?:at|through|over)|check\w*|review\w*|reads?|monitor\w*|watch\w*|go(?:es)? through|went through)\b[^.]*{_LOG}"},
        watch=r"\b(?:logs?|logging|alerts?)\b", skip=r"\b(?:log-?in to|catalogue|logs? (?:in|on|off|out)\b|fire|temperature|accident|visitor)"),
    "incident-plan": rule(_INCIDENT + r"|\b(?:report(?:ing)? (?:a |an )?(?:problem|incident|loss)|lost or stolen)\b", {
        "steps": r"\b(?:unplug|disconnect\w*|pull (?:the|out)|switch(?:ed)? off (?:the )?wi-?fi|isolat\w*|do not (?:switch|turn) (?:it )?off|don't (?:switch|turn) (?:it )?off|contain\w*|first (?:steps?|hour)|step \d|leave (?:it|the)|take (?:it|the \w+) off|block\w*|reset\w*|change (?:your|the|all) password\w*)\b",
        "tell": r"\b(?:ring|call|phone|tell|report\w*|inform\w*|contact|notify|notif\w+|let \w+ know|extension)\b",
        "decide": r"\b(?:decid\w+|responsible|in charge|leads?|coordinat\w+|records?|write (?:down|it)|logs?|informs? (?:the )?(?:customers?|ICO|authorit\w+|police|insurer)|ICO|authorit\w+|within (?:72|24|\d+) hours)\b"}, lists=True),
    "incident-contacts": _contacts,
    "restore-test": dated(r"\b(?:bring\w* (?:everything|it|them|a file) back|brought (?:everything|it|them|a file) back|restor(?:e|es|ed|ing)|recover(?:y|ed)? test|test(?:ed)? (?:of )?(?:the )?backups?|backup test\w*|got (?:the|a) \w+ back)\b", act=r"\b(?:restor(?:e|ed|ing)|test\w*|tried|recovered|brought back|opened)\b", skip=r"\b(?:unsuccessful|failed attempt)\b", watch=r"\brestor\w+\b"),
    "recovery-order": _recovery,
}
# customers ask about these as well; they are no part of the self-check
MORE: dict[str, Judge] = {
    "insurance": first(_plain(r"(?:^|: )cyber(?: (?:insurance|cover|policy|liability))* / [^.]*(?:£|\d)", dated_=True), _plain(r"\bcyber\b[^.]*(?:£|\bcover|\binsur|\bpolicy\b)|\binsur(?:ed|ance)\b[^.]*\bcyber\b", dated_=True)),
    "certificate": _certified,
    "pentest": _plain(r"\b(?:penetration test\w*|pen-?test\w*|vulnerability (?:scan\w*|assessment|test\w*)|(?:external|independent|security) (?:audit|assessment|scan|test)\w*)\b", rule_ok=False, dated_=True),
    "visitors": _plain(r"\b(?:visitors?|guests?|callers?)\b(?!'? (?:wi-?fi|network|account))"),
    "keys": _plain(r"\b(?:keys?|fobs?|key ?cards?)\b(?! (?:contact|account|people|staff|point|data|in the))", skip=r"\b(?:security keys?|encryption|recovery key|licen[cs]e|keyboard|vans?|car|passkey)\b"),
    "alarm": _plain(r"\b(?:burglar|intruder) alarms?\b|\balarms?\b", skip=r"\b(?:fire|smoke|call|company tests)\b"),
    "cameras": _plain(r"\b(?:CCTV|cameras?|video surveillance)\b", skip=r"\b(?:phone|laptop|webcam|photos?|printer|log-?in)\b"),
    "server-room": _plain(r"\b(?:server (?:room|cupboard|cabinet)|comms (?:room|cabinet))\b|\b(?:old|no|own) servers?\b"),
    "phone-control": _plain(r"\b(?:Intune|MDM|mobile device management|company portal)\b|\b(?:phones?|tablets?)\b[^.]*\b(?:managed|enrol\w*|look\w* after|wipe)\b"),
    "screening": _plain(r"\b(?:background checks?|DBS|references? (?:are|is|were|taken|checked)|right to work|screen(?:ed|ing) (?:of |before )|criminal record|identity (?:is |are )?check\w*|checks identity|ring \w+ people|passport)\b", rule_ok=False),
    "secrecy": _plain(r"\b(?:confidentiality|non-?disclosure|NDAs?|(?:keep|kept|treat\w*)\b[^.]{0,40}\bconfidential|professional secrecy)\b"),
    "privacy": _plain(r"\b(?:privacy@[\w.-]+|GDPR|data protection (?:officer|policy|lead|law|act)|DPO|privacy (?:notice|policy|statement)|ICO regist\w+|personal data (?:is|are|must)|subject access)\b"),
    "data-place": _plain(r"\b(?:United Kingdom or|European Union)\b|\b(?:data (?:is|are|cent(?:re|er)s?)\b[^.]{0,50}\b(?:UK|EU|EEA|Europe\w*|Ireland|Germany|United Kingdom|USA?|Australia|region|London|Dublin|Frankfurt)|(?:stored|hosted|held|kept)\b[^.]{0,30}\b(?:in the (?:UK|EU|EEA|US)|within the|Europe\w*|Ireland|Germany|London|Dublin|Frankfurt))\b"),
    "retention": _plain(r"\bkept (?:for|until): |\bhow long: |\b(?:retention|(?:kept|keep|retain\w*|stored|hold|delet\w+)\b[^.]{0,40}\b(?:for|after) (?:\d+|one|two|three|six|seven|ten) (?:years?|months?))\b", skip=r"\b(?:backups?|logs?|accounts?|CCTV)\b"),
    "guest-wifi": _plain(r"\b(?:guest|visitor|customer|public)s?'? (?:wi-?fi|network|wireless|SSID)\b|\b(?:wi-?fi|wireless|network)\b[^.]*\b(?:separate|guest|visitors?|VLAN|segment\w*)\b"),
    "removable": _plain(r"\b(?:USB|memory|flash) (?:sticks?|drives?|keys?|devices?|storage|media)\b|\bremovable media\b|\bexternal (?:drives?|disks?)\b", skip=r"\bbackup|\bauto"),
    "email-guard": _plain(r"\b(?:SPF|DKIM|DMARC|spam filter\w*|(?:e-?mail|mail) (?:filter\w*|security|gateway|protection)|safe (?:links|attachments)|phishing (?:filter|button))\b"),
    "changes": _plain(r"\b(?:change (?:control|management|request|log|process)|changes? (?:to (?:the )?(?:systems?|server|network))[^.]*\b(?:approv\w+|test\w+|record\w*))\b"),
    "breach-history": _history,
    "tell-customers": _tells,
    "least-access": _plain(r"\b(?:need[- ]to[- ]know|least privilege|only (?:the )?(?:access|rights|permissions)\b[^.]*\bneed\w*|who may see it: |access (?:is |to [^.]{0,40} is )?(?:limited|restricted)|only [^.]{0,40}\b(?:has|have) access|permissions? (?:are|is) (?:set|given))\b"),
    "clear-desk": _plain(r"\b(?:clear|clean) (?:desks?|screens?)\b|\b(?:papers?|documents?) (?:must|are to|should) [^.]{0,40}\b(?:locked|put away)\b"),
    "development": _plain(r"\b(?:software development|develop\w* (?:our own |any )?software|source code|code review|own software|write (?:our own )?(?:software|code))\b"),
    "cards": _plain(r"\b(?:card (?:payments?|data|details|numbers?|terminal|machine)|PCI|credit cards?|debit cards?)\b"),
    "data-centre": _plain(r"\b(?:own data cent(?:re|er)|server room|data cent(?:re|er))\b"),
    "continuity-test": _plain(r"\b(?:(?:continuity|recovery|BCP|DR|disaster)\b[^.]*\b(?:test\w*|exercise|rehears\w+|tried)|(?:test\w*|exercise|rehears\w+)\b[^.]*\b(?:continuity|recovery plan|BCP|DR plan|disaster))\b", rule_ok=False, dated_=True),
}


# what a topic is called when somebody says that it is not there
_THINGS = {
    "backup": r"(?:back-?ups?|backed[- ]up)", "malware": r"(?:anti-?virus|virus (?:protection|scanner)|anti-?malware|malware protection|Defender)", "patching": r"(?:updates?|patch(?:es|ed|ing)?)", "training": r"(?:training|trained|awareness)",
    "incident-plan": r"(?:(?:incident|emergency) (?:response )?(?:plan|procedure|process)|(?:plan|procedure|process|instructions?) for (?:security )?(?:incidents?|emergenc\w+))", "logs": r"(?:logs?(?! ?(?:in|on|off|out|into)\b)|logging)", "password-help": r"password (?:manager|vault|safe)",
    "recovery-order": r"(?:continuity|recovery|emergency) plan", "restore-test": r"(?:restore tests?|restored?|test(?:ed)? the backups?|backups? (?:has|have|was|were)[^.]*tested)", "cloud-list": r"list of (?:the )?cloud services", "devices": r"(?:asset|device|equipment|inventory) (?:list|register)", "suppliers": r"list of (?:the )?suppliers",
}
_NOT_THERE = r"\b(?:no|nobody|never|without(?: any| a)?|not any|not have(?: an?| any)?|not keep(?: any)?|not use(?: an?| any)?|n't (?:have|keep|use|got)(?: an?| any)?)\b(?: \w+){0,2} "
_GONE = r"\b(?: \w+){0,4} (?:not|never|n't|switched off|turned off|disabled|missing)\b"


def _nothing_there(key: str, m: Material, out: dict) -> dict:
    """"There is no antivirus on the warehouse computers" is an answer as well, and never a proof."""
    thing = _THINGS.get(key)
    if not thing or out["status"] == NO:
        return out
    for u in m.units:
        for s, k in () if u.draft or u.rows else lines(u):
            line = norm(s)
            if k == RULE and not re.search(r"\b(?:there (?:is|are|was|has been)|we|have|has) ", line, re.I) or not re.search(rf"{_NOT_THERE}{thing}\b|\b{thing}{_GONE}|n't (?:been |be )?{thing}\b", line, re.I) or re.search(r"\?|\b(?:problems?|failures?|errors?|no longer|not only|must|may|should)\b", line, re.I):
                continue
            if out["status"] == NONE or all(e["quote"] == quote(s) for e in out["evidence"]):
                r = Result(["told"])
                r.against(u, s, "says_no", day=u.day)
                return r.close()
    return out


def judge(key: str, m: Material, hint: frozenset = frozenset()) -> dict:
    """``hint``: the words of a customer's question. The items of the self-check are judged without one."""
    return _nothing_there(key, m, SPECS[key](m) if key in SPECS else MORE[key](replace(m, hint=hint) if hint else m))
