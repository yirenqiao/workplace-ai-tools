"""The words that firms print on invoices, credit notes, orders, delivery notes and receipts in English, wherever they are."""
from __future__ import annotations

import re

from .countries import COUNTRIES

_TAX = r"(?:V\.?A\.?T\b\.?|value added tax\b|GST(?: ?/ ?HST)?\b|HST\b|[PQ]ST\b|[CSI]GST\b|(?:sales |use )?tax(?:es)?\b)"


def words(pattern: str) -> re.Pattern:
    """Capitals do not matter, and a space may be missing: the reader of pictures sometimes drops one. TAX stands for VAT, GST, sales tax and so on."""
    return re.compile(re.sub(r"(?<!\[) (?!\])", " ?", pattern.replace("TAX", _TAX)), re.I)          # "[ ]" stays a space that has to be there


_w = words
TYPES = [("credit", _w(r"\bcredit (?:note|memo|advice|invoice)|adjustment note")), ("proforma", _w(r"\bpro[ -]?forma")), ("statement", _w(r"\bstatement(?: of account)?$|account statement|^statement\b")),
         ("delivery", _w(r"\b(?:delivery|despatch|dispatch|advice|collection) (?:note|advice|docket|slip)|packing (?:slip|list|note)|goods (?:out|advice|received|delivery) (?:note|docket|slip)|proof of delivery|shipping (?:note|list|slip)|consignment note|delivery ticket|delivery advice|bill of lading|waybill|^GRN$")),
         ("order", _w(r"\bpurchase order|^(?:official )?order(?: form)?$|\border form\b|^P\.?O\.?$|^(?:works|material|stock|supply|call[ -]?off) order$|^order (?:sheet|to supplier)$|\bpurchase requisition")), ("quote", _w(r"\bquotation|^quote\b|^(?:our |cost )?estimate\b")),
         ("receipt", _w(r"\breceipt\b")), ("invoice", _w(r"\binvoice\b|(?:V\.?A\.?T|tax)invoice\b|\bbill of costs|^(?:your )?(?:\w+ )?bill$|\bfee note\b|note of fees"))]
NO_TITLE = _w(r"\b(?:number|no\.?|num|date|address|ref(?:erence)?|total|to|amount|value|terms|quer\w+|enquir\w+|period)\b(?![a-z])|#|:|payment|please|this |your order|attached|against")

# ---------------------------------------------------------------- firms and addresses
CORP = (r"\b(?:Ltd|Limited|LLP|PLC|LP|CIC|CLG|DAC|Inc|Incorporated|Corp|Corporation|LLC|Pty|Pte|Pvt|GmbH|UG|KG|OHG|AG|BV|NV|SA|SAS|SARL|SRL|SpA|SL|SLU|AB|ApS|Oy|Lda|Kft|SE)\b\.?|\bL\.?L\.?[PC]\b\.?|\bB\.V\.|\bN\.V\.|\bS\.(?:A|L|R\.L)\.|\bS\.p\.A\.|\bA/S\b|\bAS$|Sp\. ?z ?o\. ?o\.|\bs\.r\.o\.|\bd\.o\.o\.|"
        r"& Co\b\.?|\b(?:and |& )?Company\b|\(UK\)")
TRADE = _w(r"& sons?\b|\bbros\b|\bbrothers\b|\bservices?\b|suppl(?:y|ies|iers)\b|logistics|haulage|transport|freight|couriers?|design|studios?\b|print(?:ers?|ing)?\b|baker[sy]|butchers?|caf[eé]|coffee|roasters|catering|kitchen|restaurant|bistro|\bbar\b|grill|hotel|\binn\b|\barms\b|tearooms?|farms?\b|dairy|nurser(?:y|ies)|garage|motors?\b|"
           r"electric(?:al|s)?\b|plumb(?:ing|ers?)|heating|build(?:ers|ing)\b|joinery|roofing|clean(?:ing|ers)|landscap|garden|solicitors|attorneys|accountants?|consult(?:ing|ancy|ants?)|surveyors|architects|training|academy|school|college|university|council|trust|energy|water\b|power\b|telecom|software|systems|solutions|technolog|wholesale|"
           r"trading|stationers?|packaging|paper|timber|lumber|hardware|hire\b|rentals?\b|security|pharmacy|stores?\b|supermarket|market\b|mart\b|foods?\b|brew(?:ery|ing)|filling station|service station|petrol|fuel|recruitment|staffing|publish|media|insurance|partnership|partners|associates|group\b|company\b|manufacturing|industries|equipment|instruments|international")
# the last lines of an address: a country, a postcode of one of the usual forms, or a town with its number (80331 München, 1012 AB Amsterdam, Singapore 049315)
POSTAL = re.compile("|".join(f"(?:{c.words})" for c in COUNTRIES.values() if c.words) + r"|\b\d{4,5},? (?:[A-Z]{2} )?[A-ZÄÖÜ][a-zäöüßé]{2,}|\b[A-Z][a-z]+ \d{6}\b|\b[A-Z][a-z]+ - ?\d{3} ?\d{3}\b|\b\d{3} ?\d{2} [A-ZÅÄÖ][a-zåäö]+|\bEircode\b")
ADDRESS = re.compile(POSTAL.pattern + r"|(?:^|, ?)(?:[A-Z][\w'’.]+ ){1,3}(?:Road|Street|Lane|Avenue|Drive|Close|Terrace|Crescent|Boulevard|Parade)$|\b(?:Unit|Suite|Ste|Flat|Floor|Level|Building|Bldg)\b\.? ?\d*|\bP\.? ?O\.? Box\b|\b\d+[A-Za-z]?,? (?:[NSEW]\.? )?[A-Z][\w'’.]+ (?:[A-Z][\w'’.]+ ){0,2}(?:Road|Rd|Street|St|Lane|Ln|Avenue|Ave|Close|Way|Drive|Dr|Court|Ct|Row|Hill|Place|Pl|Square|Sq|Park|Terrace|Crescent|Gardens|Wharf|Quay|Yard|Green|Mews|Boulevard|Blvd|Highway|Hwy|Parkway|Pkwy|Circuit|Esplanade|Parade|Pike|Trail|Loop)\b|"
                     r"\w+(?:stra(?:ß|ss)e|str\.|gasse|platz|weg|straat|gracht|laan|kade) ?\d+|\b(?:Rue|Avenue|Via|Calle|Carrer|Piazza|Plaza|Rua) (?:d\w+ )*[A-Z]\w+|(?:Business|Trading|Industrial|Retail|Office|Technology) (?:Park|Estate|Centre|Center)|\b(?:House|Mill|Works), ")
PHONE = re.compile(r"\+\d{1,3}[\d ()./-]{6,}\d|\(\d{2,5}\) ?\d{3}[\d -]{3,}|(?<!\d)\d{3}-\d{3}-\d{4}|(?<!\d)0\d[\d ()-]{7,13}\d|[\w.]@[\w-]+\.|https?:|\bwww\.|\.example\b|\b(?:Tel|Phone|Telephone|Fax|Mobile|Mob|Cell|Email|E-mail|Web|Website)\b", re.I)
TO = _w(r"^(?:(?:bill(?:ed|ing)?|invoiced?|sold|charge|credit(?:ed)?|prepared|supplied|issued|quot(?:e|ation)|estimate|proposal|statement|delivery? and invoice)[ -]?(?:to|for)(?: party)?|(?:invoice|billing|customer|client) (?:address|name|details)|customer|client|to|for(?= ?:)|messrs|buyer|(?:invoice|bill) recipient|received (?:with thanks )?from)\b(?! ?(?:PO|P\.O|accounts|care|support|enquir|no|number|ref|id|code|order|account|a/c|pay|services|professional|your|be|follow|our|the)\b)[ :]*")
SHIP_TO = _w(r"^(?:deliver(?:y|ed)?|ship(?:ped|ping)?|despatch(?:ed)?|goods)[ -]?(?:to|address)(?: party)?\b[ :]*")
SUPPLIER = _w(r"^(?:supplier|vendor|to(?: supplier)?|seller|order (?:to|placed with))(?: name| details| address)?\b(?! ?(?:no|number|ref|code))[ :]*")
FROM = _w(r"^(?:from|supplier|seller|issued by|vendor|supplied by|remit to|(?:make )?(?:checks? )?payable to|ordered by|buyer|purchaser)\b(?! ?(?:no|number|ref|code))[ :]*")
FROM_ORDER = _w(r"^(?:from|ordered by|buyer|purchaser|company)\b[ :]*")
NO_NAME = _w(r"^(?:F\.?A\.?O|attn|attention|c/o|the )?[ :.]*(?:accounts?(?: payable| dep(?:artmen)?t\.?| office)?|purchase ledger|finance(?: dep(?:artmen)?t\.?| team)?|goods (?:in(?:wards)?|receiving)|purchasing|(?:general |office |site |the )?manager|(?:hon\.? )?(?:treasurer|secretary|bursar|director|owner|occupier|clerk|head ?teacher|proprietor)|reception|stores)\b[ .,]*$|^(?:F\.?A\.?O|attn|attention|c/o|for the attention)\b|^dear\b")
NO_FIRM = _w(r"\binvoice\b|\bstatement\b|\btotal\b|\bpage\b|\bdescription\b|\bquantity\b|\bqty\b|thank you|\bterms\b|\bplease\b|\bpayment\b|\bdelivery note|\bpurchase order|\bcredit note|\breceipt\b|\bquotation|\bdate\b|\bTAX|\bABN\b|sort code|routing|account n|reference|\bdue\b|registered (?:in|office)|\bamount\b|\bbalance\b|original|\bcopy\b|\bwe \b|\byour? \b|goods remain|subject to|pro ?forma|\border (?:no|date)|customer|deliver|received|\bpaid\b|bacs|\bsale\b|authoris|the sum of|contactless|debit card|mastercard|\bvisa\b|packing slip|\bbank\b.*\d|\bcheck\b|\bguests? ?:|\bcontact\b|signature")
COMPANY = re.compile(rf"(?:(?:[A-ZÀ-Ý][\w'’.]*|[A-Z&]|&|and|of|the|for|[A-Z]\.)[ -]+){{0,6}}?(?:[A-ZÀ-Ý][\w'’.-]*[ ,]+)(?:\(?(?:UK|GB|North|South|Midlands|Ireland|USA|Australia)\)? )?(?:Pty\.? |Pte\.? |Pvt\.? )?(?:{CORP})(?: ?& ?Co\.? ?KG)?|(?:[A-Z][\w'’.]*[ -]+)+& (?:Sons|Son|Co|Daughters|Partners)\b\.?(?: (?:Ltd|Limited|LLP|Inc))?")
OWN_NAME = _w(r"payable to|registered (?:in|office|no)|property of|company (?:no|reg|number)|trading (?:name|as)|payee|on behalf of|part of|limited liability|remit")

# ---------------------------------------------------------------- amounts
NOT_TOTAL = _w(r"\bsub total|total (?:net|ex\w*|before|goods|qty|quantity|items|hours|weight|parcels|cartons|discount|fees|labou?r|materials|due last|taxable|TAX)|net total|TAX total|TAX amount|previous|brought forward|last (?:bill|invoice)|running|unit|\bon$")
_CUR = r"(?: \(?(?:in )?(?:[A-Z]{3}|£|€|[A-Z]{0,2}\$)\)?)?"
TOTAL = [(12, _w(rf"(?:total |net |balance |amount |now )?(?:amount |balance |sum )?(?:now )?(?:due|payable|owing|outstanding)\b(?: now| for payment| in full| to us)?{_CUR}(?! (?:by|on|date|within|in|upon)\b)|(?:amount |total |balance )?to pay\b|please pay(?! (?:by|within|to|in|on|this)\b)|pay this amount")),
         (10, _w(rf"(?:grand|invoice|gross|order|bill|overall|final|credit|receipt|quotation|quote|estimated) total\b|total (?:amount|invoice|credit(?:ed)?|cost|price|charges?|sum)?{_CUR} ?(?:\(?(?:inc\w*\.?|including|inclusive|with)(?: of)?(?: all)? TAX\)?)|total (?:invoice|credit(?:ed)?|order)(?: value| amount)?|invoice amount|amount invoiced|(?:charges?|amount|price) (?:this period )?with TAX|TAX inclusive total|amount credited|total to credit")),
         (8, _w(rf"\btotal(?: \(?(?:amount|charges?|paid|cost|price|value|this period)\)?)?{_CUR}|\bamount paid|\bpaid in full"))]
ADJUST = {"withheld": _w(r"\bC\.?I\.?S\.?\b|retention|withh(?:eld|olding)|\bTDS\b"), "carried": _w(r"brought forward|\bb/?f(?:wd)?\b|carried (?:over|forward)|previous (?:balance|bill|invoice|statement)|(?:last|opening|overdue) (?:bill|balance|statement)|balance (?:from|on) (?:last|your last|previous)"),
          "paid": _w(r"\b(?:deposit|(?:payments?|amounts?|sums?) (?:already |previously )?(?:received|paid|made|applied)|paid (?:to date|on account|in advance|already|by|on)|already paid|part payment|prepa(?:id|yment)|less paid|on account|retainer applied)\b"),
          "offset": _w(r"credit (?:applied|from|brought|balance|on account)|less credit|account credit"), "extra": _w(r"disbursements?|outside the scope|(?:not subject to|no|free of) TAX|non[ -]?taxable")}
DISCOUNT, CARRIAGE = _w(r"discount|rebate|less \d+(?:\.\d+)? ?%"), _w(r"\bcarriage|\bdelivery(?: charge| fee)?|\bpostage|\bp ?(?:&|and) ?p\b|\bshipping|\bfreight|\bhandling|\bpacking\b|small order|surcharge|\bs ?& ?h\b|\btip\b|gratuity|service charge")
_INC = r"inc(?:l(?:\.|uding|udes?|usive|uded)?|\.)?"
_TAX_IN = _w(rf"(?:{_INC}|of which|contains)(?: of)? TAX.{{0,16}}(?:\bof\b|@|\bat\b|:|\d%\)?$)|of which|TAX (?:included|element|content)|(?:{_INC}) (?:\d+(?:\.\d+)? ?% )?TAX (?:of|at|@)|{_INC} \d+(?:\.\d+)? ?% TAX$")
_TOTAL_IN = _w(rf"{_INC} ?(?:of )?(?:all )?(?:\d+(?:\.\d+)? ?% )?TAX|TAX (?:{_INC})\b|\bgross\b")
_NET = _w(r"\bnet\b|\bsub[ -]?total|\bex(?:c(?:l(?:uding|usive|udes)?)?)?\.? (?:of )?TAX|(?:before|without|less|excl?\.?|plus) TAX|\bgoods\b|\btaxable\b|\bvatable\b|TAX exclusive|standard[ -]rated|zero[ -]rated|exempt|TAX.{0,16}\bon\b ?\W?$|total (?:fees|charges|labou?r|materials)|\bour (?:charges|fees)|professional (?:charges|fees)")
IS_TAX, _NO_TAX = _w(r"\bTAX"), _w(r"TAX.{0,14}\d{6}|TAX (?:reg|no\b|number|invoice|id)|tax (?:point|date|invoice)|(?:date|point).{0,4}tax")
_NAMES = ((r"sales ?tax|use ?tax", "Sales tax"), (r"\bCGST\b", "CGST"), (r"\bSGST\b", "SGST"), (r"\bIGST\b", "IGST"), (r"\bHST\b(?! ?/)", "HST"), (r"\bPST\b", "PST"), (r"\bQST\b|\bTVQ\b", "QST"), (r"\bGST\b", "GST"), (r"\bV\.?A\.?T\b|value added", "VAT"))
ONLY_RATE = _w(r"(?:[A-Z]\d?|T\d|\*)?[ |]?(?:(?:standard|reduced|zero)(?:[ -]?rated?)?|exempt)?[ |]?(?:TAX )?(?:rate )?@? ?\(?(?:\d{1,2}(?:\.\d+)? ?%)?\)?(?: [A-Z])?")


def tax_name(text: str) -> str:
    return next((name for pattern, name in _NAMES if re.search(pattern, text, re.I)), "")


ADD_TAX = _w(r"(?:add|plus) TAX")


def kind_of(label: str) -> str:
    """What the words beside an amount say about it: tax, net, total, discount, carriage, one of ADJUST, or nothing."""
    t = re.sub(r"^\d{1,2} (?=[A-Z])", "", label.strip(" :|£€$"))          # "18 IGST @ 18%": the fields of a printed form are numbered
    if not t:
        return ""
    for name, pattern in ADJUST.items():
        if pattern.search(t) and not (name in ("paid", "extra") and re.search(r"\bdue\b|payable|zero|exempt", t, re.I)):
            return name
    if ADD_TAX.match(t):
        return "tax"
    if DISCOUNT.search(t) and not re.search(r"\b(?:after|total)\b", t, re.I):
        return "discount"
    if IS_TAX.match(t) and not (_NO_TAX.search(t) or _NET.search(t) or _TOTAL_IN.search(t)):
        return "tax"
    if _TAX_IN.search(t) and not re.match(r"(?:grand |invoice )?total\b.{0,40}(?:VAT|GST|HST|tax)\)?$", t, re.I):
        return "tax"
    if _TOTAL_IN.search(t) and not re.search(r"\bex(?:c|cl)?\.?\b", t, re.I):
        return "total"
    if CARRIAGE.search(t) and not re.search(r"total", t, re.I):
        return "carriage"
    if _NET.search(t) and not re.search(r"\b(?:net|goods) (?:VAT|GST|tax)\b", t, re.I):
        return "net"
    if IS_TAX.search(t) and not _NO_TAX.search(t):
        return "tax"
    return "total" if any(pattern.search(t) for _, pattern in TOTAL) and not NOT_TOTAL.search(t) else ""


# ---------------------------------------------------------------- dates and numbers
DATE_GOOD = {k: _w(v) for k, v in {"invoice": r"(?:invoice|bill|document|issue|inv\.?|billing)(?: ?/ ?tax)?(?: ?& ?tax point)? date|date of (?:invoice|issue|bill)|invoiced(?: on)?\b|(?:date )?issued(?: on)?\b|date ?(?:/|&|and) ?tax point|invoice date ?/ ?tax point", "credit": r"credit(?: note| memo)? date|date of (?:credit|issue)|issued(?: on)?\b|issue date|(?<!invoice)(?<!invoice[ ])date",
                                   "delivery": r"(?:delivery|despatch|dispatch|shipping|ship) date|date (?:of (?:delivery|despatch|dispatch)|despatched|dispatched|delivered|shipped)|delivered on", "order": r"(?:order|PO|P\.O\.) date|date (?:of order|raised|ordered)|raised", "receipt": r"(?:receipt|transaction|sale|invoice) date|date of (?:receipt|issue|sale|payment|invoice)|date paid",
                                   "statement": r"statement date|date of statement|as at|as of", "quote": r"(?:quotation|quote|estimate) date|date of quotation"}.items()}
DATE_ANY = _w(r"\bdated?\b")
DATE_BAD = _w(r"due|expir|valid|until|before|\bby\b|payment|paid|period|from|\bto\b|required|deliver(?!y note)|order(?! date)|service|supply|tax point(?!.{0,3}date)|collect|week|arriv|depart|check|original|invoice date$|start|end|next|last|print|work|visit|job|contract|ship")
SUPPLIED = _w(r"tax point|(?:time|date) of supply|supply date|tax date|(?:service|delivery) date")
DUE = _w(r"(?:payment |invoice |amount |balance |total )?due (?:date|on|by|for payment(?: by| on)?|before)|date due|payment (?:is )?(?:due|required|expected|date)(?: by| on| before| no later than)?|(?:please )?pay(?:able)?(?: this invoice| in full| us| the total| without deduction)? (?:by|before|on or before|no later than|until)|to be paid(?: by)?|(?:to be )?paid (?:by|before|no later than)(?= ?(?:the )?\d)|(?:pay|payment|transfer|settled?|remit)\b[^.;:]{0,60}?\bby(?=[ ]*$| ?(?:\d|(?-i:[A-Z])))|^by(?= ?\d{1,2} ?(?:st |nd |rd |th )?(?-i:[A-Z]))|settle(?:ment)?(?: is)?(?: due)? by|\bdue\b|direct debit (?:on|date)|collected on|terms")
DUE_BAD = _w(r"overdue|issue|deliver|required")
TERMS = re.compile(r"\b(\d{1,3}|seven|ten|fourteen|twenty[- ]one|twenty[- ]eight|thirty|sixty) ?-?(?:calendar )?days?\b|\bnet ?-?(\d{1,3})\b(?! ?[%.,\d])", re.I)
IS_TERMS, NOT_TERMS = _w(r"net|terms|pay|settle|due|invoice"), _w(r"end of|EOM|month|deliver|valid|return|quot|claim|discount|interest|shortage|notif|report|dispute|complain|warrant|working|business days|\d ?% ?\d* ?/? ?10")
DAYS = {"seven": 7, "ten": 10, "fourteen": 14, "twenty-one": 21, "twenty one": 21, "twenty-eight": 28, "twenty eight": 28, "thirty": 30, "sixty": 60}
_NO = r"(?:no(?:\.|s)?|number|num(?:\.)?|n[o°º]\.?|ref(?:\.|erence)?|#|id)(?![a-z])"
NUMBER = {"invoice": [(2.4, _w(r"^our invoice$")), (3, _w(rf"\b(?:(?:tax |sales )?invoice|inv\.?|bill) ?/? ?{_NO}")), (2.6, _w(rf"\b(?:document|doc\.?|folio|our|transaction|receipt) {_NO}"))], "credit": [(3, _w(rf"\bcredit(?: note| memo)? {_NO}|\bCN {_NO}|^CN(?= ?-?\d)")), (2.6, _w(rf"\b(?:document|doc\.?|our) {_NO}"))],
          "delivery": [(3, _w(rf"\b(?:delivery|despatch|dispatch|advice|DN|packing)(?: note| slip| list)? {_NO}")), (2.6, _w(rf"\b(?:document|doc\.?|consignment|shipment|docket|our|note) {_NO}"))], "order": [(3, _w(rf"\b(?:purchase order|order|P\.?O\.?) {_NO}|\bP\.?O\.?(?= ?[:#]| ?\d)|\bpurchase order(?= ?[:#]| [\w-]*\d)"))],
          "receipt": [(3, _w(rf"\b(?:receipt|sale|transaction|trans\.?|ticket|invoice|folio|bill|chq|check) {_NO}|\b(?:receipt|trans(?:action)?|ticket)(?= ?[:#]| \d)"))], "quote": [(3, _w(rf"\b(?:quotation|quote|estimate) {_NO}")), (2.6, _w(rf"\bour {_NO}"))], "proforma": [(3, _w(rf"\bpro ?-?forma(?: invoice)? {_NO}|\binvoice {_NO}")), (2.6, _w(rf"\b(?:document|our) {_NO}"))],
          "statement": [(3, _w(rf"\bstatement {_NO}"))]}
ANY_NUMBER = [(2.2, _w(rf"\b(?:ticket|docket|folio|delivery note) ?/? ?(?:invoice )?{_NO}|\binvoice ?[:#](?= ?\S*\d)|\bfee note {_NO}")), (1.6, _w(r"^(?:\d{1,2} )?(?:no\.?|number|n[°º])$"))]
TITLE_NO = _w(r"^(?:tax |VAT |GST |sales |our |commercial )?(?:invoice|bill|credit note|credit memo|(?:credit )?adjustment note|delivery note|despatch note|packing slip|purchase order|quotation|quote|estimate|receipt|statement|pro ?-?forma invoice)[ :#]*(?:no\.?|number|n[°º])?[ :#.]*(?=\S*\d)")
NOT_NUMBER = _w(r"order|\bP\.?O\.?\b|customer|cust\b|account|a ?/ ?c\b|\bacc\b|client|\bTAX|\bABN\b|\bGSTIN\b|company|co\. ?no|registration|registered|\breg\b|\bUTR\b|job|contract|project|vehicle|tel|phone|sort|routing|card|auth|till|table|terminal|merchant|serial|batch|your|page|room|booking|meter|supply number|original|against|line no|part no|item no")
PO = _w(rf"\b(?:your |customer(?:'?s)? |cust\.? |client )?(?:purchase order|P\.? ?O\.?|order)(?: {_NO})|\b(?:your |customer(?:'?s)? |cust\.? |client )(?:(?:works |job )?order|P\.? ?O\.?|purchase order|ref(?:erence|\.)?)\b|\bP\.O\.(?=[ :])(?! ?box)|\bPO(?=[ :#]| ?\d)|\bpurchase order(?= ?:| [\w-]*\d)|^order(?: ?:|(?=[ ][A-Z]{{0,5}}[-/ ]?\d))|^reference$|^(?:customer )?purchase order$")
TAX_NO = _w(rf"(?:\bTAX(?! ?(?:invoice|receipt|credit|point|date|period))(?: ?(?:reg(?:istration|\.|n\.?)?|id(?:entification)?|ident\w*|payer))?(?: {_NO})?|\bA\.?B\.?N\b\.?|\bGST ?IN\b|\bUEN\b|\bIRD (?:no\.?|number)|\bBN\b|\bbusiness number\b|\bEIN\b|\bUSt-?Id(?:-?Nr)?\.?)")

# ---------------------------------------------------------------- the headings of a table
NAME_COL, QTY_COL, UNIT_COL, PRICE_COL, AMOUNT_COL, RATE_COL, DATE_COL, CODE_COL, DISC_COL, OTHER_COL = "name", "qty", "unit", "price", "amount", "rate", "date", "code", "disc", "other"
_PART = r"(?:unit|each|item|list|net|sell(?:ing)?|trade|cost|hourly|day|daily)"
COLUMNS = [(DISC_COL, _w(r"^(?:disc(?:ount)?\.? ?%|% ?disc(?:ount)?\.?)$")), (OTHER_COL, _w(r"^(?:disc(?:ount)?(?: ?%| amt| amount)?|(?:to follow|back ?order(?:ed)?|outstanding|o/?s|balance)|TAX (?:amount|amt|value|net|\W)|line TAX|gross(?: amount| total| value)?|(?:total|amount|value) (?:inc\w*)(?: TAX)?|notes?|location|checked|bin|ordered|qty ordered|quantity ordered|due|required(?: by)?|delivery date|hs code|origin|(?:net|gross|total|tare) (?:kgs?|weight|wt\.?|kilos?)(?: \(?kgs?\)?)?|batch(?: no\.?)?|lot(?: no\.?)?|qty\.? ord\.?|(?:qty |quantity )?(?:b/?o|back[ -]?order(?:ed)?|to come|rem(?:aining|\.)?|bal\.?|not del(?:ivered|\.)?|short|o/?d))$")),
           (DATE_COL, _w(r"^(?:(?:service|job|work|delivery|del\.?|visit|start|shift|transaction)? ?date|date of \w+|week ending|w/?e|week commencing|w/?c|day|period)$")),
           (CODE_COL, _w(r"^(?:(?:item|product|prod\.?|stock|part|line|our|cat\.?|job|consignment|ticket|order|docket|sheet|style|model) ?(?:code|no\.?|number|ref\.?|reference|#|id)|sku|code|ref\.?|reference|no\.?|#|line|consignment|job|docket|ln|pos\.?|pump|upc|hsn(?: ?/ ?sac)?|sac)$")),
           (RATE_COL, _w(r"^(?:TAX|TAX rate|rate of TAX|TAX ?%|% ?TAX|TAX code|T/?C|VC|V|S/?Z|TAX @|TAX band|rate ?%|taxed)$")),
           (PRICE_COL, _w(rf"^(?:{_PART} ?(?:price|rate|cost)(?: each| ex| excl?| \(?(?:p|pence)\)?| per \w+)?|price ?(?:each|per|/)? ?(?:unit|item|each|hour|day|lit(?:re|er)|kwh|1,?000|case|\w+)?|rate(?: per (?:hour|day|unit|mile|km|kwh))?|each|@|p/unit|pence per \w+|per hour|per (?:unit|item|kg|day|litre)|(?:our|your|agreed|quoted|contract|list|special|discounted|catalogue) price|\W ?each|\W/?(?:unit|hr|hour|day)|cost each)$")),
           (QTY_COL, _w(r"^(?:q'?ty\.?|(?:order |weight ?/ ?)qty(?: UoM)?|this delivery|quantity|quant\.?|units(?: used)?|no\.? (?:of|off) \w+|hours?|hrs|days|nights|lit(?:re|er)s|gallons|kwh|usage|consumption|miles|km|weight|tonnes?|supplied|delivered|(?:qty|quantity) (?:supplied|delivered|shipped|sent)|del'?d|shipped|despatched|dispatched|sent|cases|cartons|packs|boxes|rolls|pairs|reams|sheets|pallets|bags|bottles|kg|covers|copies|(?:hours|hrs) ?/ ?(?:qty|quantity)|(?:qty|quantity) ?/ ?(?:hours|hrs|units?|pcs)|q|no\.? of|pcs|pieces|count|how many|number of \w+|(?:qty|quantity|units|pcs|pieces)\.? (?:invoiced|billed|req'?d|required|packed|picked|loaded|issued|received|despatched|dispatched|del(?:\.|'d)?|desp\.?)|(?:invoiced|billed|packed|picked|loaded|issued|received|rec'?d|deliv'?d|now delivered|del\.?)(?: (?:qty|quantity))?|qty\.? del\.?)$")),
           (UNIT_COL, _w(r"^(?:unit|units|uom|u/?m|per|pack(?: size)?|size|case(?: size)?|unit of (?:measure|issue|sale)|sold by|sales unit)$")),
           (AMOUNT_COL, _w(r"^(?:(?:line |net |total |ext(?:ended|\.)? |goods |nett )?(?:amount|amt\.?|value|total|price|cost|sum|charge)(?: net| \(?net\)?| due)?|nett?|goods|£|€|\$|£ ?p|ext\.?|extension|charges?|total net|total goods|fee|fees|credit|value of works?|with TAX|debit)$")),
           (NAME_COL, _w(r"description|details|\bitems?\b|product|particulars|activity|services?|goods|works?\b|narrative|article|title|charge|treatment|commodity|materials|what|reason|location|journey|for\b|designation|contents|concept|transaction|\bjob\b"))]
HEAD = _w(r"(?:unit |net |line |total |TAX |item |product |stock |part )?(?:price|cost|rate|amount|value|total|code|no\.?|TAX)(?: (?:ex|exc|excl|inc|incl)\.? TAX| \(?[£€$]\)?| each)?|q'?ty\.?|quantity|description(?: of (?:goods|work|services))?|details|item|product|particulars|units?|date|hours|disc(?:ount)?\.?|(?:net|goods|gross|amt\.?)(?: \(?[£€$]\)?)?|TAX ?%?|pack(?: size)?|size|pos\.?|article|job")
BESIDE = _w(r"\(? ?\b(?:ex|exc|excl|excluding|exclusive|inc|incl|including|inclusive|plus)\b(?: of)?(?: TAX)?\)?|\((?:[£€$]|[A-Z]{3}|p|pence|ex|net)\)|(?<=\w)[ ](?:US|AU?|CA?|NZ|SG?|HK)\$$|(?<=\w) ?[£€$]$|(?<=\w)[ ](?-i:[ER])$|^[£€$] ?(?=\w)|\bin (?:£|€|\$|pounds|dollars|euros?)\b")
STOP = _w(r"^(?:sub ?-?total|total|(?:order|bill|credit) total|net(?:t)?(?: total| amount| goods| value)?\b|TAX|goods total|total goods|amount (?:due|payable|to)|balance|grand total|invoice total|(?:carriage|shipping|freight|postage)(?: net| & handling| and handling)?$|less(?! ?re-? ?stocking)\b|gross|please|payment|terms|bank|continued|page \d|thank|E ?& ?O|zero[ -]rated|standard[ -]rated|exempt\b|summary|taxable|non[ -]?taxable|deposit|settlement|discount$|goods remain|(?:goods|items|sales|net|total) (?:at|@) \d|notes?:|remit|make checks?)")
SUM = _w(r"^(?:sub ?-?total|total|net (?:total|amount)|amount (?:due|payable)|balance|(?:grand|invoice|order|bill|credit) total|non[ -]?taxable|taxable)\b")          # to the right of the margin only these end a table
NO_ITEM = _w(r"\btotal|^(?!.*exempt).*\bTAX|amount|balance|deposit|discount|\bdue\b|\bpaid\b|sort code|account|\bdate\b|\btel\b|^(?:payment )?terms|\bcash\b|\bcard\b|change\b|\bnet\b|shipping|freight")
UNITS = r"each|ea|box(?:es)?|bx|packs?|pks?|pkts?|packets?|cases?|cs|ctns?|cartons?|bags?|bottles?|btls?|rolls?|reams?|sheets?|sets?|pairs?|prs?|dozen|doz|kg|g|lbs?|oz|t|tonnes?|tons?|l|ltrs?|lit(?:re|er)s?|gal(?:lons?)?|ml|m|mtrs?|met(?:re|er)s?|ft|m2|m²|sqm|sq ?m|hrs?|hours?|hr|days?|nights?|wks?|weeks?|months?|mths?|units?|u|pcs?|pieces?|pallets?|plts?|trays?|tubs?|tins?|cans?|crates?|drums?|kegs?|jobs?|visits?|miles?|km|kwh|users?|licen[cs]es?|seats?|trips?|loads?|covers?|people|persons?|delegates?|pages?|copies|lengths?|off|no|x"

# ---------------------------------------------------------------- the bank account
BANK_NAME = re.compile(r"((?:[A-ZÀ-Ý][\w'’]*|&|and|of)(?: (?:[A-ZÀ-Ý][\w'’]*|&|and|of)){0,4} (?:Bank|BANK|Building Society|BUILDING SOCIETY|Credit Union)(?: (?:of|plc|PLC|N\.?[AV]\.?|AG|(?!Sort|Account|Details|IBAN|BIC|BSB|Transfer|A/c|Acc)[A-Z][a-z]+))*|(?:Bank|Banque|Banco|Bankhaus|Caja|Caixa) (?:of |de |del )?[A-Z]\w+(?: [A-Z]\w+)?|\b[A-Z]\w+(?:bank|sparkasse)\b(?: (?:N\.V\.|AG|[A-Z][a-z]+))?)")
SORT, BSB, ROUTING, IBAN, BIC = _w(r"\bsort(?:ing)?(?: code)?\b|\bS/C\b"), _w(r"\bB\.?S\.?B\b(?: ?(?:no\.?|number|code))?"), _w(r"\b(?:ABA|routing)(?: ?/? ?(?:transit|routing))?(?: ?(?:no\.?|number|num|#))?|\bRTN\b"), _w(r"\bIBAN\b(?: no\.?| number)?"), _w(r"\b(?:BIC|SWIFT)(?: ?/ ?(?:BIC|SWIFT))?(?: code)?\b")
ACCOUNT = _w(r"\b(?:bank )?(?:account|acc(?:oun)?t?\.?|a/c)(?: (?:no\.?|number|num|#))?\b(?! ?(?:name|holder|manager|ref))")
HOLDER = _w(r"\b(?:account|a/c|acc(?:t)?\.?) (?:name|holder)\b|\bpayee\b|\b(?:payable|payments?|transfer|remit\w*) to\b|\bname of account\b|\bbeneficiary\b|\bin favou?r of\b|\baccount in the name of\b")
