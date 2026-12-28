"""What a column is, judged by its name: Net amount is the sales figure, Sales person says who sold, Qty counts units.

Everything that has to know "which column is the customer" asks here: the figures that are offered, the reading of questions, the report. English names
come first, the Japanese ones beside them are for tables such as 日付・支店・顧客・金額.
"""
from __future__ import annotations

import re

_END = r"(?: ?[(\[].*)?$"        # "Net amount (£)"
# role: (kind of the column, English, Japanese). The first role that fits counts, so the special ones come first: Product group before Product.
_ROLES = {
    "code": ("text", r"\b(?:no|nos|number|num|id|code|ref|reference|sku|barcode|ean|postcode|zip|phone|telephone|mobile|fax)\b\.?" + _END + "|#$|^(?:tel|e-?mail|vat reg)", r"番号|コード|ＩＤ|№|郵便|電話|メール"),
    "remark": ("text", r"\b(?:notes?|comments?|remarks?|memo|address|narrative)\b", r"備考|メモ|摘要|住所"),
    "expense": ("text", r"\b(?:expense|cost|spend|overhead|nominal|account) (?:type|category|item|name|head|class|group)s?\b|^(?:expense|overhead|nominal)s?$", r"費目|科目|項目"),
    "group": ("text", r"\b(?:product|item|stock|goods|article)s? (?:group|category|type|family|range|class|line)\b|\bcategory\b|^(?:range|group|type)$", r"分類|カテゴリ|区分"),
    "supplier": ("text", r"\b(?:supplier|vendor|manufacturer)\b", r"仕入先|メーカー"),
    "person": ("text", r"\bsales ?(?:person|people|man|woman|rep|representative|agent|staff)\b|\brep\b|\baccount manager\b|\b(?:seller|agent|employee|staff|handled by|sold by|taken by|owner)\b", r"担当|社員|氏名"),
    "customer": ("text", r"\b(?:customer|client|buyer|account|company|sold to|bill to|debtor)\b", r"顧客|得意先|取引先|お?客"),
    "product": ("text", r"\b(?:product|item|article|goods|description|material)\b", r"商品|品目|製品|品名"),
    "branch": ("text", r"\b(?:branch|store|shop|site|location|depot|office|outlet|region|area|territory)\b", r"支店|店舗|営業所|拠点|地域|(?<!商)店$"),
    "department": ("text", r"\b(?:department|dept|division|team|cost cent(?:re|er))\b", r"部門|部署"),
    "price": ("number", r"\bprice\b(?! paid)|\b(?:cost|rate|charge|£|value) (?:per|each)\b|\beach\b|\brate\b", r"単価|(?<!原)価格?$"),
    "share": ("number", r"%|\b(?:percent(?:age)?|ratio|margin|average|avg|mean|age|temperature|score|rating)\b", r"率|割合|平均|年齢|時給|気温|温度"),
    "units": ("number", r"\b(?:qty|quantity|units?|pieces|pcs|volume|boxes|packs|cases)\b", r"数量|個数"),
    "profit": ("number", r"\bprofits?\b|^gp\b|\bcontribution\b", r"粗利|利益"),
    "cost": ("number", r"\bcosts?\b|\bcogs\b", r"原価|仕入"),
    "aside": ("number", r"\b(?:vat|tax|discount|postage|carriage|target|budget|forecast|plan|gross|deposit|balance|paid|outstanding|refund|credit)\b", r"税|値引|予算|目標|支払|残高|給与"),
    "sales": ("number", r"\b(?:net|sales|revenue|turnover|takings|amount|value|total|sum|income|spend)\b", r"売上|金額|受注額"),
}
_NET = re.compile(r"\bnet\b|売上|^金額$", re.I)         # of several amounts, the net one is the sales figure
_ORDER = re.compile(r"order|invoice|receipt|transaction|docket|伝票|注文|受注", re.I)
_COSTS = re.compile(r"\b(?:overheads?|expenses?|expenditure|spending|spend|outgoings|costs?|petty cash|purchases?|purchase ledger)\b|経費|費用|支出|出費", re.I)
_JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def is_japanese(text: str) -> bool:
    return bool(_JAPANESE.search(text))


def role(name: str, kind: str) -> str:
    """The role of one column, "" when the name says nothing."""
    if kind == "date":
        return "date"
    return next((key for key, (wanted, en, ja) in _ROLES.items() if wanted == kind and re.search(ja if is_japanese(name) else en, name, re.I)), "")


def of(columns: list[dict], table: str = "") -> dict[str, str]:
    """{role: name of the column}, for each role the best column. In a table of costs the amount is "spend" and not "sales"."""
    out: dict[str, str] = {}
    for c in columns:
        key = role(c["name"], c["kind"])
        if key == "code" and _ORDER.search(c["name"]):
            key = "order"
        if key and (key not in out or key == "sales" and _NET.search(c["name"]) and not _NET.search(out[key])):
            out[key] = c["name"]
    if "expense" in out or _COSTS.search(table) and "customer" not in out and not any(re.search(r"sales|revenue|turnover|売上", c["name"], re.I) for c in columns):
        if amount := out.pop("sales", None) or out.pop("cost", None):
            out["spend"] = amount
    return out


def is_money(name: str) -> bool:
    return role(name, "number") in ("price", "profit", "cost", "sales", "aside") or bool(re.search(r"[£$€¥]|\b(?:gbp|usd|eur|pounds?|wages?|salary|pay)\b|円|費用|経費", name, re.I))
