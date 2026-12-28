"""What a customer asks, and what the papers say about it.

A question is linked to a topic that this program knows (the items of the self-check and a few more) by its words. The topic
has its rules (specs.py). What the question asks beyond them, such as another number of days or another country, is checked
here. A question about something unknown is searched for in the papers. When in doubt the answer is "partly" or "nothing
found": a "yes" that the papers do not show is the one mistake that hurts.
"""
from __future__ import annotations

import re
from datetime import date

from ai_core.textindex import TextIndex, tokenize
from ai_core.words_en import RELATED

from . import specs, topics
from .judge import MET, NO, NONE, PARTLY, SOFT, Material, Result, _digits, lines, quote, unsure
from .reading import ASK, RULE, WEAK, Unit, norm
from .search import Passages

_I = re.I
_AC = r"(?:accounts?|access|log-?ins?|user IDs?|credentials|privileges|rights)"
# topic: [(weight, words)]. The topic with the most weight wins; what is specific weighs more than what many questions have in common.
_WORDS: dict[str, list[tuple[int, str]]] = {
    "responsible": [(5, r"\b(?:responsib\w+|accountab\w+|owns?|in charge|appoint\w*|assigned|officer|CISO)\b.*\b(?:information |cyber ?|IT )?security\b|\bsecurity\b.*\b(?:responsib\w+|accountab\w+|officer|owner|in charge|role)\b"), (7, r"\bCISO\b")],
    "policy": [(5, r"\bsecurity polic(?:y|ies)\b"), (4, r"\b(?:polic(?:y|ies))\b.*\b(?:approved|reviewed|published|communicated|applies|cover)\b"), (3, r"\b(?:acceptable use|security (?:rules|guidelines|standards?|handbook))\b")],
    "it-supplier": [(4, r"\b(?:IT (?:service )?provider|managed service|outsourc\w+|MSP|external IT)\b.*\b(?:manage\w*|monitor\w*|report\w*|oversee\w*|contract)\b")],
    "cloud-terms": [(5, r"\bcloud\b.*\b(?:contract\w*|terms|agreement\w*|certif\w*|assess\w*|assurance|due diligence|check\w*)\b")],
    "suppliers": [(5, r"\b(?:sub-?contractors?|sub-?processors?|own suppliers|third part\w+|vendors?|suppliers?)\b.*\b(?:assess\w*|check\w*|evaluat\w*|obligations?|work securely|due diligence|audit\w*|vet\w*|requirements?|accepted|monitor\w*|review\w*)\b"), (4, r"\b(?:assess\w*|check\w*|evaluat\w*|vet|select)\b.*\b(?:its own suppliers|your (?:own )?suppliers|sub-?contractors?|third part\w+)\b"), (4, r"\b(?:which|use|using|engage|any) (?:sub-?contractors?|sub-?processors?|third part\w+)\b")],
    "network-map": [(5, r"\bnetwork (?:diagram|map|plan|overview|topology)\b")],
    "devices": [(5, r"\b(?:inventor\w+|register|list|overview|records?)\b.*\b(?:devices?|hardware|assets?|computers?|laptops?|equipment)\b|\b(?:asset|hardware|device) (?:inventory|register|list|management)\b")],
    "cloud-list": [(5, r"\b(?:list|inventory|register|which|overview)\b.*\b(?:cloud (?:services?|applications?|providers?)|SaaS|online services|software (?:applications?|packages?))\b")],
    "own-devices": [(5, r"\b(?:personal(?:ly[- ]owned)?|private|own|BYOD)\b.*\b(?:devices?|phones?|telephones?|smartphones?|laptops?|computers?|tablets?)\b|\bBYOD\b|\bbring your own\b")],
    "data": [(5, r"\b(?:which|what|kinds?|types?|categories)\b.*\b(?:personal data|information about|data (?:do|will|would) you|customer data|personal information)\b"), (4, r"\b(?:data|information) (?:inventory|classif\w+|map|register|assets?)\b"), (3, r"\bpersonal data\b.*\b(?:process|record|collect|hold|store)\b")],
    "disposal": [(6, r"\b(?:dispos\w+|destr(?:oy|uct)\w*|end of (?:its |their )?life|end[- ]of[- ]life (?:equipment|devices?)|no longer need|written off|retired? device|erase[ds]?|shred\w*|wip(?:e|ed|ing)|decommission\w*|recovered from (?:computers|old|equipment))\b"), (2, r"\b(?:hard (?:drives|disks)|old (?:computers|equipment)|paper records)\b")],
    "lessons": [(5, r"\b(?:lessons|learn\w* from|post-incident|after (?:an|the|each|every) incident|root cause)\b"), (4, r"\b(?:exercise|drill|rehears\w*|simulat\w+)\b.*\bincident\b|\bincident\b.*\b(?:exercise|drill|rehears\w*|tested)\b")],
    "joiners": [(5, rf"\b(?:new|request\w*|creat\w+|grant\w*|approv\w+|provision\w*|issu\w+|authoris\w+|authoriz\w+)\b.*\b{_AC}\b"), (3, rf"\b{_AC}\b.*\b(?:approv\w+|request\w*|granted|authoris\w+|authoriz\w+)\b")],
    "own-account": [(6, r"\b(?:shared|generic|group|common|joint) (?:or \w+ )?(?:log-?ins?|accounts?|credentials|user ?names?|passwords?)\b"), (6, r"\b(?:own|personal|individual|unique|named|separate) (?:user ?name|user ID|log-?in|account|user account|ID|credentials)\b"), (3, r"\b(?:used by (?:anybody|anyone|nobody) else|each (?:user|person|employee))\b")],
    "sign-in": [(4, r"\b(?:authenticat\w+|log ?in|sign ?in)\b.*\b(?:before|required|must)\b")],
    "leavers": [(7, rf"\b(?:leav(?:e|es|ing|ers?)|separation|separated|terminat\w+|depart\w*|resign\w*|off-?board\w*|ends? (?:their|his|her) employment)\b.*\b{_AC}\b|\b{_AC}\b.*\b(?:leav(?:e|es|ing|ers?)|separation|separated|terminat\w+|depart\w*|resign\w*|off-?board\w*)\b")],
    "old-accounts": [(7, rf"\b(?:inactive|dormant|unused|not (?:been )?used|unnecessary|redundant|guest)\b.*\b{_AC}\b|\b{_AC}\b.*\b(?:inactive|dormant|unused|not (?:been )?used|no longer (?:used|needed))\b")],
    "mfa": [(8, r"\b(?:MFA|2FA|multi[- ]?factor|two[- ]?factor|two factors|second factor|two[- ]step|strong authentication|one-?time (?:code|password))\b")],
    "admin-separate": [(7, r"\badmin\w*\b.*\b(?:separate|exclusive\w*|daily (?:work|tasks)|day-to-day|dedicated|only for|without these rights|normal account|standard account)\b"), (9, r"\badmin\w*\b.*\bseparate accounts?\b|\bseparate (?:admin\w*|privileged) accounts?\b"), (5, r"\b(?:privileged|admin\w*) (?:accounts?|rights|access)\b.*\b(?:limited|restrict\w*|minimi\w+|separate)\b")],
    "admin-review": [(7, r"\b(?:admin\w*|privileg\w+|access rights?|permissions?|user access|entitlements?)\b.*\b(?:review\w*|recertif\w+|re-?assess\w*|audited|checked|adapted|adjusted)\b|\b(?:review\w*|recertif\w+)\b.*\b(?:admin\w*|privileg\w+|access rights?|permissions?|user access)\b"), (5, r"\b(?:another (?:function|role|job)|chang\w+ (?:role|function|job|position)s?|transfer\w*)\b.*\b(?:rights|access|permissions?)\b")],
    "supplier-accounts": [(8, rf"\b(?:vendors?|suppliers?|third[- ]part(?:y|ies)|external\w*|contractors?|service provider'?s?|IT provider'?s?)\b[^?]*\b{_AC}\b"), (6, r"\bremote (?:maintenance|support)\b")],
    "password-length": [(7, r"\bpasswords?\b.*\b(?:length|long|minimum|characters?|composition|complex\w*|requirements?|strong|strength|policy|chang\w+|rotat\w+|rules)\b|\b(?:length|minimum|characters?|requirements?|rules)\b.*\bpasswords?\b")],
    "guessing": [(7, r"\b(?:lock\w*|block\w*)\b.*\b(?:attempts?|tries|failed)\b|\b(?:brute[- ]force|failed (?:log-?ins?|attempts?)|lock-?out)\b")],
    "password-help": [(7, r"\bpassword (?:manager|vault|safe)\b|\bpasswords?\b.*\b(?:stor(?:e|ed|age)|reus\w*|re-us\w*|written down)\b")],
    "password-leak": [(7, r"\bpasswords?\b.*\b(?:compromised|leaked|stolen|suspect\w*|breach\w*)\b")],
    "default-passwords": [(8, r"\b(?:default|factory|initial|standard|vendor|manufacturer)[- ](?:supplied )?(?:passwords?|credentials|settings)\b")],
    "training": [(7, r"\b(?:training|trained|awareness|instruct(?:ed|ion)|educat\w+|e-?learning|courses?)\b"), (3, r"\b(?:phishing|fraudulent e-?mails?)\b"), (3, r"\bsimulated phishing\b")],
    "firewall": [(6, r"\bfirewalls?\b"), (3, r"\bnetwork\b.*\b(?:separated|protected)\b.*\binternet\b|\bperimeter\b")],
    "inbound": [(7, r"\b(?:unrequested|unsolicited|incoming|inbound)\b.*\b(?:connections?|traffic)\b.*\b(?:block\w*|den\w+|reject\w*)\b|\b(?:block\w*|den(?:y|ies|ied))\b.*\b(?:unrequested|unsolicited|incoming|inbound|connections? from outside|by default)\b")],
    "port-approval": [(9, r"\b(?:firewall|inbound|port)\b.*\brules?\b.*\b(?:document\w*|approv\w*|justif\w*|authoris\w*|authoriz\w*)\b")],
    "port-review": [(8, r"\bfirewall\b.*\b(?:rules?|configurations?)\b.*\b(?:review\w*|check\w*|audit\w*)\b")],
    "router-password": [(9, r"\b(?:routers?|firewalls?|network (?:devices?|equipment))\b.*\bpasswords?\b")],
    "router-admin": [(9, r"\b(?:management|admin\w*) (?:interfaces?|access|consoles?|pages?)\b.*\b(?:internet|outside|network|firewalls?|routers?)\b")],
    "firmware": [(9, r"\bfirmware\b|\b(?:routers?|firewalls?|network (?:devices?|equipment|components?))\b.*\b(?:updat\w+|patch\w*)\b(?!.*\bevery device\b)")],
    "laptop-firewall": [(9, r"\b(?:personal|host|software|local|desktop|laptop)[- ](?:based )?firewalls?\b|\bfirewalls?\b.*\b(?:laptops?|off your network|away from the office|on (?:each|every|all) (?:device|computer|laptop)s?)\b")],
    "remote": [(6, r"\b(?:remote(?:ly)? (?:work\w*|access|connect\w*)|(?:connect\w*|access\w*|log\w* in) (?:\w+ ){0,3}remotely|work\w* (?:from home|remotely|at home)|home ?(?:office|work\w*)|telework\w*|VPN|outside the office)\b")],
    "screen-lock": [(7, r"\b(?:screens? ?(?:lock\w*|saver)|lock\w* (?:after|automatically|when)|unattended|auto-?lock\w*)\b"), (7, r"\b(?:computers?|smartphones?|laptops?|devices?|phones?|tablets?)\b.*\bprotected by (?:a )?(?:password|PIN)\b")],
    "pin": [(8, r"\bPINs?\b.*\b(?:length|digits|characters?)\b")],
    "encryption": [(8, r"\bencrypt\w*\b|\bcryptograph\w*\b"), (4, r"\b(?:in transit|at rest)\b")],
    "supported": [(8, r"\b(?:still (?:supported|provides?)|supported by (?:its|the|their)|end[- ]of[- ](?:support|life)(?! (?:equipment|devices?))|unsupported|out of support|no longer supported|obsolete|legacy)\b"), (5, r"\boperating systems?\b.*\b(?:manufacturer|vendor|supported|security updates)\b")],
    "auto-update": [(8, r"^(?!.*\b(?:virus|malware|anti-?virus)\b).*(?:\bautomatic\w*\b.*\b(?:updates?|patch\w*)\b|\bupdates?\b.*\bautomatic\w*\b)")],
    "malware-fresh": [(7, r"\b(?:virus|malware|anti-?virus)\b.*\b(?:updat\w+|definitions?|signatures?|current)\b")],
    "patching": [(8, r"\b(?:patch(?:es|ed|ing)?|security updates?|software updates?|vulnerabilit\w+ (?:are|is) (?:fixed|remediated|closed)|manag\w* (?:\w+ )?vulnerabilit\w+|vulnerability management|(?:critical|important|Windows|system) updates?|updates? (?:are |is |be |get )?(?:installed|applied)|(?:install|apply|deploy)\w* (?:\w+ ){0,2}updates?|hotfix\w*)\b")],
    "unused-software": [(7, r"\b(?:unnecessary|unneeded|unused|not needed) (?:software|services|applications?|programs?)\b|\bharden\w*\b")],
    "apps": [(7, r"\b(?:install\w*)\b.*\b(?:software|apps?|applications?|programs?)\b|\b(?:approved|allow-?list\w*|whitelist\w*) (?:software|apps?|applications?)\b")],
    "autorun": [(9, r"\bauto-?(?:run|play)\b")],
    "malware": [(8, r"\b(?:anti-?virus|virus (?:protection|scanner)|anti-?malware|malware (?:protection|defen[cs]e)|endpoint (?:protection|security|detection)|EDR|malicious software|virus)\b")],
    "bad-sites": [(9, r"\b(?:web (?:traffic|filter\w*|access|content)|malicious (?:web ?)?sites|URL filter\w*|content filter\w*|DNS filter\w*|browsing)\b")],
    "backup": [(8, r"\bback(?:ed)?[- ]?ups?\b|\bbacked[- ]up\b")],
    "backup-apart": [(12, r"\bback(?:ed)?[- ]?ups?\b.*\b(?:off-?line|off-?site|second location|another (?:location|site|place)|separate (?:location|site)|other location|different (?:location|site)|immutable|air-?gap\w*)\b|\b(?:off-?line|off-?site)\b.*\bback-?ups?\b")],
    "restore-test": [(13, r"\b(?:restor\w+|recover\w* test\w*|test\w* (?:\w+ ){0,3}back-?ups?|back-?ups? (?:\w+ ){0,3}test\w*)\b")],
    "physical": [(8, r"\b(?:premises|entry to|doors?|physical (?:access|security)|unauthori[sz]ed entry|badges?)\b")],
    "visitors": [(11, r"\bvisitors?\b(?!.*\b(?:wi-?fi|wireless|network)\b)")],
    "keys": [(11, r"\bkeys?\b(?!.*\b(?:security keys?|encryption)\b).*\b(?:building|handed out|returned|office|list|account|premises)\b|\bevery key\b|\blist\b.*\bkeys\b")],
    "alarm": [(11, r"\b(?:intruder alarm|alarm system|burglar alarm)\b")],
    "cameras": [(13, r"\b(?:CCTV|cameras?|video surveillance|camera surveillance)\b")],
    "server-room": [(12, r"\b(?:server rooms?|room with the servers|own servers)\b")],
    "phone-control": [(12, r"\b(?:MDM|mobile device management)\b")],
    "logs": [(9, r"\b(?:logs(?! (?:in|on|into)\b)|logging of|log files?|logged|audit (?:logs?|trails?)|security (?:alerts?|events?|monitoring)|log (?:\w+ ){0,3}(?:activit\w+|events?|access)|monitor\w* (?:for|of)|SIEM)\b")],
    "incident-plan": [(9, r"\bincident\b.*\b(?:procedure|plan|process|response|playbook|handling|management)\b|\b(?:procedure|plan|process)\b.*\b(?:incidents?|cyber ?attacks?)\b"), (7, r"\b(?:sees? something|suspicious|what is that person supposed|who takes the decisions|must inform|whom employees|report\w* (?:an? )?(?:security )?incidents?)\b"), (4, r"\bincidents?\b|\bcyber ?attack\b")],
    "incident-contacts": [(10, r"\b(?:which|what|contact|telephone|phone|emergency) (?:numbers?|person|details|list)\b.*\b(?:incident|suspicious|emergency|call|security)\b|\bincident\b.*\b(?:contact|telephone|phone) (?:numbers?|details)\b")],
    "recovery-order": [(9, r"\b(?:business continuity|disaster recovery|continuity plan|emergency plan|recovery (?:plan|time|objective)|RTO|RPO|back first|after an? (?:major )?outage|priority|critical systems running|be continued when|cannot be used|not available)\b")],
    # more than the self-check has
    "insurance": [(10, r"\b(?:cyber|information security|data breach)\b.*\b(?:insurance|insured|coverage|cover|policy limit)\b|\b(?:insurance|coverage)\b.*\bcyber\b")],
    "certificate": [(11, r"\b(?:ISO(?:/IEC)? ?27001|SOC ?2|certificat(?:e|ion)|certified|attestation|accredit\w+)\b")],
    "pentest": [(12, r"\b(?:penetration test\w*|pen-?tests?|vulnerability (?:scans?|assessment)|(?:tested|examined|audited|assessed)\b.*\b(?:external|independent|outside)|(?:external|independent|outside)\b.*\b(?:test\w*|audit\w*|examin\w*))\b")],
    "screening": [(10, r"\b(?:background checks?|criminal (?:record|background)|screen(?:ed|ing)|references of|identity and the references|vetting|applicants?|before they (?:are hired|enter))\b")],
    "secrecy": [(10, r"\b(?:confidentiality (?:agreements?|undertaking|statement|clause)|non-?disclosure|NDAs?|keep confidential|obliged in writing|keep\b.*\bconfidential|sign\w* .*\bconfidential\w*)\b")],
    "privacy": [(9, r"\b(?:privacy (?:policy|notice|statement|officer)|data protection (?:officer|contact|policy|law)|contact person for (?:data protection|questions about privacy)|DPO|GDPR|questions about privacy)\b")],
    "data-place": [(12, r"\b(?:which|what) countr(?:y|ies)\b|\bcountr(?:y|ies)\b.*\b(?:stored?|processed|hosted)\b|\b(?:data residency|data location)\b|\bwhere (?:is|are|will|do)\b.*\bdata\b.*\b(?:stored?|kept|hosted|held|processed)\b|\b(?:stored|processed|hosted)\b.*\b(?:within|outside) the (?:EU|EEA|UK|US)\b")],
    "retention": [(11, r"\b(?:how long|after what time|retention)\b.*\b(?:keep|kept|deleted?|retain\w*|files?|data|records?)\b(?!.*\b(?:logs?|footage)\b)|\bdata\b.*\bdeleted\b|\bretention (?:polic\w+|periods?|schedules?)\b|\bdata retention\b")],
    "guest-wifi": [(12, r"\b(?:guests?|visitors?|public)\b.*\b(?:wi-?fi|wireless|network)\b|\b(?:wi-?fi|wireless|network)\b.*\b(?:guests?|visitors?)\b|\bnetwork segment\w*\b")],
    "removable": [(12, r"\b(?:USB|removable media|memory sticks?|portable (?:data carriers|storage|media|drives?))\b")],
    "email-guard": [(12, r"\b(?:DMARC|SPF|DKIM|spam|e-?mail (?:filter\w*|gateway|security)|spoof\w*)\b")],
    "changes": [(10, r"\bchange (?:management|control)\b|\bchanges to (?:systems?|software|IT)\b")],
    "breach-history": [(13, r"\b(?:breach\w*|incidents?|cyber events?|wrong party|data loss|attack\w*)\b.*\b(?:last|past|previous|since|in the)\b.*\b(?:\d+ (?:months|years)|(?:two|three|five|twelve|24) (?:months|years)|20\d\d|years?)\b|\bsince \w+ 20\d\d\b.*\b(?:wrong party|breach|incident)\b|\bdetails of any (?:data )?(?:breach|incident)\b|\bany cyber event\b")],
    "tell-customers": [(15, r"\b(?:informs?|notif(?:y|ies)|tells?|alerts?|warns?)\b (?:us|our|(?:(?:your|its|their|the|affected) )*(?:customers?|clients?|partners?|people|persons))\b(?=.*\b(?:incidents?|breach\w*|attack\w*|affected|loss|lost|leak\w*)\b)|\b(?:customers?|clients?|we|people|persons)\b(?: \w+){0,4} (?:be )?(?:informed|notified|told)\b(?=.*\b(?:incidents?|breach\w*|attack\w*|affected|loss|lost|leak\w*)\b)|\bincidents?\b.*\b(?:customers?|clients?)\b.*\b(?:informed|notified|told)\b")],
    "least-access": [(8, r"\b(?:need[- ]to[- ]know|least privilege|limited to the people|access to (?:client|customer|our|personal) (?:files|data|information)\b.*\b(?:limited|restrict\w*|only)|only .* have access)\b"), (5, r"\baccess\b.*\b(?:restrict\w*|limited)\b")],
    "clear-desk": [(12, r"\b(?:clear|clean)[- ](?:desk|screen)\b")],
    "development": [(13, r"\b(?:software development|secure (?:programming|coding|development|software)|develop\w* software|SDLC|source code|code review)\b")],
    "cards": [(13, r"\b(?:PCI(?:[- ]DSS)?|card (?:payments?|data|numbers?|holder)|credit cards?|cardholder)\b")],
    "data-centre": [(12, r"\bdata cent(?:re|er)s?\b")],
    "continuity-test": [(13, r"\b(?:continuity|recovery|emergency) plan\b.*\b(?:test\w*|exercis\w*|rehears\w*)\b|\b(?:test\w*|exercis\w*)\b.*\b(?:continuity|recovery|emergency) plan\b")],
}
WORDS = {k: [(n, re.compile(p, _I)) for n, p in v] for k, v in _WORDS.items()}
_OPEN = re.compile(r"^(?:\W*(?:please|and|if [^:,]*[:,]))*\s*(?:how|what|which|who|whom|whose|when|where|why|describe|provide|state|list|explain|give|name|specify|indicate|within (?:how|what)|after what|in (?:which|what)|to what|from which|for how|details|until when)\b|\bplease (?:state|explain|describe|name|provide|list|give|specify|indicate)\b|\b(?:and|if so,) (?:how|what|which|who|when|where)\b", _I)
_LABEL = re.compile(r"^(?!.*\?)(?:[A-Z][\w/'&-]*)(?: [\w/'&,()-]+){0,12}$")
_VERB = re.compile(r"\b(?:is|are|was|were|has|have|does|do|must|shall|may|can|will|takes?|applies|uses?|performs?|possess\w*|informs?|assess\w*|develops?|occurs?|receives?|keeps?|\w+ed)\b", _I)


def _which(text: str) -> tuple[str, str]:
    """(topic, second topic). "" when the words of no topic are there."""
    text = re.sub(r"^(?:the|our|your) (?:supplier|contractor|vendor|service provider)\b(?!'s)", "", norm(text), flags=_I)          # who is asked is no topic
    score = {k: s for k, v in WORDS.items() if (s := sum(n for n, p in v if p.search(text)))}
    order = sorted(score, key=lambda k: -score[k])
    if not order or score[order[0]] < 4:
        return "", ""
    return order[0], next((k for k in order[1:] if score[k] >= 7), "")


def understand(text: str) -> dict:
    """{"topic", "second", "open": is more than yes or no asked for, "wants": who / when / often / long / many / where}"""
    line = norm(text)
    topic, second = _which(line)
    wants = next((k for k, p in (("where", r"\b(?:which|what) countr|\bwhere\b|\baddress\b|\blocation\b(?=.*\?)"), ("often", r"\bhow (?:often|frequently|regularly)\b|\bat (?:which|what|regular) intervals\b"), ("long", r"\bhow (?:long|soon|quickly|fast)\b|\bafter what time\b|\bwithin (?:how|what)\b|\bfor how long\b"),
                                 ("who", r"\bwho(?:m|se)?\b(?! (?:may|have|use|are)\b)|\bname (?:and|your|the)\b|\bplease name\b|\bname of\b|\bstate who\b"), ("when", r"\bwhen (?:did|was|were|is)\b|(?<!to-)(?<!to )\bdate\b|\bexpiration\b"), ("many", r"\bhow many\b|\bnumber of\b|\bheadcount\b|\bminimum length\b|\bhow much\b|\bturnover\b|\bfees\b|\blimit\b")) if re.search(p, line, _I)), "")
    label = bool(_LABEL.match(text.strip())) and not _VERB.search(line)
    return {"topic": topic, "second": second, "open": bool(_OPEN.search(line)) or label, "wants": wants}


# ---------------------------------------------------------------- facts that customers want to know and that have nothing to do with security
_FACTS = (          # what is asked, the words near it, what the answer looks like, does the case of the letters matter
    ("address", r"\b(?:address|headquarters)\b", r"\b(?:\d+[A-Za-z]?,? [A-Z][\w' ]+|Unit \w+|[A-Z]{1,2}\d{1,2}[A-Z]? \d[A-Z]{2})\b", r"\b[A-Z]{1,2}\d{1,2}[A-Z]? \d[A-Z]{2}\b", 0),
    ("people", r"\b(?:how many (?:people|persons|staff|employees)|number of (?:employees|staff|people)|headcount|employees does|workforce)\b", r"\b(?:employ\w*|staff|people|headcount|of us|team|crew)\b", r"\b\d{1,5} (?:\w+ ){0,2}(?:people|staff|employees|persons|of us)\b|\b(?:employees|headcount|staff|people|employ)\W+(?:\w+\W+){0,4}\d{1,5}\b(?!/)", _I),
    ("turnover", r"\b(?:turnover|revenue|annual sales|total fees|fee income)\b", r"\b(?:turnover|revenue|sales|fees|fee income)\b", r"£ ?\d|\d ?(?:million|m\b|k\b)", _I),
    ("liability", r"\b(?:general|public|employers'?|professional) (?:liability|indemnity)\b", r"\b(?:public|general|employers'?|professional) (?:liability|indemnity)\b", r"£|\d", _I),
    ("register", r"\b(?:registration number|trade register|company (?:registration|number)|VAT)\b", r"\b(?:company (?:registration )?(?:number|no)|registered (?:in|number|no)|VAT|registration)\b", r"\d{5,}", _I),
)


def fact(text: str, m: Material) -> dict | None:
    for _, asks, near, value, case in _FACTS:
        if not re.search(asks, norm(text), _I):
            continue
        r, best = Result(["fact"]), None
        for u in m.units:
            for s in [x for x, _ in lines(u)] + ([] if u.rows else u.text.split("\n")):
                line = norm(s)
                if not u.draft and re.search(near, line, case) and re.search(value, line) and (best is None or u.kind in ("ledger", "record", "contract") and best[0].kind == "notice"):
                    best = u, s
        if best:
            r.got("fact", *best, day=best[0].day)
        return r.close()
    return None


# ---------------------------------------------------------------- what the question asks beyond the topic
_UNIT = {"hour": 1 / 24, "day": 1, "week": 7, "month": 30.5, "quarter": 91.5, "year": 365.25, "fortnight": 14}
_SPAN = r"(\d{1,3})\s*(?:working |business |calendar )?(hour|day|week|month|quarter|year|fortnight)s?"
_CYCLE = ((r"\b(?:every day|daily|each day|nightly|every night)\b", 2), (r"\b(?:weekly|every week|once a week)\b", 9), (r"\b(?:monthly|every month|once a month)\b", 35), (r"\b(?:quarterly|(?:every|per|each) quarter)\b", 95), (r"\b(?:half-yearly|twice a year|every six months|6 months|semi-annual\w*)\b", 190),
          (r"\b(?:annual\w*|every year|yearly|once a year|each year|(?:last|past) (?:12|twelve) months|in the last year|this year|at least once a year)\b", 366))


def limits(text: str) -> dict:
    """{"within": days, "age": days, "characters": n}: the figures that the customer sets."""
    line, out = _digits(norm(text)), {}
    if m := re.search(r"\bwithin (?:the (?:first )?)?" + _SPAN, line, _I):
        out["within"] = float(m[1]) * _UNIT[m[2].lower()]
    if m := re.search(r"\b(?:in the |over the |during the )?(?:last|past|previous) " + _SPAN, line, _I) or re.search(r"\bevery " + _SPAN, line, _I):
        out["age"] = float(m[1]) * _UNIT[m[2].lower()] + 5
    elif d := next((n for p, n in _CYCLE if re.search(p, line, _I)), None):
        out["age"] = d
    if m := re.search(r"\b(\d{1,2}) (?:characters?|digits)\b", line, _I):
        out["characters"] = int(m[1])
    return out


_SPOKEN = {"who": r"(?:\b[A-Z][a-z]+ (?:[A-Z]\. )?[A-Z][a-z]+\b|\b[Dd]irector\b|\b[Mm]anager\b|\b[Pp]artner\b|\b[Oo]wner\b|\b[Oo]fficer\b)", "often": r"\b(?:every|each|daily|nightly|weekly|monthly|quarterly|annual\w*|yearly|once|twice|night|overnight|hourly|\d{1,2} \w{3,9} 20\d\d|\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{2,4})\b",
           "long": r"\b(?:\d+|one|two|three|four|five|six|seven|ten|twelve|same|next)[ -](?:\w+ )?(?:hours?|days?|weeks?|months?|years?|minutes?)\b|\b(?:same day|at once|immediately|straight away|last (?:working )?day)\b", "when": r"\b(?:20\d\d|\d{1,2}/\d{1,2}/\d{2,4})\b",
           "many": r"\d", "where": r"\b(?:UK|EU|EEA|USA?|Ireland|Germany|Netherlands|France|Europe\w*|United (?:Kingdom|States)|London|Dublin|Frankfurt|Amsterdam)\b|\b[A-Z]{1,2}\d{1,2}[A-Z]? \d[A-Z]{2}\b"}
# words that every such question has
_COMMON = frozenset(tokenize("""do does did is are was were has have had been being be can could will would shall should may must your you our we us they them their his her its it the a an of in on at to for from by with and or not no any all each every other another same such
 supplier contractor vendor company organization organisation firm business employee staff person people user team please describe explain provide state list name give confirm specify indicate detail evidence proof document documented written policy procedure process rule measure place take taken makes made use used using
 ensure ensured way manner kind type which what who whom when where how why often long many much there this that these those if so also least most only current currently regular regularly always system systems information data security secure secured protect protected protection control access work working carry carried out perform performed
 apply applied applies following appropriate adequate relevant require required requirement answer question responsible within before after during since until than more less least one two valid new still already enabled active itself themselves automatically quickly month year day week hour six twelve three
 amount expiry limit cover coverage hold state need needed whenever full written writing procedure
 level board partner management handled happened occur occurred take taken wrong soon expect again running major full complete completely total several general store stored transmit collect record keep kept made make offer own owned different whole kept site sites office offices location locations"""))


def beyond(text: str, topic: str, found: dict, m: Material) -> list[str]:
    """Words of the question that neither belong to the topic nor stand anywhere near the evidence."""
    line = norm(text)
    known = " ".join(x.group() for _, p in WORDS.get(topic, ()) for x in p.finditer(line))
    near = [known, " ".join(x.group() for p in _PARTS.get(topic, {}).values() for x in re.finditer(p, line, _I) if len(p) > 1), *(f"{e['quote']} {e['label']} {e['name']}" for e in found["evidence"] if e["need"] != "concern")]
    near += [u.text[:1500] for u in m.units if not u.rows and any(e["doc"] == u.doc and e["label"] == u.label for e in found["evidence"])]
    have = set(tokenize(norm(" ".join(near))))
    have |= {w for x in have for w in RELATED.get(x, ())}
    out = []
    for word in re.findall(r"[A-Za-z][\w'-]{2,}", line):
        t = tokenize(word)
        if t and not set(t) & have and not set(t) <= _COMMON and word.lower() not in out:
            out.append(word.lower())
    return out


_EITHER = ("cards", "breach-history", "data-centre", "development", "own-devices")
_PARTS = {          # topic: {need: words of the question}
    "encryption": {"device": r"\b(?:disks?|laptops?|devices?|hard|at rest|computers?|phones?|media)\b", "sent": r"\b(?:e-?mails?|sent|transfer\w*|transit|transmi\w+)\b"},
    "incident-plan": {"tell": r"\b(?:inform|tell|report\w*|whom|sees? something|suspicious|supposed)\b", "steps": r"\b(?:procedure|plan|process|steps|handling|response|supposed)\b", "decide": r"\b(?:decision\w*|decid\w+|tasks|responsib\w+|roles)\b"},
    "data": {"what": r"\b(?:which|what|kinds?|types?)\b", "where": r"\b(?:where|which systems|live|stored)\b", "who": r"\b(?:who|access|employees have)\b"},
    "recovery-order": {"order": r"\b(?:first|priority|order)\b", "time": r"\b(?:how soon|how long|how quickly|time|RTO|running again)\b", "how": r"\b(?:how can|continued|cannot be used|not available|plan)\b"},
    "incident-contacts": {"inside": r".", "outside": r"\b(?:external|authorit\w+|outside)\b"},
    "port-approval": {"reason": r"\b(?:document\w*|justif\w*|reason|purpose)\b", "approved": r"\b(?:approv\w*|authori[sz]\w*)\b"},
    "logs": {"kept": r"\b(?:kept|retain\w*|stored?|months|how long|logged|logging)\b", "looked": r"\b(?:review\w*|monitor\w*|check\w*|who|alerts?|look\w*)\b"},
    "password-help": {"store": r"\b(?:manager|vault|stor\w*|written)\b", "unique": r"\b(?:re-?us\w*|unique|different|easy|guess\w*)\b"},
    "apps": {"approved": r"\b(?:approved|list|allow)\b", "blocked": r"\b(?:install\w*|prevent\w*|block\w*|restrict\w*)\b"},
    "suppliers": {"list": r"\b(?:which|list)\b", "checked": r"\b(?:assess\w*|check\w*|accepted|obligations|evaluat\w*|secure\w*|audit\w*)\b"},
    "policy": {"paper": r".", "approved": r"\b(?:approv\w*|review\w*|management|signed)\b"},
    "physical": {"entry": r".", "visitors": r"\bvisitors?\b"},
}


def _part(text: str, topic: str, found: dict) -> dict:
    """A question about one of several things is not answered worse because another one is missing."""
    parts = _PARTS.get(topic)
    asked = {n for n, p in (parts or {}).items() if re.search(p, norm(text), _I)}
    if not parts or not asked or asked == set(parts) or not found["evidence"]:
        return found
    proof = [e for e in found["evidence"] if e["need"] == "concern" or set(e["need"].split(",")) & asked]
    why = [w for w in found["why"] if w[0] != "missing"]
    lost = [n for n in parts if n in asked and not found["need"].get(n)]
    good = any(e["need"] != "concern" for e in proof)
    status = NONE if not proof else PARTLY if lost or why or not good else MET
    return {**found, "status": status, "why": why + ([["missing", {"items": lost}]] if lost and proof else []), "evidence": proof, "need": {n: v for n, v in found["need"].items() if n in asked}}


def _worse(found: dict, code: str, **params) -> dict:
    return {**found, "status": PARTLY, "why": [*found["why"], [code, params]]}


def fit(text: str, about: dict, found: dict, m: Material, whole: bool = True) -> dict:
    """What the topic shows, held against what this customer asks for. ``whole``: the topic is all that the question is about."""
    if found["status"] not in (MET, PARTLY):
        return found
    found = _part(text, about["topic"], found)
    facts, want = found["facts"], limits(text)
    if "characters" in want and facts.get("length"):
        if facts["length"] < want["characters"]:
            return _worse(found, "low", value=facts["length"], limit=want["characters"])
    if found["status"] != MET:
        return found
    if "within" in want and facts.get("most") is not None and facts["most"] > want["within"]:
        return _worse(found, "slower", days=round(facts["most"]), limit=round(want["within"], 1))
    if "within" in want and facts.get("most") is None:          # "within 24 hours" is only answered by a paper that names a time
        times = [float(x[1]) * _UNIT[x[2].lower()] for e in found["evidence"] for x in re.finditer(_SPAN, _digits(norm(e["quote"])), _I)]
        if times and min(times) > want["within"]:
            return _worse(found, "slower", days=round(min(times), 1), limit=round(want["within"], 1))
        if not times and not any(re.search(r"\b(?:at once|immediately|straight away|same (?:day|morning|afternoon|evening))\b", norm(e["quote"]), _I) for e in found["evidence"]):
            return _worse(found, "not_said", what="long")
    if (place := re.search(r"\b(?:all|every|each)\b(?: of)?(?: your| the)? (?:offices?|sites?|branch(?:es)?|locations?|premises)\b", norm(text), _I)) and not any(re.search(r"\b(?:all|every|each|both)\b[^.]{0,24}\b(?:offices?|sites?|branch(?:es)?|locations?|premises)\b", norm(e["quote"]), _I) or e["need"] == "concern" for e in found["evidence"]):
        return _worse(found, "asks_more", words=[place[0]])          # one office is not all of them
    if "age" in want and facts.get("last"):
        gone = (m.base - date.fromisoformat(facts["last"])).days
        if gone > want["age"]:
            return _worse(found, "old", day=facts["last"], days=gone)
    if about["wants"] in _SPOKEN and not found["need"].get(about["wants"]) and not (about["wants"] == "long" and facts.get("most") is not None) and not any(re.search(_SPOKEN[about["wants"]], norm(e["quote"])) for e in found["evidence"]):
        return _worse(found, "not_said", what=about["wants"])
    if about["topic"] == "training" and re.search(r"\b(?:phish\w*|fraud\w*|scams?)\b", norm(text), _I) and not re.search(r"\b(?:phish\w*|fraud\w*|scams?|fake|dodgy|suspicious e-?mails?)\b", " ".join(norm(f"{e['quote']} {e['label']}") for e in found["evidence"]), _I):
        return _worse(found, "asks_more", words=["phishing"])          # a talk about lost phones is no training on phishing
    left = beyond(text, about["topic"], found, m) if whole else []
    if len(left) >= 2 and len(left) >= .5 * max(1, len([w for w in re.findall(r"[A-Za-z][\w'-]{2,}", norm(text)) if (t := tokenize(w)) and not set(t) <= _COMMON])):
        return _worse(found, "asks_more", words=left[:4])
    return found


# ---------------------------------------------------------------- a question about something unknown
class Finder:
    """Looks for a question in all sentences and lines of the papers."""

    def __init__(self, m: Material):
        self.rows = [(u, s, k) for u in m.units if not u.draft for s, k in lines(u) if k != ASK and len(s) > 12]
        self.passages = Passages(m)
        self.index = TextIndex([norm(s) for _, s, _ in self.rows], [norm(f"{u.label}") for u, _, _ in self.rows])

    def look(self, text: str, about: dict) -> dict:
        r = Result(["said"])
        words = [w for w in dict.fromkeys(tokenize(norm(text))) if w not in _COMMON]
        hits = self.index.search(" ".join(words), 12) if words else []
        good = [(h["coverage"], *self.rows[h["index"]]) for h in hits if h["coverage"] >= .5]
        if not good:
            return r.close()
        cover, u, s, k = max(good, key=lambda x: (x[0], x[2] != WEAK, not specs.denies(x[1], x[2]), x[1].day or date.min))
        if specs.denies(u, s):
            r.against(u, s, "says_no", day=u.day)
        elif k == WEAK:
            r.against(u, s, "weak", day=u.day)
        else:
            r.got("said", u, s, day=u.day)
            if cover < .8 or len(words) < 2:
                r.say("only_similar")
            elif k == RULE:
                r.say("rule_only")
            if about["wants"] in _SPOKEN and not re.search(_SPOKEN[about["wants"]], norm(s)):
                r.say("not_said", what=about["wants"])
        return r.close()


def answer(text: str, about: dict, m: Material, finder: Finder, judged: dict[str, dict]) -> dict:
    """What the papers say about one question. ``judged``: the results of the topics, worked out once for all questions."""
    return second_sign(text, about, _answer(text, about, m, finder, judged), finder)


def second_sign(text: str, about: dict, found: dict, finder: Finder) -> dict:
    """"Evidence found" needs two signs that do not depend on each other. The first is a rule for the topic. The second is a search that knows no topic:
    it has to lead to the same paper, and what stands there must be a record, a list or a setting, unless the question asks for more than yes or no.
    ``near``: the passages that this search finds. They are shown, so that nobody has to look for the paper. ``others``: the best passage of each document."""
    title = topics.about(about["topic"])["title"].get("en", "") if about["topic"] else ""
    top = finder.passages.find(text, title)
    proof = [e for e in found["evidence"] if e["need"] != "concern" and e["source"] != "pc"]
    if found["status"] == MET and proof and "fact" not in found["need"]:
        first = list(dict.fromkeys(u.doc for u, _, _ in finder.passages.find(text, title, k=12, wide=False)))[:3]
        if not any(e["doc"] in first for e in proof) or not about["open"] and not any(e["kind"] in ("record", "ledger", "setting") for e in proof):
            found = _worse(found, "one_sign")
    shown = {(e["doc"], e["label"]) for e in found["evidence"]}
    near = [_passage(u, text_) for u, text_, _ in top if (u.doc, u.label) not in shown][:3]
    best: dict[str, dict] = {}
    for u, text_, _ in finder.passages.find(text, title, k=60):
        best.setdefault(u.doc, _passage(u, text_))
    return {**found, "near": near, "others": list(best.values())}


def _passage(u: Unit, text: str) -> dict:
    return {"doc": u.doc, "name": u.name, "label": u.label, "source": u.source, "quote": quote(text), "need": "near", "kind": u.kind, "day": u.day.isoformat() if u.day else ""}


def elsewhere(found: dict) -> list[dict]:
    """A passage was found. What do the three closest OTHER documents say? In the measurement the exception mostly stood there."""
    if found["status"] != MET:
        return []
    docs, out = {e["doc"] for e in found["evidence"]}, {}
    for p in found["others"]:
        if p["doc"] not in docs:
            out.setdefault(p["doc"], p)
    return list(out.values())[:3]


def with_model(found: dict, hint: dict, m: Material) -> dict:
    """What the rules found, together with what the model says after reading the closest passages itself.

    The rules see gaps and never misread a number, but they do not understand unusual words. The model finds nearly every paper, but it says "yes" too easily.
    So its "yes" counts where the rules have no objection, and an objection of the rules always stays. What it quotes has been compared with the paper before."""
    verdict, quotes = hint["answer"], []
    for q in hint["quotes"]:
        u = next((u for u in m.by_id[q["doc_id"]].units if u.label == q["label"]), None) if q["doc_id"] in m.by_id else None
        if u is not None and not any(q["text"][:60] in e["quote"] or e["quote"][:60] in q["text"] for e in found["evidence"]):
            quotes.append({"doc": u.doc, "name": u.name, "label": u.label, "source": u.source, "quote": q["text"], "need": "said", "kind": u.kind, "day": u.day.isoformat() if u.day else "", "ai": True})
    open_ = found["status"] == NONE or unsure(found)          # the rules have no objection
    why = [w for w in found["why"] if w[0] not in SOFT]
    if found["status"] == MET and verdict != "no" or open_ and verdict == "yes":
        status, why = MET, []
    elif verdict == "no" and found["status"] in (NONE, NO):
        status, why = NO, [["says_no", {}]]
        quotes = [{**q, "need": "concern"} for q in quotes]
    elif verdict == "nothing" and open_:
        status, why = NONE, []
    else:
        status = PARTLY
        why += [["ai_missing", {"words": hint["missing"]}]] if hint["missing"] and verdict != "nothing" else []
        why = why or [["one_sign", {}]]
    proof = [] if status == NONE else [*quotes, *found["evidence"]] if open_ else [*found["evidence"], *quotes]          # the best comes first
    given = [_passage(u, g["text"]) for g in hint.get("given", []) if g["doc_id"] in m.by_id and (u := next((u for u in m.by_id[g["doc_id"]].units if u.label == g["label"]), None))]          # searched for by meaning, so they come first
    shown = {(e["doc"], e["label"]) for e in proof}
    seen = [{**e, "need": "near"} for e in (*quotes, *found["evidence"])] if status == NONE else []
    return {**found, "status": status, "why": why, "evidence": proof[:8], "others": [*given, *found["others"]], "near": [e for e in (*seen, *found["near"]) if (e["doc"], e["label"]) not in shown][:4]}


def _answer(text: str, about: dict, m: Material, finder: Finder, judged: dict[str, dict]) -> dict:
    def topic(key: str) -> dict:
        if key in specs.MORE:          # with the words of the question, so that the right sentence is chosen
            return specs.judge(key, m, frozenset(tokenize(norm(text))) - _COMMON)
        if key not in judged:
            judged[key] = specs.judge(key, m)
        return judged[key]
    if (known := fact(text, m)) is not None:
        return known
    if not about["topic"]:
        return finder.look(text, about)
    out = topic(about["topic"])
    if out["status"] == NO and about["topic"] in _EITHER:          # "No, only a card machine" is the whole answer to such a question
        out = {**out, "status": MET, "why": [], "need": dict.fromkeys(out["need"], True), "evidence": [{**e, "need": "told"} for e in out["evidence"]], "facts": {**out["facts"], "denied": True}}
    out = fit(text, about, out, m)
    if out["status"] == NONE:          # the rules know no wording like this: what the search finds is shown, but it is never a full answer
        seen = finder.look(text, about)
        return _worse(seen, "only_similar") if seen["status"] == MET else seen
    if out["status"] == MET and about["second"] and _both(text):
        other = fit(text, {**about, "topic": about["second"], "wants": ""}, topic(about["second"]), m, whole=False)
        if other["status"] != MET:
            out = {**out, "status": PARTLY, "why": [*out["why"], ["second_part", {}], *other["why"]], "evidence": [*out["evidence"][:4], *other["evidence"][:3]]}
    return out


def _both(text: str) -> bool:
    """Two things in one question: "backed up every day and kept at a second location"."""
    return bool(re.search(r"\band\b|\?.+\?|, as well as|;", norm(text)))
