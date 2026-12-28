"""Decides how confidential a text is, before any AI sees it.

confidential  personal data, passwords/keys, or words such as "commercial in confidence", "salary", 社外秘, 給与
internal      ordinary company business (minutes, rules, sales ...)
public        nothing company-specific was found

These are rules, not understanding. They can miss things, so the user also sees the exact text
before it leaves the PC, and an administrator can switch outside use off completely.
"""
from __future__ import annotations

import re
import unicodedata

from . import pii, words_en

LEVELS = ("public", "internal", "confidential")

_CONFIDENTIAL = {
    "marked": r"社外秘|極秘|(?<!非)機密|秘密保持|取扱注意|部外秘|関係者限り|親展|confidential|in confidence|top ?secret|do not (?:distribute|forward|share)|not for (?:distribution|circulation)|for your eyes only|restricted (?:circulation|document|information)|under (?:an? )?(?:NDA|embargo)|trade secrets?|绝密|机密|内部资料|保密",
    "money": r"契約金額|見積(?:金額|額)|原価|仕入(?:値|価格)|粗利|値引き?率|未公表|未公開|未発表|報价|合同金额|成本价|未公开|contract (?:value|price|sum|amount)|quoted (?:price|rate)|cost price|purchase price|(?:gross|profit) margin|mark-?up|discount rate|rate card|not yet (?:public|announced)|unannounced|unpublished|pre-?announcement",
    "people": r"給与(?!口座|振込|支払日)|給料(?!日)|賞与|年収|人事評価|査定|懲戒|休職|退職勧奨|健康診断|病歴|診断書|工资|薪资|绩效考核|病历|(?<!with your )(?<!with the )(?<!with their )(?<!your next )(?<!the next )(?<!next month's )\bsalar(?:y|ies)(?! (?:payment date|account|day|run))|\bpayroll (?:data|list|file|report|figures|export|records?)|\bbonus(?:es)? (?:of|paid|payment)|pay (?:rise|review|grade|slip)|payslip|performance (?:review|appraisal|rating)|\bappraisals?\b|disciplinary (?:hearing|case|record|warning|proceedings|meeting|file)|grievance (?:raised|against|case)|redundanc(?:y|ies) (?:list|plan|programme|consultation|payment)|dismissal (?:letter|of)|medical (?:record|report|history|condition)|diagnos(?:is|ed)|sick note",
    "deal": r"買収|合併|資本提携|訴訟|和解金|入札価格|収購|收购|诉讼|acquisition(?! of (?:equipment|customers))|\bmerger|take-?over|lawsuit|litigation|legal (?:claim|action|dispute)|settlement (?:sum|amount|agreement|offer)|(?:tender|bid) price|due diligence",
}
_SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_\-]{16,}|\bAKIA[0-9A-Z]{16}\b|\bghp_[A-Za-z0-9]{30,}|\bAIza[0-9A-Za-z_\-]{30,}"
    r"|(?:パスワード|暗証番号|password|passwd|密码|api[ _-]?key|APIキー|token)\s*(?:は|が|is|是)?\s*[:：=は]\s*"
    # not 「パスワードは12文字以上」 or 「パスワードは付箋に書かない」, which are rules and no passwords
    r"(?!\d+\s*(?:文字|桁|種類|回|日|個|か月|位|个|天|characters|digits|days|letters|times)|(?:at least|minimum|never|not|must|should|is|are|will|can|your|the|a|an|change|reset|see|ask|min)\b)(?:(?=[^\s、。]*[A-Za-z0-9])[^\s、。]{4,}|[^\s、。]{2,20}です)"
    r"|(?:password|passwd|passcode|pass ?phrase|密码)\s*(?:is(?: now)?|是|to|was)\s*(?!\d+ (?:characters|digits|days))(?=[^\s、。]*\d)[^\s、。]{4,}|\bPIN(?: code)?\s*(?:is|:|=)\s*\d{4,8}\b", re.I)
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,16}(?!\d)")
_INTERNAL = re.compile(
    r"社内|弊社|当社|我が社|議事録|規程|就業規則|稟議|決裁|内線|取引先|得意先|顧客|売上|受注|発注|請求書|納期|在庫|部長|課長|"
    r"公司内部|我司|会议纪要|客户|销售额|订单|\binternal|our company|\bminutes of\b|\bcustomers?\b|\bclients?\b|\brevenue|\binvoices?\b|purchase orders?|\bsuppliers?\b|\bsales\b|\bstock\b|\borders\b|\b(?:customer|sales|open|new) order\b|\border (?:no\b|number|book|form)|\bstaff\b|\bemployees?\b|expense|\bhead of\b|line manager|\bdepartment|\bpolicy\b|\bprocedure\b|deliver(?:y|ies)\b|\bagenda\b|quarterly|intranet", re.I)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def secrets_in(text: str) -> list[tuple[int, int]]:
    """Spans of keys, passwords and card numbers. NFKC is not applied here so positions stay valid."""
    norm = pii.normalize(text)
    spans = [m.span() for m in _SECRET.finditer(norm)]
    for m in _CARD.finditer(norm):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 16 and _luhn(digits):
            spans.append(m.span())
    return spans


def classify(text: str, floor: str = "public", extra: list[str] | None = None) -> dict:
    """Returns {"level", "reasons"}. ``floor`` is the level of the source document, if any."""
    level, reasons = LEVELS.index(floor), []
    if floor != "public":
        reasons.append({"code": f"doc_{floor}"})
    norm = unicodedata.normalize("NFKC", text or "")
    counts: dict[str, int] = {}
    for span in pii.find_spans(text or ""):
        counts[span.type] = counts.get(span.type, 0) + 1
    if counts:
        level = 2
        reasons.append({"code": "pii", "count": sum(counts.values()), "types": sorted(counts)})
    if secrets_in(text or ""):
        level = 2
        reasons.append({"code": "secret"})
    for name, pattern in _CONFIDENTIAL.items():
        hit = re.search(pattern, norm, re.I)
        if hit:
            level = 2
            reasons.append({"code": name, "word": hit.group()})
    for word in extra or []:
        if unicodedata.normalize("NFKC", word).lower() in norm.lower():
            level = 2
            reasons.append({"code": "company_word", "word": word})
            break
    hit = _INTERNAL.search(norm)
    if hit and level < 1:
        level = 1
        reasons.append({"code": "business", "word": hit.group()})
    if not reasons:
        reasons.append({"code": "nothing_found"})
    return {"level": LEVELS[level], "reasons": reasons}


def mask(text: str) -> tuple[str, int]:
    """Masks secrets and personal data. Applied to everything that leaves the PC."""
    count, parts, pos = 0, [], 0
    merged: list[list[int]] = []
    for start, end in sorted(secrets_in(text)):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in merged:
        parts += [text[pos:start], "[secret]" if words_en.is_english(text) else "［秘密情報］"]
        pos, count = end, count + 1
    result = pii.mask("".join(parts) + text[pos:])
    return result.masked_text, count + result.total
