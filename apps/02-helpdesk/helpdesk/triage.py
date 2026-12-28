"""Category and a second look for emergencies. Rules first; the local model may only add to them."""
from __future__ import annotations

import json
import re
import unicodedata

from ai_core.errors import AIError

from . import urgent
from .desk import CATEGORIES

_RULES = {
    "network": r"\bvpn\b|\bwi-?fi\b|\bwireless\b|\binternet\b|\bbroadband\b|\brouters?\b|\bhotspot\b|\bfirewall\b|\bnetwork\b|\bshared? (?:folder|drive)s?\b|(?<!usb )(?<!hard )(?<!pen )\bdrive\b|"
               r"\b(?:folder|drive) (?:has )?(?:gone|vanished|disappeared)\b|\bweb ?pages? (?:is |are )?blocked\b|\bintranet (?:is|wont|does)",
    "account": r"\bpass? ?words?\b|\bsign(?:ed|ing)?[ -]in\b|\blog(?:ged|ging)?[ -]?(?:in|on)s?\b|\baccounts?\b|\blocked (?:out|myself)\b|\blocked me out\b|\bpermissions?\b|\bauthenticat\w+|"
               r"\baccess (?:to|for)\b|\bnew starters?\b|\bnew (?:colleague|employee|joiner)s?\b|\bleavers?\b|\b(?:is|are) leaving\b|\b(?:mov(?:ed|ing) (?:from|to)|"
               r"chang(?:ed|ing)) (?:\w+ ){0,3}(?:departments?|teams?|sales|finance|hr|operations)\b|\bmaternity\b|\bmarried\b",
    "mail": r"\be-?mails?\b|\bmail(?:s|box(?:es)?)?\b|\boutlook\b|\bsignatures?\b|\bcalendars?\b|\bteams\b(?! (?:folder|leader))|\bzoom\b|\b(?:online|video|teams|zoom) (?:meeting|call)s?\b|\bmicrophone\b|"
            r"\bmic\b|\battach\w*|\bout of office\b|\b(?:junk|spam)\b|\b(?:send|get|give)(?: \w+){0,6} (?:to|over to) (?:a |our |the )?(?:customer|supplier|client)s?\b",
    "device": r"\bprint(?:s|er|ers|ed|ing|out)?\b|\bcopier\b|\bscanners?\b|\btoner\b|\bpaper jam\b|\bmonitors?\b|\bscreens?\b|\bkey ?boards?\b|\bmouse\b|\bcharg(?:er|ing)\b|\bbatter(?:y|ies)\b|"
              r"\bheadsets?\b|\bcables?\b|\bhdmi\b|\busb\b|\bdocking\b|\bwebcam\b|\bspeakers?\b|\b(?:wont|does ?nt|will not) (?:switch|turn) on\b",
    "software": r"\bsoftware\b|\bprogram(?:me|mes|s)?\b|\bapps?\b|\binstall\w*|\bupdat(?:e|es|ed|ing)\b|\brestart\w*|\bwindows\b|\bexcel\b|\bspreadsheets?\b|\bpivot\b|\bword\b|\bpower ?point\b|\bpdfs?\b|"
                r"\blicen[cs]es?\b|\bcrash\w*|\b(?:froze|frozen|freezes)\b|\badministrator\b|\bmacros?\b",
}
_JA_ZH = {      # the plainest words of the other two languages
    "network": r"無線|ネット(?!ショップ)|回線|ルーター|共有(?:フォルダ|ドライブ)|つなが|繋が|网络|连不上|共享文件夹",
    "account": r"パスワード|サインイン|ログイン|アカウント|ロックされ|認証|権限|入社|異動|退職|密码|账号|登录|权限",
    "mail": r"メール|署名|予定表|カレンダー|オンライン会議|Web会議|会議で|チャット|マイク|添付|邮件|会议|日历",
    "device": r"複合機|プリンタ|印刷|モニター|ディスプレイ|画面が|キーボード|マウス|充電|バッテリ|電源|スマホ|ヘッドセット|ケーブル|カメラ|打印|显示器|键盘",
    "software": r"ソフト|アプリ|インストール|更新|アップデート|エクセル|ワード|ライセンス|フリーズ|固ま|マクロ|软件|安装|更新",
}
_COMPILED = {k: re.compile(f"{v}|{_JA_ZH[k]}", re.I) for k, v in _RULES.items()}
_SYSTEM = (
    "You sort the messages at the IT help desk of a British company. Read the message and write only JSON.\n"
    "u: Has one of these really happened? Then choose it, also when the writer plays it down, jokes or only mentions it in passing. If something has happened but you are unsure which one it is, choose the closest, not none.\n"
    "lost = a device, key, pass, bag or papers of the company are gone, forgotten somewhere or stolen\n"
    "phishing = a doubtful e-mail, text, phone call, QR code or website came in, or the writer clicked, typed or told something there\n"
    "malware = a warning page, a demand for money, things that move by themselves, files that suddenly do not open, an unknown USB stick or attachment was opened, a stranger controls the PC\n"
    "leak = information went to the wrong person, or people can see what they must not see\n"
    "intrusion = a sign-in, an approval request, a sent mail or a mail rule that was not the writer\n"
    "outage = a team, a floor, a branch or everybody cannot work, not only the writer\n"
    "fraud = changed bank details, a boss who wants a payment or gift cards, a bill for nothing, money that went to a cheat\n"
    "danger = smoke, fire, sparks, a burning smell, an electric shock, a swollen battery, water near electrical equipment\n"
    "stranger = somebody unknown in the building, a break-in, a tampered door or lock\n"
    "none = nothing has happened: questions about how something is done or what to do one day, requests, changes that the writer wants for themselves (their own bank account, their own calendar), a fault that concerns one person, "
    "a file that somebody moved, things left at home, a forgotten password, a mail from a colleague, training, something found again or long over, a figure of speech\n"
    "c: network = VPN, Wi-Fi, internet, shared folders and drives; account = signing in, passwords, permissions, people who join, move or leave; device = PC, printer, screen, keyboard, phone; "
    "software = programs, updates, how to do something in Excel; mail = e-mail, calendar, chat, online meetings; other = rooms, heating, parking, supplies and everything that is not IT")
# Own examples, short. They show the model that everyday wording counts, too.
_EXAMPLES = [("My card holder is gone, door card and all. I had it in the taxi this morning", "lost", "other"), ("How do I change my password?", "none", "account"),
             ("the bank texted and I put my number in, only the sender was from abroad", "phishing", "mail"), ("The printouts are very faint", "none", "device"),
             ("I put the bill for Company A in the envelope for Company B", "leak", "mail"), ("It says I signed in last night. I was at my sister's", "intrusion", "account"),
             ("Next desk, the one after that, no mail for any of us", "outage", "mail"), ("When is the fraud awareness course?", "none", "other"),
             ("The plug of the fan has a brown mark and it stinks", "danger", "device"), ("Head office wants the rent paid to another bank from this month, can you add it?", "fraud", "other"),
             ("A chap I don't know is having a look round the post room", "stranger", "other"), ("The update message comes every day, it drives me mad", "none", "software"),
             ("Only my Wi-Fi is slow, the others are fine", "none", "network"), ("I'd lost my charger but it was in the kitchen all along", "none", "device"),
             ("I've got a new bank account, whom do I tell so that my pay goes there?", "none", "account"), ("My headset is at home today, is there a spare one?", "none", "device"),
             ("What should I do if somebody steals my laptop one day?", "none", "other"), ("Where has Jo put the minutes of last week?", "none", "network"),
             ("Ever since the parcel firm's mail with the form in it, my PC is as slow as a snail. New one?", "malware", "device"), ("It's an oven up here, the first floor is on fire, can we have fans?", "none", "other")]
_SCHEMA = {"type": "object", "properties": {"u": {"type": "string", "enum": [*urgent.KINDS, "none"]}, "c": {"type": "string", "enum": list(CATEGORIES)}},
           "required": ["u", "c"], "additionalProperties": False}


def by_rules(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text).replace("\u2019", "'").replace("'", "")
    counts = {k: len({m.lower() for m in p.findall(norm)}) for k, p in _COMPILED.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] else "other"


def _messages(text: str) -> list[dict]:
    out = [{"role": "system", "content": _SYSTEM}]
    for example, u, c in _EXAMPLES:
        out += [{"role": "user", "content": f"Message: {example}"}, {"role": "assistant", "content": json.dumps({"u": u, "c": c})}]
    return [*out, {"role": "user", "content": f"Message: {text[:1500]}"}]


def warm_up(runtime) -> None:
    """Lets the model read the fixed part once, so that the first inquiry does not have to wait for it."""
    try:
        for _ in runtime.stream(_messages("Test"), 1, 0, _SCHEMA):
            pass
    except AIError:
        pass


def by_model(gateway, text: str) -> dict | None:
    """Always the model on this PC, whatever the settings say. None when there is none."""
    if not gateway.local_ready():
        return None
    try:
        raw, _ = gateway.text(_messages(text), "triage", local_only=True, max_tokens=30, temperature=0, schema=_SCHEMA)
        data = json.loads(raw)
    except (AIError, ValueError):
        return None
    if data.get("c") not in CATEGORIES:
        return None
    kind = data.get("u")
    return {"category": data["c"], "urgent": kind if kind in urgent.KINDS else ""}
