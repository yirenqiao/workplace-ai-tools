"""How questions in English are read.

Whatever the rules recognise is replaced by a tag, in this order: limits, comparison, period, names that stand in the data, columns, units of time,
figures. "Top 10 customers in Dunmere by profit last quarter" becomes "top 10 <c4s> in <v0> by <m0> <period>". The patterns for the sentence then only
have to know tags and a few small words: "by <c4>" splits, "without <v0>" leaves out, "top 10 <c4s>" ranks. A word that is neither a tag, nor part of a
pattern, nor small talk ended up nowhere, and the person gets to see it.

The word lists come first, the patterns that use them after that.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher

from ai_core import periods, periods_en
from ai_core.words_en import MONTH, MONTHS, SMALL, STOP, number_words

from . import roles
from .reading import Reading, date_column, grain_for
from .tables import Tables, literal, q

# ---------------------------------------------------------------- word lists
# what people call a column with this role
_NOUNS = {
    "person": r"sales ?(?:persons?|people|m[ae]n|wom[ae]n|reps?|representatives?|staff|team members?|colleagues?|guys)|reps?|sellers?|account managers?|employees?|colleagues?|team members?|staff(?: members?)?",
    "customer": r"customers?|clients?|buyers?|accounts?|companies",
    "group": r"(?:product|item|stock) (?:groups?|categor(?:y|ies)|types?|famil(?:y|ies)|ranges?|classes)|categor(?:y|ies)|ranges?|groups?|(?:types?|kinds?|sorts?) of (?:products?|goods|stuff|items?|things)",
    "product": r"products?|items?|articles?|goods|skus?|lines?|things?",
    "branch": r"branch(?:es)?|offices?|sites?|locations?|depots?|stores?|shops?|regions?|areas?|places?",
    "department": r"departments?|depts?|teams?|divisions?|cost cent(?:re|er)s?",
    "supplier": r"suppliers?|vendors?|manufacturers?",
    "expense": r"(?:expense|cost|spend|spending|overhead) (?:types?|categor(?:y|ies)|items?|heads?|headings?|lines?|areas?)|(?:types?|kinds?|sorts?|areas?) of (?:expenses?|costs?|spending|spend|overheads?)|categor(?:y|ies)|headings?|types?|items?|things?",
}
_ORDER = r"(?:order|transaction|deal|invoice)"
_TYPICAL = r"(?:average|avg|mean|typical|usual)"
# figure: how it is asked for. The first line that fits counts, so the longer expressions stand first. <C> is the column of the customers.
_FIGURES = [
    ("units_per_order", rf"how many <v\d+> (?:are |do we get |go |is )?(?:there )?(?:per|in an?|on an?|in each|to an?) (?:{_TYPICAL} )?{_ORDER}|how many (?:units|pieces|items) (?:are |is |go |do we get )?(?:there )?(?:in|on|per|to) (?:an? |the |each )?(?:{_TYPICAL} )?{_ORDER}|{_TYPICAL} (?:number of )?(?:units|quantity|qty|pieces|items)(?: (?:per|in an?|on an?|an?|for each|for an?) {_ORDER})?|(?:units|quantity|pieces|items) (?:per|an) {_ORDER}"),
    ("sales_per_customer", rf"{_TYPICAL} <C> (?:spend|spending|sales|revenue|turnover|value|purchases?|spends|buys|worth)|{_TYPICAL} (?:spend|spending|sales|revenue|turnover|value|purchases?|takings)(?: (?:per|of (?:an?|each|our)|for each|from each|by|for an?) )<C>|(?:an?|the|each) {_TYPICAL} <C> (?:spends?|buys?|brings? in)"
                           rf"|(?:spend|sales|revenue|turnover) per <C>(?= (?:by|in each|for each|per|at each|across)\b)|{_TYPICAL} <C>"),
    ("order_value", rf"{_TYPICAL} (?:sales? )?(?:{_ORDER}s?|basket|sale)(?: (?:values?|sizes?|amounts?|worth|spend))?|aov|(?:order|basket|transaction|invoice) (?:value|size)s?|(?:value|sales|revenue|turnover|spend|amount|spent) (?:per|for each|an) (?:{_ORDER}|sale)"
                    rf"|{_TYPICAL} (?:value|amount|size|worth) (?:of |per |for )?(?:an? |each |our |the |all )?(?:{_ORDER}|sale)s?|(?:an|the|each|one) {_ORDER}(?: is| was)? worth"),
    ("gross_margin", r"(?:gross |net |profit |sales )*margins?(?: percentages?| %| rates?| percent)?|profitability|gp ?%|percent(?:age)? profit|(?:gross )?profit (?:percentages?|%|rates?)|gross profit as an? (?:percentage|share) of (?:sales|revenue|turnover)"),
    ("gross_profit", r"gross profits?|gp|profits?|profitable|earnings|contribution|(?:make|made|making|makes|earn|earned|earning|earns) (?:on|from|out of)"),
    ("average_price", rf"(?:{_TYPICAL} )?(?:selling |sales |unit |sale |net |sell )*prices?(?: per unit| each| point)?|(?:charge|charged|charging)(?: for| per)?|(?:go|goes|sells) for|(?<!we )pays? for|(?:sales|revenue|turnover) per (?:unit|piece|item)|pricing"),
    ("sales", rf"(?:total |net )*(?:value|worth) of (?:the |our |all )?(?:{_ORDER}s|sales)"),
    ("order_value", rf"(?P<keep>bigger|biggest|larger|largest|smaller|smallest) {_ORDER}(?P<s>s?)(?: on average)?"),
    ("orders", rf"(?:number|count|numbers|total number|volume) of (?:sales |different |separate |individual )?(?:{_ORDER}s|sales)|how many (?:of (?:the |our |these |all )*)?(?:sales |different |separate |individual )?(?:{_ORDER}s|sales|times)|how often|(?:sales )?{_ORDER} (?:numbers?|counts?|volumes?|totals?)"),
    ("bare_orders", rf"sales orders?|{_ORDER}s?|(?P<keep>busy|busier|busiest|quiet|quieter|quietest)"),
    ("units", r"(?:number|quantity|quantities|volume|amount|count) of (?:units|pieces|boxes|packs|cases|items)(?: of)?|how many (?:units|pieces|boxes|packs|cases|items|rolls|bottles|reams)(?: of)?|units?|quantit(?:y|ies)|qty|volumes?|pieces|how many(?= (?:<v\d+>|(?:of|did|have|has|do|were|was)\b(?! (?:there|that|it))))"),
    ("spend", r"running costs?|overheads?|expenses?|expenditures?|costs?|costing|spend(?:s|ing)?|spent|outgoings?|bills?|pay(?:s|ing|ments?)?|paid|outlay"),
    ("cost", r"costs? of (?:goods(?: sold)?|sales?)|cogs|(?:buying|purchase|purchasing|product) (?:costs?|prices?)|cost prices?|costs?|costing"),
    ("sales", r"net (?:amounts?|sales|values?)|sales(?: value| figures?| revenue| numbers| volume| totals?| amounts?| performance)?|revenues?|turnover|takings|income|billings?|values?"),
]
# verbs that point to the sales figure when no noun does. "What did we spend" is no question about sales, "What did Fennick & Pask spend" is one.
_VERBS = r"(?:out)?(?:sold|sells?|selling)|sellers?|shift(?:ed|ing)?|bought|buy(?:s|ing)?|purchas(?:e|es|ed|ing)|ordered|ordering|take|took|taken|taking|bring(?:s|ing)? in|brought in|worth|money|make|made|makes|making|earn(?:s|ed|ing)?|(?<!we )(?:spend(?:s|ing)?|spent)|do business|(?<=we )(?:mov(?:e|ed|ing)|ship(?:ped)?|dispatch(?:ed)?)"
_UNIT_WORDS = {"day": "day daily days", "week": "week weekly weeks", "month": "month monthly months", "quarter": "quarter quarterly quarters", "year": "year yearly years annual annually"}
_MOST = r"top|best|biggest|largest|highest|greatest|strongest|leading|most|busiest|fastest|main|major|key|bestselling|priciest|dearest|heaviest|winning|star"
_LEAST = r"bottom|worst|smallest|lowest|weakest|least|fewest|poorest|slowest|slow|quietest|cheapest|lightest|poor|weak|laggards?"
_GREW = r"gr[eo]w(?:n|s|ing|th)?|ris(?:e|es|en|ing)|rose|increas(?:e|es|ed|ing)|gain(?:s|ed|ing|ers?)?|risers?|winners?|improv(?:e|es|ed|ing|ement)|up|climb(?:s|ed|ing)?|jump(?:s|ed|ing)?|soar(?:s|ed|ing)?|pick(?:s|ed|ing)? up|(?:getting|gone|going|got) (?:better|bigger|higher|stronger)"
_FELL = r"f[ae]ll(?:s|en|ing|ers?)?|drop(?:s|ped|ping)?|declin(?:e|es|ed|ing)|decreas(?:e|es|ed|ing)|down|shr[iau]nk(?:s|ing)?|slip(?:s|ped|ping)?|slump(?:s|ed|ing)?|los(?:t|ing|e|es|ers?)|slid(?:e|es|ing)?|backwards|(?:getting|gone|going|got) (?:worse|smaller|lower|weaker)"
_CHANGED = r"chang(?:e|es|ed|ing)|mov(?:e|es|ed|ing|ement|ements)|swing"
# "up" and "down" that say nothing about a change
_JUST_WORDS = r"(?:add|adds|added|adding|sum|end|ended|make|made|set|follow|round|catch|look|looked|sign|signed) (?:it |this |them )?up|up (?:to|until)|break\b[^,]*?\bdown|(?:broken|drill|note|jot|write|put) (?:it |this |them )?down"
_TREND = r"trends?|trending|over time|develop(?:s|ed|ing|ment)?|progress(?:ed|ing|ion)?|evol(?:ve|ves|ved|ving|ution)|timeline|trajectory|history|curve|over the (?:months|weeks|years|quarters)|ups and downs"
_EXCEPT = r"everything (?:but|except)|all (?:but|except)|anything but|except(?:ing)?(?: for)?|excluding|exclude|excl|without|apart from|aside from|other than|but not|not (?:including|counting|in|at|from|for)|not|minus|leaving (?:out|aside)|leave out|ignor(?:e|ing)|outside(?: of)?|omit(?:ting)?|barring|bar|non|ex|after|besides|every(?:one|body|where|thing)(?: \w+)? but|(?:all|every)(?: <c\d+s?>)? but"
_LEFT_OUT = r"excluded|left out|taken out|removed|not included|aside|omitted"
_TOGETHER = r"together|between them|combined|added up|jointly|as one|summed"
_SHARE = r"what (?:share|percentage|proportion|percent|part|fraction)|how much of (?:our|the|all)|(?:share|percentage|proportion|percent|fraction) of (?:our|the|all|total|sales|turnover|revenue|spend|costs?|overheads?)"
_LIMITS = [("gte", r"at least|no less than|not less than|a minimum of|minimum(?: of)?|from", r"or (?:more|over|above|higher|bigger|up)|and (?:over|above|more|up|upwards)|plus|upwards|\+"),
           ("lte", r"at most|no more than|not more than|up to|a maximum of|maximum(?: of)?|max", r"or (?:less|under|below|fewer|lower|smaller)|and (?:under|below|less)"),
           ("gt", r"over|above|more than|greater than|bigger than|larger than|higher than|exceeding|exceeds?|in excess of|upwards of|north of|beyond", r"(?!)"),
           ("lt", r"under|below|less than|fewer than|smaller than|lower than|cheaper than", r"(?!)")]
_DENIED = ("not", "never", "without", "except", "excluding", "nobody", "nothing", "none")        # "have not ordered since June": no plan can say this
# small talk and words of asking: they never change what is calculated
_TALK = frozenset("""able about across actually add added again ago ahead all along already also altogether always amount amounts analyse analysis answer anybody anyone anything approximately against are around ask asked associated distinct unique net asking
as available away back bar based basically because become been before being between bring bringing brings brought bit both break breakdown broken chance business busy busier calculate came can chart charts check cheers clear come comes coming comparable compare compared compares comparing comparison
company considered consider contributed contribute count create curious current currently data dataset dated dear decent derived differ differs differences entry entries equal detail details diagram did different difference display distribution divided do doing done down draw drawn each easy either else end ending even ever every everybody everyone everything exactly expensive
fair far fast feel few figure figures fill final finally find fine firm fork first follow following follows gave general generally generate generated get gets getting give given gives glance go goes going gone good got grand graph graphs great group grouped guess guys had hand
handle handled handles happen happened happening happens has have having hello help here hey hi highlight how however idea if imagine in including individual info information instead interested into involving it its itself just keep kind know known last let level like
line list listed listing little ll look looked looking looks lot lots manage managed many matter maybe me mean meaning means might mind mix more much must my name named names near need needed needs nice now number numbers of off office ok okay on once one ones
only order ordered or other others our out over overall overview own part particular per percent percentage percentages perform performance performances performed performing perhaps period pick picture pie piece placed please pls plz thx plot plotted priced point pound pounds sterling possible possibly present presented pretty previous probably prepare produce processed proportion provide provided pull put putting
question quick quickly quite ran range rank ranked ranking rankings rather re real really record recorded records regarding regards relation relative report represent respect respectively rest result results right rough roughly run running said same saw say see seem seems seen send separate separated separately serve served set share shared shares shop show showing shown shows side
simple simply since single snapshot so some somebody someone something sort sorted sorts sound specifically split standing start starting stats statistic statistics status still stuff such sum team summarise summarised summary summed sure table tables take takes tally tell terms than thank thanks that the their them then there these they thing things think this those though through throughout time times to total totalled totals
towards turn try trying two type types under up us use used using usually normally various versus very via view visual volume vs want wanted wants was way we well went were what whatever when where whether which while who whole whose why will with within won wonder wondering wondered work worked working works would yes yet you your yours
ascending descending alphabetical league high low higher lower better worse fewer less stand stands stood fare fared faring serving after morning afternoon evening""".split()) | STOP | frozenset(MONTHS)

# ---------------------------------------------------------------- helpers
_C, _V, _M = r"<c(\d+)s?>", r"<v(\d+)>", r"<m(\d+)>"
_SKIP = r"(?:(?:the|our|your|my|all|of|different|distinct|unique|listed|various|individual|single|other|separate|these|those|a|an|<v\d+>|own|existing|and|&) )*"
_NUMBER_WORDS = {w: n for w, n in SMALL.items() if 0 < n <= 20} | {"twenty": 20}
_N = r"(\d{1,3}|" + "|".join(_NUMBER_WORDS) + ")"
_SPELL = "sales revenue turnover takings profit margin orders units quantity average overheads expenses expenditure customer customers client clients branch branches product products category categories person people quarter quarterly monthly weekly compared previous beginning excluding except without".split()
_SPELL += [m for m in MONTHS if len(m) > 4]
# "sales nov", "in march": a month without its capital letter; "may" and "march" alone stay verbs
_SMALL_MONTH = re.compile(r"\b(?:jan|feb|apr|jun|jul|aug|sept?|oct|nov|dec)\b|(?<=\bin )(?:march|may)\b|(?<=\bfor )(?:march|may)\b|(?<=\blast )(?:march|may)\b|(?<=\bsince )(?:march|may)\b|(?<=\bof )(?:march|may)\b")


def clean(question: str) -> str:
    """Straight quotation marks, "what's" and "whats" -> "what is", "Aisha's" -> "Aisha", one blank between words."""
    s = unicodedata.normalize("NFKC", question).translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: "-", 0x3C: None, 0x3E: None})
    s = re.sub(r"\bturn(?:ed|ing|s)? over\b", "take", s, flags=re.I)
    s = re.sub(r"\b(what|who|how|where|when|that|it|there)(?:'s|'re|(?<=what)s|(?<=who)s|(?<=how)s)\b", r"\1 is", s, flags=re.I)
    s = re.sub(r"\b(?:i am not|i'm not|not) sure\b|\b(?:if|or|why) not\b|\b(?:is|are|do|does|did|was|were|have|has|can|could|would)n't (?:it|we|they|you)\b", " ", _SMALL_MONTH.sub(lambda m: m.group().capitalize(), s), flags=re.I)
    s = re.sub(r"(\w)'s\b|(?<=s)'(?= |$)", r"\1", re.sub(r"n't\b", " not", s))
    s = re.sub(r"\b(I|we|you|they)'(?:d|ll|m|re|ve)\b", r"\1", s, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"[?!\"()\[\]…]+|\.(?=\s|$)|:(?=\s|$)", " ", s)).strip()


def _one(word: str) -> str:
    """The same word in the singular: gloves -> glove, boxes -> box, utilities -> utility."""
    w = word.lower()
    if len(w) < 4 or w.endswith(("ss", "us", "is")):
        return w
    return w[:-3] + "y" if w.endswith("ies") else w[:-2] if re.search(r"(?:x|ch|sh|ss)es$", w) else w[:-1] if w.endswith("s") else w


def _tokens(text: str) -> list[tuple[str, int, int]]:
    """Words in the singular and without accents, with their places."""
    text = "".join(unicodedata.normalize("NFD", c)[0] for c in text)
    return [("and" if m.group() == "&" else _one(m.group()), m.start(), m.end()) for m in re.finditer(r"<[^>]*>|&|\w+(?:'\w+)?", text)]


def _name_tokens(value) -> list[str]:
    """The words of a name in the data, without "Ltd" and without the size: "Floor polish 20 L" -> floor, polish."""
    words = [w for w, _, _ in _tokens(clean(str(value))) if w not in ("ltd", "limited", "plc", "llp", "the")]
    size = next((i for i, w in enumerate(words) if i and re.search(r"\d", w)), len(words))
    return words[:size]


def _known_words(found: dict[str, str]) -> set[str]:
    """Words of the rules themselves: a name in the data is not recognised by such a word alone ("costs" is not yet "Staff costs")."""
    lists = [*(p for key, p in _NOUNS.items() if key in found), *(p for key, p in _FIGURES if key not in ("cost", "spend") or key in found), _VERBS, _MOST, _LEAST, _GREW, _FELL, _CHANGED, _TREND]
    return {_one(w) for p in lists for w in re.findall(r"[a-z]{3,}", re.sub(r"\(\?:?|<.*?>", " ", p))} | {_one(w) for words in _UNIT_WORDS.values() for w in words.split()} | _TALK


# ---------------------------------------------------------------- reading
class _Question:
    """One question, read for one table."""

    def __init__(self, question: str, item: dict, tables: Tables, today: date, fiscal: int):
        self.item, self.tables, self.today, self.fiscal = item, tables, today, fiscal
        self.columns, self.roles = item["columns"], roles.of(item["columns"], item["name"])
        self.texts = [c["name"] for c in self.columns if c["kind"] == "text"]
        self.numbers = [c["name"] for c in self.columns if c["kind"] == "number"]
        self.ids = [m["id"] for m in item["metrics"]]
        self.dates = date_column(item)
        self.plan = {"set_id": item["id"], "metrics": [], "by": [], "filters": [], "period": None, "compare": "", "order": "desc", "top": 0, "chart": "auto"}
        self.values: list[tuple[str, list]] = []        # <v0>: (column, the values that are meant)
        self.figures: list[str] = []                    # <m0>: id of the figure
        self.said: list[str] = []                       # the words behind <m0>
        self.points = 0.0                               # how much of the question this table knows
        self.known = _known_words(self.roles)
        self.s = self._spelled(clean(question))
        self._limits()
        self._time()
        self._names()
        self.s = re.sub(r"(<[^>]*>)|([^<>]+)", lambda m: m[1] or m[2].lower(), self.s)
        self._nouns()
        self._figures()
        self._sentence()

    def _put(self, start: int, end: int, tag: str) -> None:
        self.s = f"{self.s[:start]} {tag} {self.s[end:]}"
        self._tidy()

    def _tidy(self) -> None:
        self.s = re.sub(r"\s+", " ", f" {self.s} ")

    def _spelled(self, s: str) -> str:
        """Repairs a typing mistake in a word that matters: Dunmeer, custmer, Novemeber."""
        names = {t for c in self.texts if c != self.roles.get("order") for v in self.tables.values(self.item, c)[:400] for t in _name_tokens(v) if len(t) > 4}
        targets = [*_SPELL, *sorted(names)]

        def repaired(m: re.Match) -> str:
            word = m.group().lower()
            if _one(word) in self.known or word in self.known or _one(word) in names or word in targets:
                return m.group()
            near = [(max(SequenceMatcher(None, w, t).ratio() for w in (word, _one(word))), t) for t in targets if t[0] == word[0] and abs(len(t) - len(word)) < 3]
            best = max(near, default=(0, ""))
            return best[1] if best[0] >= .85 or best[0] >= .75 and sorted(best[1]) == sorted(word) else m.group()
        return re.sub(r"\b[A-Za-z]{5,}\b", repaired, s)

    # -- numbers and time ----------------------------------------------------------------------------
    def _limits(self) -> None:
        """"over £500", "at least 10 units", "£1,000 or more", "between £100 and £200". Only for single rows: "customers who spent over £5,000" and "which reps
        are below £50,000" are limits for a sum, which a plan cannot hold, so the number stays in the list of unused words."""
        self.s = re.sub(r"\bquid\b", "pounds", re.sub(rf"\b({_N[1:-1]}|an?) grand\b(?! total)", r"\1 thousand pounds", self.s, flags=re.I), flags=re.I)
        for words, n, _ in number_words(self.s):            # "fifty pounds", "a hundred units"
            self.s = re.sub(rf"\b{re.escape(words)} (?=(pounds|units|pieces|boxes|packs|cases)\b)", f"{n} ", self.s, flags=re.I)
        number = r"(?P<sign{0}>[£$€])? ?(?P<n{0}>\d[\d,]*(?:\.\d+)?)(?: ?(?P<k{0}>k|thousand|grand|m|million)\b)?"
        after = r"(?: (?P<unit>pounds|units?|pieces|boxes|packs|cases)\b)?(?! ?(?:%|percent|per cent|\d|days?|weeks?|months?|years?|hours?|orders|customers|clients|products|branches|people|reps|times|pack|oz|l\b|sheets|reams|box\b|roll\b))"

        def amount(m: re.Match, i: str = "") -> float:
            n = float(m[f"n{i}"].replace(",", "")) * {"k": 1000, "thousand": 1000, "grand": 1000, "m": 10 ** 6, "million": 10 ** 6}.get((m[f"k{i}"] or "").lower(), 1)
            return int(n) if n == int(n) else n
        found = []
        if m := re.search(rf"\b(?:between|from) {number.format('1')} (?:and|to) {number.format('2')}{after}(?! (?:{MONTH}|of)\b)", self.s, re.I):
            if m["sign1"] or m["sign2"] or m["unit"] or amount(m, "2") > 31 and not re.search(r"\b20\d\d$", m.group()):
                found = [(m, [("gte", amount(m, "1")), ("lte", amount(m, "2"))])]
        for op, before, behind in _LIMITS if not found else []:
            m = re.search(rf"(?:(?<!\w)(?:{before})) {number.format('')}{after}|{number.format('9')}(?: (?P<unit9>pounds|units?|pieces|boxes|packs|cases))? ?(?:{behind})(?!\w)(?: (?P<unit8>pounds|units?|pieces|boxes|packs|cases)\b)?", self.s, re.I)
            if m and (m["n"] or m["n9"]) and not (op == "gte" and m.group().lower().startswith("from") and not m["sign"]):
                found.append((m, [(op, amount(m, "" if m["n"] else "9"))]))
        for m, limits in found[:1]:
            g, before = m.groupdict(), self.s[:m.start()].lower()
            if re.search(rf"\b(?:who|that|which|whose|what|with|any)\b(?:(?!\b(?:{_ORDER}|sale)s?\b)[^,])*\b(?:spen[dt]|spending|bought|buy|sold|sell|sales|turnover|revenue|profits?|margins?|made|took|totals?|worth|is|are|was|were|came|did|do|has|have|had|reached|hit)\b[^,]*$", before) and not re.search(rf"\b{_ORDER}s?\b(?:(?!\b(?:{_NOUNS['customer']}|{_NOUNS['person']}|branch(?:es)?|products?)\b)[^,])*$", before):
                continue
            start = m.start()
            if left_out := re.search(rf"\b(?:{_EXCEPT}) (?:the |any |all |our )*(?:small |big |large )?(?:{_ORDER}s?|sales|those|anything)? ?$", before):        # "not counting orders under £50"
                limits, start = [({"gt": "lte", "gte": "lt", "lt": "gte", "lte": "gt"}[op], value) for op, value in limits], left_out.start()
            unit = (g.get("unit") or g.get("unit9") or g.get("unit8") or "").lower()
            money = unit == "pounds" or any(g.get(k) for k in ("sign", "sign1", "sign2", "sign9"))
            units = not money and (bool(unit) or bool(re.search(r"\b(?:units|quantit\w+|qty|pieces|boxes)\b[^,]{0,20}$", before)))
            column = self.roles.get("units") if units else self.roles.get("price") if re.search(r"\b(?:priced?|prices)\b[^,]{0,12}$", before) else self.roles.get("sales") or self.roles.get("spend") or next(iter(self.numbers), None)
            if column:
                self.plan["filters"] += [{"column": column, "op": op, "value": [value]} for op, value in limits]
                self._put(start, m.end(), "<limit>")
                self.points += 1

    def _time(self) -> None:
        kind = words = ""
        self.s = re.sub(r"\b(was|were|is|are|been|paid|came|ran|running|arriv\w+|deliver\w+) late\b", r"\1 late-", self.s)       # "were late last month" is not the end of last month
        if self.dates:
            self.s = re.sub(r"\band (?=the (?:day|week|month|quarter|year|one) before\b)", "compared with ", self.s)           # "last month and the month before"
            kind, words = periods.compare_in(self.s)
            if kind:
                self.s = self.s.replace(words, " <compare> ", 1)
            found = periods_en.find(self.s, self.today, self.fiscal)
            if found and not kind and found.get("several") and re.search(r"\b(?:vs?|versus|with|against|compared)\b", found["words"], re.I):          # "this year vs last year", "October versus November"
                last = periods.add_months(date.fromisoformat(found["end"]), -{"year": 12, "quarter": 3, "month": 1}[found["several"]]).isoformat()
                kind, found = "prev_year" if found["several"] == "year" else "previous", {"start": last, "end": found["end"], "words": found["words"]}
            # "Q3 against Q2", "November versus November last year": of two periods the second one is the one to compare with
            for m in re.finditer(r"\b(?:vs?|versus|against|compared? (?:to|with)|next to|alongside|or|and|than|with)\b", self.s, re.I) if found and not kind else []:
                first, second = (periods_en.find(x, self.today, self.fiscal) for x in (self.s[:m.start()], self.s[m.end():]))
                if first and second:
                    if first["start"] < second["start"] and m.group().lower() not in ("and", "or"):         # "Q1 against Q2" is the same comparison
                        first, second = second, first
                    span = {k: second[k] for k in ("start", "end")}
                    kind = next((k for k in ("prev_year", "previous") if periods.shifted(first, k) == span), "")
                    if kind:
                        found = first
                        self.s = self.s[:m.start()] + " <compare> " + self.s[m.end():]
                        for words_ in (first["words"], second["words"]):
                            self.s = self.s.replace(words_, " <period> " if words_ == first["words"] else " ", 1)
                        found = {**first, "words": ""}
                        break
            if found and not kind and (m := re.search(rf"\b(?:(?:than|vs|versus|against|compared? (?:to|with)|(?:up|down) on|(?:up|down|risen|fallen|grown|dropped|changed|increased) since) (?:(?:they|we|it|he|she) (?:did|was|were|had|spent|sold|bought|made) )?(?:in |for |the |during )*{re.escape(found['words'])}|{re.escape(found['words'])} (?:against|vs|versus|compared? (?:to|with)|and) (?:this|the current) one\b)", self.s, re.I)):
                kind, main = self._later(found)         # "busier than last December", "last financial year against this one": the earlier period is what to compare with
                if kind:
                    way = re.match(r"(?:up|down|risen|fallen|grown|dropped|increased)\b|", m.group(), re.I).group()
                    self.s, found = f"{self.s[:m.start()]} {way} <compare> {self.s[m.end():]}", main
            if found and not kind and (m := re.search(rf"{re.escape(found['words'])} (?:than|against|vs?|versus|compared? (?:to|with)) (?:the )?(?:last|previous)(?: one)?(?= *(?:$|,|by\b))", self.s, re.I)):         # "this financial year against last"
                kind = "prev_year" if "year" in found["words"] else "previous"
                self.s = f"{self.s[:m.start()]}{found['words']} <compare> {self.s[m.end():]}"
            if found and found["words"]:
                self.s = re.sub(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day,? *(?=<period>)", "", self.s.replace(found["words"], " <period> ", 1), flags=re.I)
                self._tidy()
                self.s = re.sub(r"<period> to date\b|\bto date <period>", "<period>", self.s, flags=re.I)
            self.plan["compare"], self.plan["period"] = kind, found
        self.unit = next((u for u in ("week", "quarter") if kind == "previous" and re.search(rf"\b{u}", words)), "month")
        self._tidy()

    def _later(self, earlier: dict) -> tuple[str, dict | None]:
        """The period that is compared with an earlier one: the last or this month, quarter or year, or the same months one year later."""
        span = {k: earlier[k] for k in ("start", "end")}
        year = {k: date.fromisoformat(v).replace(year=int(v[:4]) + 1).isoformat() for k, v in span.items() if not v.endswith("02-29")}
        for main in [*(periods_en.find(x, self.today, self.fiscal) for x in ("last month", "this month", "last quarter", "this quarter", "this year", "this financial year")), year]:
            for kind in ("prev_year", "previous"):
                if len(main) > 1 and main["start"] <= self.today.isoformat() and periods.shifted(main, kind) == span:
                    return kind, {**main, "words": ""}
        return "", None

    # -- names that stand in the data ----------------------------------------------------------------
    def _names(self) -> None:
        """"Fennick & Pask", "the gloves", "Aisha", "hotels": the longest expression first; it may be a part of the name. A part that fits several names of
        one column means all of them. The whole name beats the beginning of one, and that beats a word in the middle."""
        index = [(c, v, t) for c in self.texts if c != self.roles.get("order") for v in self.tables.values(self.item, c) if (t := _name_tokens(v))]
        if (order := self.roles.get("order")) and (m := re.search(r"\b(?:order )?([A-Za-z]{1,4}-?\d{3,})\b", self.s)):
            _, rows = self.tables.run(f"SELECT DISTINCT {q(order)} FROM {q(self.item['name'])} WHERE {q(order)} = {literal(m[1].upper())}")
            if rows:
                self._name(m.start(), m.end(), order, [rows[0][0]])
        for size in range(6, 0, -1):
            at = 0
            while True:
                words = _tokens(self.s)
                if at + size > len(words):
                    break
                run = [w for w, _, _ in words[at:at + size]]
                hit = self._fits(run, index) if not any(w[0] == "<" for w in run) and run[0] != "and" and run[-1] != "and" and "," not in self.s[words[at][1]:words[at + size - 1][2]] else None
                if hit:
                    self._name(words[at][1], words[at + size - 1][2], *hit)
                at += 1

    def _name(self, start: int, end: int, column: str, values: list) -> None:
        self.values.append((column, values))
        self._put(start, end, f"<v{len(self.values) - 1}>")
        self.points += 2

    def _fits(self, run: list[str], index: list) -> tuple[str, list] | None:
        alone = len(run) == 1 and run[0] in self.known
        short = len(run) == 1 and len(run[0]) < 4
        best: dict[tuple, list] = {}
        for column, value, name in index:
            at = next((i for i in range(len(name) - len(run) + 1) if name[i:i + len(run)] == run), -1)
            if at < 0 or alone and len(name) > 1 or short and column != self.roles.get("person"):
                continue
            whole, compound = name == run, "and" in name        # "gloves" is rather Nitrile gloves than the group Gloves & aprons
            best.setdefault((3 if whole else 0 if compound and column == self.roles.get("group") else 2 if not at else 1, column), []).append(value)
        if not best:
            return None
        level, column = max(best, key=lambda k: k[0])
        if level in (1, 2):
            return column, [v for c, v, name in index if c == column and any(name[i:i + len(run)] == run for i in range(len(name)))]
        return column, best[level, column]

    # -- columns and figures -------------------------------------------------------------------------
    def _swap(self, pattern: str, tag) -> bool:
        """Every place that fits becomes a tag; never a word that already is a part of one."""
        self.s, n = re.subn(rf"(?<![\w<'-])(?:{pattern})(?![\w>'])", lambda m: f" {tag(m) if callable(tag) else tag} ", self.s)
        self._tidy()
        return bool(n)

    def _nouns(self) -> None:
        where = {name: i for i, name in enumerate(c["name"] for c in self.columns)}
        product, customer, person = (self.roles.get(k) for k in ("product", "customer", "person"))
        if product:
            self._swap(r"(?:best|top|biggest)[ -]?sellers?", f"best <c{where[product]}s> sold")
            self._swap(r"(?:worst|slow(?:est)?)[ -]?(?:sellers?|movers?)", f"worst <c{where[product]}s> sold")
        self._swap(r"(best|top|worst|fastest|slowest|slow)-(selling|moving)", lambda m: f"{m[1]} sold")
        for c in sorted(self.texts, key=len, reverse=True):
            plain = re.escape(re.sub(r"\s*\b(?:no|number|id)\.?$", "", c.lower()) or c.lower())
            if c != self.roles.get("order"):
                self.points += 1.5 * self._swap(rf"{plain}(?P<s>s|es)?", lambda m, c=c: f"<c{where[c]}{'s' if m['s'] else ''}>")
        for key, words in _NOUNS.items():
            if key in self.roles:
                n = where[self.roles[key]]
                self.points += self._swap(words, lambda m, n=n: f"<c{n}{'' if _one(m.group().strip()) == m.group().strip() else 's'}>")
        if "expense" in self.roles and not re.search(_C, self.s):          # "our three biggest costs"
            self._swap(rf"(?P<a>which|what|{_MOST}|{_LEAST}) (?:(?P<n>{_N[1:-1]}) )?(?:expenses?|costs?|overheads?|outgoings?|bills?)", lambda m: f"{m['a']} {m['n'] or ''} <c{where[self.roles['expense']]}s>")
            self.points += re.search(_C, self.s) is not None
        self._swap(r"(?P<a>(?:did|does|do|has|have|had|which|that|who) (?:the |our )?(?:<[vc]\d+s?>|they|he|she)(?: \w+)?) order(?:ed|ing|s)?", lambda m: f"{m['a']} bought")          # here "order" is a verb
        self._swap(r"(?P<a><c\d+s?>) (?:who|that|which)", lambda m: m["a"])            # "customers who bought": says nothing of its own
        # who, what and where stand for a column as well
        if re.search(rf"\bwho\b.*\bby {_C}", self.s):
            self._swap("who", "")
        if customer and re.search(r"\bwho\b(?! (?:is|are|was|were) (?:our |the |my )?[^,]*<c)", self.s) and re.search(r"\bwho\b[^,]*\b(?:buy|buys|bought|buying|spend|spends|spent|spending|ordered|purchased|purchases)\b|\bwho orders\b", self.s):
            self._swap("who", f"which <c{where[customer]}>")
        elif person and not re.search(rf"\bwho (?:is|are|was|were)\b.*{_C}", self.s):
            self._swap(r"who|whose(?! <c)", f"which <c{where[person]}>")
        thing = product or self.roles.get("group") or self.roles.get("expense")
        if thing and not re.search(rf"<c{where[thing]}s?>", self.s):
            if product:
                self._swap(r"what(?= (?:else )?(?:sold|sells|is selling|are we selling|do we sell|did we sell|have we sold|(?:did|does|do|has|have|is|are) (?:the |our )?(?:<v\d+>|they|he|she|<c\d+s?>)(?: \w+)? (?:buy|bought|buying|order|ordered|ordering|purchase|purchased|get|sell|sold|take)\b))", f"which <c{where[product]}s>")
            else:
                self._swap(r"what(?= (?:do|did|are|have|has|is|does) [^,]*\b(?:spend|spent|spending|pay|paid|money)\b[^,]*\bon\b ?(?:$|,|<period>|<compare>|in\b|at\b|for\b))|where(?= [^,]*\bmoney\b)", f"which <c{where[thing]}s>")
        if "branch" in self.roles:
            self._swap(r"where(?= (?:do|did|are|is|have|has)\b)", f"which <c{where[self.roles['branch']]}>")
        if self.dates:
            for unit, words in _UNIT_WORDS.items():
                noun, often, many = words.split()[:3] if unit != "year" else ("year", "(?:yearly|annual|annually)", "years")
                self._swap(rf"(?:on )?an? {often} basis|{often}|{noun}[ -](?:by|on|to|after)[ -]{noun}|(?:by|per|each|every|for each|for every|in each|an?|by calendar) (?:calendar )?{noun}(?! ago)|by {many}|(?:compare|across|over|into) (?:the )?{many}", f"<{unit}>")
                self._swap(rf"(?P<a><c\d+s?>(?: and|,|/|, and)) {noun}s?", lambda m, unit=unit: f"{m['a']} <{unit}>")
                self._swap(rf"(?P<a>which|what|(?:{_MOST}|{_LEAST})(?: sales| trading| (?:{_N[1:-1]}))?)(?: (?:single|calendar|financial))? {noun}s?", lambda m, unit=unit: f"{m['a']} <{unit}>")
            self._swap(r"when(?= (?:did|do|was|were|is|are)\b)", "which <month>")
            if re.search(r"<(?:day|week|month|quarter|year)>", self.s):
                self.points += .5

    def _resolve(self, key: str) -> str | None:
        r = self.roles
        key = "orders" if key == "bare_orders" else key
        wanted = {"units_per_order": [f"avg:{r.get('units')}"], "order_value": ["own:order_value", f"avg:{r.get('sales')}"], "average_price": ["own:average_price", f"avg:{r.get('price')}"], "gross_profit": ["own:gross_profit", f"sum:{r.get('profit')}"],
                  "orders": [f"distinct:{r.get('order')}", *(["count"] if "sales" in r else [])], "units": [f"sum:{r.get('units')}"], "cost": [f"sum:{r.get('cost')}"], "sales": [f"sum:{r.get('sales')}"], "spend": [f"sum:{r.get('spend')}"]}.get(key, [f"own:{key}"])
        return next((i for i in wanted if i in self.ids), None)

    def _figures(self) -> None:
        def tag(key: str, weight: float = 1.5):
            def put(m: re.Match) -> str:
                self.figures.append(key)
                self.said.append(m.group().strip())
                self.points += weight
                return f"{m.groupdict().get('keep') or ''} <m{len(self.figures) - 1}>"
            return put
        for m in self.item["metrics"]:          # the company's own calculations, by their names
            if m.get("name"):
                self._swap(re.escape(m["name"].lower()), tag(m["id"]))
        plain = {c: re.sub(r"\s*\(.*\)$", "", c.lower()) for c in sorted(self.numbers, key=len, reverse=True)}
        for c, name in plain.items():           # columns with a role have better words below; any other one is asked for by its name, or by a word that only it has
            if roles.role(c, "number") in ("", "aside", "share", *(() if "own:average_price" in self.ids else ("price",))):
                single = [w for w in re.findall(r"[a-z]{5,}", name) if w not in self.known and sum(w in n for n in plain.values()) == 1]
                name = "(?:" + "|".join([re.escape(name), *single]) + ")"
                self._swap(rf"{_TYPICAL} {name}s?", tag(f"avg:{c}"))
                self._swap(rf"(?:total )?{name}s?", tag(f"sum:{c}" if f"sum:{c}" in self.ids else f"avg:{c}"))
        names = [c["name"] for c in self.columns]
        for c in self.texts:                    # "how many customers", "the number of different products"
            self._swap(rf"(?:how many|(?:the )?(?:total )?number of|(?:the )?count of) (?:different |distinct |unique |separate |individual |active |of |our |the |<v\d+> )*<c{names.index(c)}s?>(?: are there| do we have| did we have| have we got)?|<c{names.index(c)}s?> (?:numbers?|counts?)", tag(f"distinct:{c}"))
        self._swap(r"as an? (?:percentage|share|proportion|percent|%)(?: of (?:sales|revenue|turnover|takings))?", "<rate>")
        customer = names.index(self.roles["customer"]) if "customer" in self.roles else 999
        self.bare: set[int] = set()              # "orders" without "number of": in "the value of our orders" the value is asked for
        for key, words in _FIGURES:
            if found := self._resolve(key):
                before = len(self.figures)
                self._swap(words.replace("<C>", f"<c{customer}s?>"), tag(found, .8 if key == "cost" else 1.5))
                self.bare |= set(range(before, len(self.figures))) if key == "bare_orders" else set()
        if self.bare:           # "Of our orders over £1,000, how many were Callum's?"
            self.bare |= {i for i, words in enumerate(self.said) if words == "how many"}
        self._swap(r"(?:an? |each )?(?:box|pack|case|roll|bottle)(?:es|s)? of(?= <v)", "")           # "a box of gloves"
        if "sales" in self.roles:
            self._swap(_VERBS, "<sold>")
        self.verb = "sales" in self.roles and " <sold> " in self.s
        self.points += .5 * self.verb

    # -- the sentence ----------------------------------------------------------------------------------
    def _sentence(self) -> None:
        plan = self.plan
        self._exceptions()
        ranked = self._ranking()
        s = self.s
        rises, falls = (bool(re.search(rf"\b(?:{p})\b", re.sub(rf"\b(?:{_JUST_WORDS})\b", "", s))) for p in (_GREW, _FELL))
        changed = rises or falls or bool(re.search(rf"\b(?:{_CHANGED})\b", s))
        self._splits(ranked, changed)
        self._measures(ranked)
        by, trend = plan["by"], re.search(rf"\b(?:{_TREND})\b", s)
        over = changed and re.search(r"\bhow\b(?! (?:much|many))", s) and plan["period"] and grain_for(plan["period"]) != "day"
        if self.dates and (trend or over) and not any(b["grain"] for b in by) and len(by) < 2:
            by.insert(0, {"column": self.dates, "grain": grain_for(plan["period"])})
        timed = any(b["grain"] for b in by)
        if self.dates and changed and not timed and not plan["compare"]:
            plan["compare"] = "previous"        # "falling" only makes sense against something: the period before
        if plan["compare"] and not plan["period"]:
            this = self.today.replace(day=1)
            start = periods.add_months(this, -1)
            if timed:           # a line needs more than one point: this business year up to the last full month
                start = date(periods.fiscal_year(start, self.fiscal), self.fiscal, 1)
            plan["period"] = {**periods_en.find(f"last {self.unit}", self.today, self.fiscal), "words": ""} if self.unit != "month" and not timed else {"start": start.isoformat(), "end": this.isoformat(), "words": ""}
        if plan["compare"] and by and not timed and not (rises and falls):
            if rises or re.search(r"\b(?:more|better|higher)\b", s) and not ranked:
                plan["order"] = "up"
            elif falls or re.search(r"\b(?:less|fewer|worse|lower)\b", s):
                plan["order"] = "down"
        if plan["period"] and plan["period"].get("several") and len(by) < 2 and not timed:
            by.insert(0, {"column": self.dates, "grain": plan["period"]["several"]})        # "2025 and 2026", "October and November"
        if any(b["grain"] for b in by) and not plan["top"]:
            plan["order"] = "group"

    def _exceptions(self) -> None:
        """Which names are wanted and which are left out: "without Dunmere and Wexcliffe", "everything but gloves", "with Marrowby left out"."""
        listed = r"<v\d+>(?:(?: ?,| and| or| &| nor)+ (?:the |our )?<v\d+>)*"
        out: set[int] = set()
        for m in [*re.finditer(rf"\b(?:{_EXCEPT}) (?:the |our |any |for |all )*({listed})", self.s), *re.finditer(rf"({listed}) (?:<c\d+s?> )?(?:{_LEFT_OUT})\b", self.s)]:
            out |= {int(n) for n in re.findall(_V, m[1])}
            self.s = self.s.replace(m.group(), f" {m[1]} ", 1)
        self._tidy()
        self.mentioned: dict[str, int] = {}
        for i, (column, values) in enumerate(self.values):
            op = "not" if i in out else "is"
            same = next((f for f in self.plan["filters"] if f["column"] == column and f["op"] == op), None)
            if same:
                same["value"] += [v for v in values if v not in same["value"]]
            else:
                self.plan["filters"].append({"column": column, "op": op, "value": list(values)})
            if op == "is":
                self.mentioned[column] = self.mentioned.get(column, 0) + 1

    def _ranking(self) -> bool:
        for pattern in (rf"\b(?:{_MOST}|{_LEAST})(?: <sold>)? {_N}\b(?! percent)", rf"\b(?:first|last) {_N}\b(?! <(?:day|week|month|quarter|year)>)", rf"\b{_N} (?:of )?(?:the |our |my )?(?:{_MOST}|{_LEAST}|<sold>)\b", rf"\b{_N} {_SKIP}{_C}"):
            if m := re.search(pattern, self.s):
                top, column = min(100, int(m[1]) if m[1].isdigit() else _NUMBER_WORDS[m[1]]), re.search(_C, m.group())
                if column and top == len(self.tables.values(self.item, self.columns[int(column[1])]["name"])):         # "rent for the three branches" is for all of them
                    alone = re.sub(rf"(?<= )((?:for|at|in|of|from) (?:the |all |our )*){m[1]} {column.group()}", r"\1", self.s)
                    self.s = self.s[:m.start(1)] + self.s[m.end(1) + 1:] if alone == self.s or re.search(rf"\b(?:which|compar|each|rank|split|{_MOST}|{_LEAST})", self.s) else alone
                else:
                    self.plan["top"] = top
                    self.s = self.s[:m.start(1)] + "<n>" + self.s[m.end(1):]
                break
        asc, desc = re.search(rf"\b(?:{_LEAST})\b|\blow(?=[ -]<m)|\blow(?:est)? to high|\bascending\b|\bsmall(?:est)? to (?:big|large)", self.s), re.search(rf"\b(?:{_MOST})\b|\bhigh(?:est)? to low|\bdescending\b", self.s)
        if asc and (not desc or asc.start() < desc.start()):
            self.plan["order"] = "asc"
        return bool(asc or desc or self.plan["top"] or re.search(r"\b(?:rank(?:ed|ing|ings)?|league table|sort(?:ed)?|in order|order(?:ed)? by)\b", self.s))

    def _splits(self, ranked: bool, changed: bool) -> None:
        """What to split by: "by <c2>", "per <c2>", "which <c2>", "top 5 <c2s>", "by <c2> and <c5>", "<c2> sales"."""
        s, by, names = self.s, self.plan["by"], [c["name"] for c in self.columns]
        marks = rf"(?:by|per|each|every|across|between|among|amongst|which|what|whose|compare|comparing|rank|ranking|ranked|list|listing|all|single|both|<n>|{_MOST}|{_LEAST}|for each|into)"
        open_, last_end = [], -9

        def add(column: str, grain: str) -> None:
            if len(by) < 2 and all(b["column"] != column for b in by):
                by.append({"column": column, "grain": grain})
        for m in re.finditer(r"<(?:c(\d+)(s?)|(day|week|month|quarter|year))>", s):
            lead = re.sub(rf"{_SKIP}$", "", s[:m.start()])
            joined = last_end > 0 and re.fullmatch(rf" ?(?:,|and|&|then|plus|x|by|per|and by|and per|, then|and then|, by)? ?{_SKIP}", s[last_end:m.start()])
            behind_name = re.search(r"<v(\d+)> $", s[:m.start()])
            if behind_name and m[1] and not m[2] and self.values[int(behind_name[1])][0] == names[int(m[1])]:            # "by the Wexcliffe branch"
                continue
            if m[3] or joined or re.search(rf"(?:^|[\s,]){marks}(?: <sold>| <m\d+>)? $", lead) or re.match(r" <m\d+>", s[m.end():]) and not behind_name and not re.search(rf"\b(?:{_TOGETHER})\b", s):
                add(names[int(m[1])] if m[1] else self.dates, m[3] or "")
                last_end = m.end()
            else:
                open_.append((names[int(m[1])], bool(m[2]), bool(behind_name)))
        for n in re.findall(rf"\b(?:each|every|every one|any) of (?:the |our )?{_V}|\b(?:by|per|which|each) {_V}", s):       # "each of the hotels"
            if len(self.values[int(n[0] or n[1])][1]) > 1:
                add(self.values[int(n[0] or n[1])][0], "")
        own = [f["column"] for f in self.plan["filters"] if f["op"] == "is"]
        asked = bool(re.match(r" (?:(?:so|and|ok|hi|hello|please),? )?(?:how|what|is|are|was|were|did|do|does|has|have)\b", s)) and not re.search(rf"\bhow (?:do|did|are|were|have|is|does) {_SKIP}{_C}", s)
        for column, several, behind_name in open_:            # not marked by a small word: "customers by number of orders"; "cleaning products" is no split
            if not by and column not in own and (several and not asked or ranked or changed) and not (behind_name and column == self.roles.get("product") and not ranked and not changed):
                add(column, "")
        wide = next((c for c, n in self.mentioned.items() if n > 1), None)
        rest_of = next((c for c in self.mentioned if re.search(rf"\b(?:other|remaining|rest of (?:the|our)) (?:\w+ )?<c{names.index(c)}s>", s)), None)
        if len(self.mentioned) == 1 and re.search(r"\b(?:vs|versus|against|compared? (?:to|with)|with|from) (?:all )?(?:the )?(?:rest|others|other two|other ones)\b", s):         # "Dunmere vs the rest"
            rest_of = next(iter(self.mentioned))
        if rest_of or re.search(_SHARE, s) and not by and len(self.mentioned) == 1:        # "What share of sales comes from Dunmere?", "against the other branches": all of them have to be seen
            column = rest_of or next(iter(self.mentioned))
            self.plan["filters"] = [f for f in self.plan["filters"] if f["column"] != column]
            add(column, "")
        elif wide and not re.search(rf"\b(?:{_TOGETHER})\b", s) and all(b["grain"] for b in by):           # "Ashcombe and Dunmere"
            add(wide, "")

    def _measures(self, ranked: bool) -> None:
        """The figure. "by profit" and "in terms of units" say it best, then any noun, then a verb such as "sold"."""
        s, found, names = self.s, self.figures, [c["name"] for c in self.columns]
        said = [int(n) for n in re.findall(_M, s)]
        led = [int(n) for n in re.findall(rf"\b(?:by|in terms of|on|based on|with the (?:{_MOST}|{_LEAST})|(?:{_MOST}|{_LEAST})) (?:the |their |total |number of |overall )*{_M}", s)]
        joined = re.search(r"<m\d+>(?: ?(?:,|and|&|plus|as well as|versus|vs|against)+ (?:and |the |our |total )*<m\d+>)+", s)
        sales = f"sum:{self.roles.get('sales')}"
        if joined:
            ids = [found[int(n)] for n in re.findall(_M, joined.group())][:3]
        else:
            first = [i for i in led if found[i] != sales and (ranked or i not in self.bare)][:1] if ranked or len(led) == 1 else []
            ids = [found[i] for i in [*first, *(i for i in said if found[i] != sales and i not in self.bare), *(i for i in said if i not in self.bare), *said][:1]]
        if ids and ids[0] != sales and not led and re.search(rf"<sold>(?: {_V})? (?:the )?(?:most|least|best)\b(?! (?:<m|by\b|in (?:terms|<m)))", s):        # "Who bought the most, and what was their margin?"
            ids = [sales, *ids][:3]
        if " <rate> " in s and ids[:1] == [self._resolve("gross_profit")]:              # "profit as a percentage of sales"
            ids = [self._resolve("gross_margin")]
        if ids[:1] == [self._resolve("orders")] and re.search(r"\baverage\b", s) and re.search(r"\b(?:how much|worth|value|size)\b|<sold>", s):          # "What are their orders worth on average?"
            ids = [self._resolve("order_value")]
        if not ids and re.search(r"\b(?:cheap(?:est|er)?|dearest|priciest|expensive)\b", s) and self._resolve("average_price") and {b["column"] for b in self.plan["by"]} <= {self.roles.get("product"), self.roles.get("group")}:
            ids = [self._resolve("average_price")]
        if (m := re.search(rf"\bper {_M}", s)) and int(m[1]) in self.bare and "sales" in self.roles and ids[:1] in ([sales], [found[int(m[1])]]):          # "Who spends the most per order?"
            ids = [self._resolve("order_value")]
        if ids == [self._resolve("order_value")] and not self.plan["by"] and (m := re.search(r"\b(?:biggest|largest|smallest) <m\d+>", s)) and "order" in self.roles:        # "our ten biggest orders": the orders themselves
            ids, self.plan["by"], self.plan["top"] = [sales], [{"column": self.roles["order"], "grain": ""}], self.plan["top"] or int(not re.search(rf"{_ORDER}s", self.said[said[0]]))
        # "Which reps have the most customers?"
        if not ids and (m := re.search(rf"\b(?:most|fewest|more|fewer|least) {_SKIP}<c(\d+)s>", s)) and self.plan["by"] and names[int(m[1])] != self.plan["by"][0]["column"]:
            ids = [f"distinct:{names[int(m[1])]}"]
            self.plan["by"] = [b for b in self.plan["by"] if b["column"] != names[int(m[1])]]
        self.assumed = not ids and not self.verb and not ("spend" in self.roles and self.roles.get("expense") in [*self.mentioned, *(b["column"] for b in self.plan["by"])])
        self.plan["metrics"] = list(dict.fromkeys(ids)) or [sales if self.verb else self.ids[0]]

    # -- what is left --------------------------------------------------------------------------------
    def left(self) -> list[str]:
        """Words that are neither understood nor small talk; words that stand together stay together ("sick leave")."""
        explained = [_TYPICAL] if self.plan["metrics"][0].startswith(("avg:", "own:average", "own:order", "own:sales_per", "own:gross_margin")) else []
        explained += ["big|large|small"] if self.plan["metrics"][0].startswith(("own:order", "avg:")) else []
        explained += ["small|smaller|tiny|big|bigger|large|larger|huge"] if " <limit> " in self.s else []
        pattern = "|".join([_MOST, _LEAST, _GREW, _FELL, _CHANGED, _TREND, _TOGETHER, *explained])
        rest = re.sub(rf"(?<![\w<])(?:{pattern})(?![\w>])", " , ", self.s)
        plan, quiet = self.plan, (f"sum:{self.roles.get('sales')}", self._resolve("orders"))
        out, run = [w for w, key in zip(self.said, self.figures) if w != "how many" and not re.match("ma[dk]|earn", w) and key not in plan["metrics"] and key not in quiet and self.roles.get("order") not in [b["column"] for b in plan["by"]]], []
        if self._resolve("units") in plan["metrics"] and re.search(r"\b(?:do we|we|we still) (?:still |currently )?have\b|\bhave we got\b", self.s):       # "How many hot cups do we have?" asks for the stock
            out.append("have")
        for word in [*re.findall(r"<[^>]*>|[£$€]?\d[\d,.]*\w*%?|[^\W\d_][\w'&-]*|[^\s\w]", rest), ","]:
            plain = word.strip("'-.,")
            if len(plain) > 1 and plain[0] != "<" and (plain[-1].isalnum() or plain[-1] == "%") and (plain in _DENIED or plain not in _TALK and _one(plain) not in _TALK):
                run.append(plain)
            elif run:
                out.append(" ".join(run))
                run = []
        return list(dict.fromkeys(out))


def _is_vocabulary(words: str) -> bool:
    """A word the rules know, which this table has nothing for: "sales" in a table of costs. The model is not asked about it."""
    return words in _DENIED or any(re.fullmatch(p, words) for p in [*_NOUNS.values(), *(p for _, p in _FIGURES)]) or not re.search(r"[a-z]", words)


def read(question: str, item: dict, tables: Tables, today: date, fiscal: int = 4) -> Reading:
    done = _Question(question, item, tables, today, fiscal)
    left = done.left()

    def remaining(_plan: dict, understood: list[str]) -> tuple[list[str], list[str]]:
        now = [w for w in left if w not in understood]
        return now, [w for w in now if not _is_vocabulary(w)]
    return Reading(done.plan, done.assumed, remaining)


def score(question: str, items: list[dict], tables: Tables) -> list[float]:
    """How well each table fits: what it knows of the question, less the words that it can do nothing with."""
    out, said = [], question.lower()
    for item in items:
        done, words = _Question(question, item, tables, date.today(), 4), tables.words(item["id"])
        name = {w for w, _, _ in _tokens(item["name"]) if len(w) > 3} & {w for w, _, _ in _tokens(clean(question))}
        out.append(done.points - 1.5 * len([w for w in done.left() if w not in words]) + len(name) + 3.5 * any(w in said for w in words))
    return out


def resembles(value: str, words: list[str]) -> bool:
    """Whether a name of the data shares the beginning of a word with the unknown words."""
    return bool({t[:4] for w in words for t, _, _ in _tokens(w) if len(t) > 3} & {t[:4] for t in _name_tokens(value) if len(t) > 3})
