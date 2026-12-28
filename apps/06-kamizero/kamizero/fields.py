"""Which piece of text is what? Rules only: the words next to a value, its place on the page, and whether the sums work out.

Every value keeps the place it was read from, how sure the letters are, and by what it is confirmed. A value is only called certain
(「確認いらず」) when something independent speaks for it: a check digit, a sum, the same amount printed twice, a vendor that is known.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from .ocr import Char
from .page import Page
from .words import Part, Piece, amounts, dates, kanji_amount, pieces, reg_numbers

TYPES = [("請求書", r"請求書|請求明細書|INVOICE"), ("納品書", r"納品書|納品伝票"), ("注文書", r"注文書|発注書|注文伝票|PURCHASE ORDER"), ("領収書", r"領収[書証]"), ("見積書", r"見積書")]
RATES = (10, 8)
CORP = r"株式会社|有限会社|合同会社|合資会社|合名会社|\(株\)|\(有\)|\(同\)|\(資\)|医療法人|社会福祉法人|(?:一般|公益)(?:社団|財団)法人|(?:NPO|特定非営利活動|学校|宗教|農事組合)法人|協同組合|企業組合"
TRADE = r"事務所|商店|工業所|製作所|工房|商会|運送|印刷|[堂屋店舎亭軒庵楼園館]$|食堂|弁当|ストア|スーパー|センター|薬局|石油|農園|牧場|デザイン|サービス|サポート|設計|電機|電気|工務店|クリーニング|カフェ|喫茶|キッチン|協会|[Ss]tudio|STUDIO|[Oo]ffice"
BANKS = r"銀行|信用金庫|信金|信用組合|信組|農業協同組合|労働金庫|労金|ゆうちょ"
ADDRESS = r"〒|[都道府県].{0,6}[市区町村郡]|丁目|番地|\d-\d{1,4}(?:-\d+)?(?:号|$)|ビル|\dF$|階$"
PHONE = r"TEL|FAX|Tel|電話|℡|(?<!\d)0\d{1,4}[-(]\d{1,4}[-)]\d{3,4}|@|https?:|www\."

TOTAL = [(12, r"差引(?:ご)?(?:請求|支払|お支払)(?:金)?額|今回(?:ご|御)?請求(?:金)?額|(?:差引)?お?支払(?:い)?(?:合計)?(?:金)?額|お?振込(?:み)?(?:金)?額|差引合計"), (10, r"(?:ご|御)請求(?:合計)?(?:金)?額|請求(?:合計)?金額|請求(?:総)?額|(?:ご|御)請求(?:合計|総計)|領収(?:金)?額|(?:ご|御)?(?:注文|発注|納品)(?:合計)?(?:金)?額"),
         (8, r"税込(?:合計|総額|金額|計)|合計(?:金額|額)?\(?税込(?:み)?\)?|総合計|総額|総計|合計金額|合計額|お会計|お買上(?:げ)?(?:合計|計)|金額\(?税込\)?"), (6, r"合計|(?<![小累])計$|^金$|^金額$")]
NOT_TOTAL = r"小計|税抜|対象|税額|消費税|点数|数量|前回|前月|繰越|累計|内訳|お預|お釣|預り|釣銭|平均|単価"
ADJUST = {"withheld": r"源泉", "carried": r"繰越|前(?:回|月)(?:ご)?(?:請求|残)", "paid": r"(?:ご)?入金|お支払済|前受", "offset": r"相殺|控除額|調整", "extra": r"立替|実費|印紙|預り金"}
DATE_GOOD = {"請求書": r"請求日|請求年月日|発行", "納品書": r"納品日|納入日|発行|出荷日", "注文書": r"注文日|発注日|発行", "領収書": r"領収日|発行|日付"}
DATE_ANY = r"発行日|発行年月日|作成日|日付|年月日|請求日|納品日|注文日|発注日|領収日|取引日|締(?:切)?日"
DATE_BAD = r"期限|期日|振込|支払|納期|期間|有効|まで|から|[~〜]|作業|対象|登録|入金|希望|予定|繰越|前回|検収"
DUE = r"(?:お|ご)?支払(?:い)?(?:期限|期日|日|予定日)|(?:お)?振込(?:み)?(?:期限|期日|日|予定日)|入金(?:期限|期日|予定日)|支払条件|期限日?|(?:お)?支払(?:い)?は|お支払日"
NUMBER = [(3, r"^注番|(?:ご|御)?請求(?:書)?(?:番号|No\.?|NO\.?|#|№)|(?:納品|注文|発注|領収|見積)(?:書|伝票|証)?(?:番号|No\.?|NO\.?|#)|(?:伝票|証|レシート|取引)(?:番号|No\.?|NO\.?|#)|INVOICE(?:No\.?|#)"), (2, r"(?:管理|整理|受注|書類|文書|発行|明細)(?:番号|No\.?|NO\.?)|番号"), (1, r"(?:^|[^A-Za-z])(?:No\.?|NO\.?|#)")]
NOT_NUMBER = r"登録番号|口座番号|電話番号|FAX番号|郵便番号|顧客|お客様|得意先|取引先|お問(?:い)?合|担当|レジ(?:No|NO|#|番)|店番|法人番号|注文(?:書)?番号|貴注番"

NAME_COL, QTY_COL, UNIT_COL, PRICE_COL, AMOUNT_COL, RATE_COL, DATE_COL, CODE_COL, OTHER_COL = "name", "qty", "unit", "price", "amount", "rate", "date", "code", "other"
COLUMNS = [(OTHER_COL, r"納期|備考|入庫|出庫|前残|残高|期間|期日|消費税(?:額)?(?:10%|8%)?$|^税額$|^検品$|^担当"), (DATE_COL, r"^(?:(?:納品|作業|取引|ご利用|利用|実施|売上|出荷|配送|訪問)?(?:日付?|年月日|月日))$"), (CODE_COL, r"^(?:No\.?|NO\.?|#|項番|品番|商品(?:コード|番号)|コード|型番|番号|行|伝票(?:番号|No\.?)|CODE)$"),
           (PRICE_COL, r"^(?:@|単価|税抜単価|税込単価|単価\(?(?:円|税抜|税込)\)?|UNITPRICE|PRICE)$"), (QTY_COL, r"^.{0,5}数量|^(?:数|日数|個数|時間|工数|QTY|数量\(?単位\)?|数量/単位|数量・単位|台数|枚数|本数|回数|積数|人工|ご?注文数|出荷数|納品数)$"), (UNIT_COL, r"^(?:単位|UNIT)$"),
           (RATE_COL, r"^(?:税率|税|税区分|消費税率|課税区分|税率区分|区分|軽減)$"), (AMOUNT_COL, r"^(?:金額|税抜金額|税込金額|金額\(?(?:円|税抜|税込|税別)\)?|価格|合計|小計|計|代金|AMOUNT|金額・?円|部品代金?|技術料|工賃|材料費|料金|ご?請求額)$"),
           (NAME_COL, r"品名|品目|商品名|商品|摘要|内容|内訳|項目|件名|名称|明細|DESCRIPTION|作業|サービス|但し|^品$")]
STOP = r"^(?:小計|合計|総?合計|消費税|税抜|税込|総額|御?請求|ご請求|以下余白|以上$|備考|(?:お)?振込|お支払|(?:10|8|0)%|うち|内消費税|内訳|課税|税率|今回|ご注文合計|注文合計|伝票合計|お買上|点数|差引|源泉)"
UNITS = r"個|本|式|枚|台|箱|袋|kg|KG|g|t|m|M|㎡|m2|m3|L|l|時間|h|H|日|人|人日|名|回|件|ヶ月|か月|カ月|月|ヵ月|セット|組|冊|缶|束|巻|足|双|着|パック|P|pcs|PCS|ケース|cs|CS|台分|便|点|匹|丁|玉|食|口|部|坪|区画|車|往復|km|頁|ページ|ロール|ダース|番"


@dataclass
class Found:
    value: object
    part: Part | None = None
    score: float = 0.
    proof: list[str] = field(default_factory=list)          # what else speaks for it
    maybe: object = None                                    # a better reading, if a sum or the check digit asks for it
    others: list["Found"] = field(default_factory=list)          # the other candidates, best first

    @property
    def sure(self) -> float:
        return self.part.sure if self.part else 0.


@dataclass
class Item:
    cells: dict[str, Found]
    page: int
    box: tuple

    def get(self, name, default=None):
        f = self.cells.get(name)
        return f.value if f else default


@dataclass
class Tax:
    rate: int
    base: Found | None
    tax: Found | None
    inclusive: bool
    fits: bool


@dataclass
class Paper:
    kind: Found
    fields: dict[str, Found]
    taxes: list[Tax]
    items: list[Item]
    bank: dict[str, Found]
    adjust: dict[str, Found]
    source: str
    pieces: list[Piece]
    marks: list = field(default_factory=list)


# ---------------------------------------------------------------- neighbours
def _row_right(p: Piece, ps: list[Piece], reach: float = 1e9) -> list[Piece]:
    y = p.mid[1]
    out = [q for q in ps if q is not p and q.page == p.page and abs(q.mid[1] - y) < .55 * max(p.height, q.height) and q.box[0] > p.box[0] + .5 * (p.box[2] - p.box[0]) and q.box[0] - p.box[2] < reach]
    return sorted(out, key=lambda q: q.box[0])


def _row_left(p: Piece, ps: list[Piece]) -> list[Piece]:
    y = p.mid[1]
    out = [q for q in ps if q is not p and q.page == p.page and abs(q.mid[1] - y) < .55 * max(p.height, q.height) and q.box[2] < p.box[0] + .3 * (p.box[2] - p.box[0])]
    return sorted(out, key=lambda q: -q.box[2])


def _below(p: Piece, ps: list[Piece], rows: float = 3.2) -> list[Piece]:
    out = []
    for q in ps:
        if q is p or q.page != p.page or not 0 < q.mid[1] - p.mid[1] < rows * max(p.height, q.height):
            continue
        over = min(p.box[2], q.box[2]) - max(p.box[0], q.box[0])
        if over > .3 * min(p.box[2] - p.box[0], q.box[2] - q.box[0]):
            out.append(q)
    return sorted(out, key=lambda q: q.mid[1])


def _heading(p: Piece, ps: list[Piece], rows: float) -> str:
    """The words above a value, without the values in between."""
    up = [q for q in _above(p, ps, rows, .1) if not amounts(q)]
    if not up:
        return ""
    more = next((q for q in up[1:] if up[0].mid[1] - q.mid[1] < 1.6 * max(q.height, up[0].height)), None)
    return (more.plain if more else "") + up[0].plain


def _above(p: Piece, ps: list[Piece], rows: float = 6, share: float = .3) -> list[Piece]:
    out = []
    for q in ps:
        if q is p or q.page != p.page or not 0 < p.mid[1] - q.mid[1] < rows * max(p.height, q.height):
            continue
        if min(p.box[2], q.box[2]) - max(p.box[0], q.box[0]) > share * min(p.box[2] - p.box[0], q.box[2] - q.box[0]):
            out.append(q)
    return sorted(out, key=lambda q: -q.mid[1])


def _near_label(ps: list[Piece], label: str, read, bad: str = "") -> list[tuple[float, object, Part, Piece]]:
    """Values that stand behind, right of or below a label: [(how well it fits, value, where, the label)]."""
    out = []
    for p in ps:
        for m in re.finditer(label, p.plain):
            if bad and re.search(bad, p.plain[max(0, m.start() - 4):m.end() + 3]):
                continue
            inside = [(v, part) for v, part in read(p) if part.start >= m.end()]
            if inside:
                out.append((1.0, *inside[0], p))
                continue
            if len(p.plain) - m.end() > 6 and not re.match(r"[:(・/]", p.plain[m.end():]):
                continue
            hit = False
            for n, q in enumerate(_row_right(p, ps)[:3]):
                got = read(q)
                if got:
                    gap = max(0., q.box[0] - p.box[2]) / max(1., p.height)
                    out.append((.95 - min(.5, gap * .012) - .1 * n, *got[0], p))
                    hit = True
                    break
                if len(q.plain) > 8:
                    break
            for q in _below(p, ps)[:2 if not hit else 1]:
                got = read(q)
                if got:
                    out.append((.6 if hit else .8, *got[0], p))
                    break
    return sorted(out, key=lambda x: -x[0])


def _money(p: Piece) -> list[tuple[int, Part]]:
    return [(int(a.value), a.part) for a in amounts(p) if a.value == int(a.value) and (a.yen or abs(a.value) >= 100)]


# ---------------------------------------------------------------- the table of items
_HEAD = re.compile(r"(?:税抜|税込)?単価(?:\(?(?:円|税抜|税込)\))?|(?:税抜|税込)?金額(?:\((?:円|税抜|税込|税別)\))?|数量|単位|品名|品番|品目|商品名|商品コード|摘要|日付|月日|税率|消費税|納期|備考|No\.?|内容|項目|時間|区分|小計|価格|前残|入庫|出庫|規格|型番|期間|行|積数/数量|積数")


def _split_heads(ps: list[Piece]) -> list[Piece]:
    """Headings that stand close together were read as one word: 「数量単価金額」."""
    out = []
    for p in ps:
        words = list(_HEAD.finditer(p.plain))
        if len(words) > 1 and sum(len(m[0]) for m in words) == len(p.plain):
            for m in words:
                part = p.part(*m.span())
                w = max(1e-6, part.box[2] - part.box[0])
                full = p.box[2] - p.box[0]
                out.append(Piece(p.page, part.box, [Char(c.text, c.sure, c.other, (p.box[0] + c.x * full - part.box[0]) / w) for c in part.chars], p.source))
            continue
        cuts = [0]
        for i in range(2, len(p.chars) - 1):          # two words of two letters or more with a gap between them
            if (p.chars[i].x - p.chars[i - 1].x) * (p.box[2] - p.box[0]) > 1.6 * p.height and i - cuts[-1] >= 2 and len(p.back) == len(p.chars):
                cuts.append(i)
        if len(cuts) > 1 and len(p.plain) <= 16 and not re.search(r"\d", p.plain):
            for a, b in zip(cuts, [*cuts[1:], len(p.chars)]):
                part = p.part(a, b)
                w, full = max(1e-6, part.box[2] - part.box[0]), p.box[2] - p.box[0]
                out.append(Piece(p.page, part.box, [Char(c.text, c.sure, c.other, (p.box[0] + c.x * full - part.box[0]) / w) for c in part.chars], p.source))
        else:
            out.append(p)
    return out


def _columns(ps: list[Piece]) -> tuple[list[tuple[str, Piece]], list[Piece]] | None:
    """The heading row of the table: which kind of value stands in which column."""
    best = None
    for p in ps:
        row = [p, *[q for q in ps if q is not p and q.page == p.page and abs(q.mid[1] - p.mid[1]) < .6 * max(p.height, q.height)]]
        heads, seen = [], set()
        for q in sorted(row, key=lambda q: q.box[0]):
            word = re.sub(r"[.'`~:|_\-]", "", re.sub(r"^[A-Za-z'.]+/(?=[^A-Za-z])", "", q.plain))          # 「QTY/数量」
            for kind, pattern in COLUMNS:
                if len(word) <= 12 and re.search(pattern, word) and (kind not in seen or kind in (NAME_COL, AMOUNT_COL, OTHER_COL)):
                    if kind == NAME_COL and kind in seen:
                        break
                    heads.append((kind, q))
                    seen.add(kind)
                    break
            else:
                if len(q.plain) <= 8:
                    heads.append((OTHER_COL, q))
        if AMOUNT_COL in seen and len(seen & {NAME_COL, QTY_COL, PRICE_COL, DATE_COL}) >= 1 or {NAME_COL, QTY_COL} <= seen:
            score = len(seen - {OTHER_COL})
            if best is None or score > best[0]:
                best = (score, heads, row)
    return (best[1], best[2]) if best else None


def _items(ps: list[Piece], peek=None) -> tuple[list[Item], tuple | None]:
    """peek(page, box) reads one empty field of the table again: a single 「1」 is easily overlooked in a whole page."""
    ps = _split_heads(ps)
    found = _columns(ps)
    if not found:
        return [], None
    heads, row = found
    page, top = row[0].page, max(q.box[3] for q in row)
    edges = []
    for i, (kind, q) in enumerate(heads):
        left = 0. if i == 0 else (heads[i - 1][1].box[2] + q.box[0]) / 2
        right = 1e9 if i == len(heads) - 1 else (q.box[2] + heads[i + 1][1].box[0]) / 2
        edges.append([kind, left, right, q])
    for i, e in enumerate(edges):          # a name is long and starts at the left: it may reach up to the next heading
        if e[0] == NAME_COL and i + 1 < len(edges):
            e[2] = max(e[2], edges[i + 1][3].box[0] - .3 * edges[i + 1][3].height)
            edges[i + 1][1] = e[2]
    items: list[Item] = []
    for pg in sorted({p.page for p in ps if p.page >= page}):
        body = [p for p in ps if p.page == pg and (pg > page or p.box[1] > top - .2 * p.height)]
        if pg > page:
            again = _columns([p for p in ps if p.page == pg])
            if not again:
                break
            body = [p for p in body if p.box[1] > max(q.box[3] for q in again[1]) - .2 * p.height]
        rows = _without_margin(_rows(body), heads[0][1])
        last = None
        for r in rows:
            first = min(r, key=lambda q: q.box[0])
            if any(re.match(STOP, q.plain) and not (q.box[0] < edges[0][2] and len(q.plain) > 12) for q in r if q is first or re.match(r"小計|合計|総?合計|消費税|税込|税抜", q.plain)) or re.fullmatch(r"\D{0,14}計", first.plain):
                later = [q for q in rows if q[0].mid[1] > r[0].mid[1]]
                if items and not any(_whole(_cells(q, edges)) for q in later[:4]):
                    break
                continue
            if last is not None and r[0].box[1] - last > 7 * r[0].height:
                break
            cells = _cells(r, edges)
            if peek and AMOUNT_COL in cells and QTY_COL not in cells and any(e[0] == QTY_COL for e in edges):
                _, left, right, head = next(e for e in edges if e[0] == QTY_COL)
                a = cells[AMOUNT_COL].part.box
                left, right = max(left, head.box[0] - 2 * head.height), min(right, head.box[2] + 2 * head.height)
                got = peek(pg, (left, a[1] - .1 * (a[3] - a[1]), right, a[3] + .1 * (a[3] - a[1])))
                if got:
                    cells = _cells([*r, got], edges)
            if AMOUNT_COL in cells or QTY_COL in cells and (PRICE_COL in cells or NAME_COL in cells and not any(e[0] == AMOUNT_COL for e in edges)):
                items.append(Item(cells, pg, (min(q.box[0] for q in r), min(q.box[1] for q in r), max(q.box[2] for q in r), max(q.box[3] for q in r))))
                last = max(q.box[3] for q in r)
            elif items and NAME_COL in cells and set(cells) <= {NAME_COL, CODE_COL} and last is not None and r[0].box[1] - last < 1.2 * r[0].height:
                name = items[-1].cells.get(NAME_COL)
                if name is None:
                    items[-1].cells[NAME_COL] = cells[NAME_COL]
                last = max(q.box[3] for q in r)
    return items, (page, top)


def _whole(cells: dict) -> bool:
    """A row whose own sum is right is an item, even after a subtotal."""
    q, p, a = (cells[k].value if k in cells else None for k in (QTY_COL, PRICE_COL, AMOUNT_COL))
    return None not in (q, p, a) and NAME_COL in cells and _near(q * p, a)


def _rows(ps: list[Piece]) -> list[list[Piece]]:
    out: list[list[Piece]] = []
    for p in sorted(ps, key=lambda q: q.mid[1]):
        if out and abs(p.mid[1] - sum(q.mid[1] for q in out[-1]) / len(out[-1])) < .55 * min(p.height, max(q.height for q in out[-1])):
            out[-1].append(p)
        else:
            out.append([p])
    return out


_QTY = re.compile(rf"^(?P<n>[-▲△]?\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|[-▲△]?\d+(?:\.\d+)?)\s*(?P<unit>{UNITS})?$")


def _without_margin(rows: list[list[Piece]], head: Piece) -> list[list[Piece]]:
    """Leaves out what stands in the margin beside the table. A short name under a heading in the middle of a wide column is not in the margin:
    it starts where the longer names start, or nothing else in its row could be the name."""
    def outside(q):
        return q.box[2] <= head.box[0] - 4 * q.height
    under = [q.box[0] for r in rows for q in r if not outside(q) and q.box[0] < head.box[0] and q.box[2] > head.box[0]]
    left = min(under) if under else None
    out = []
    for r in rows:
        far = [q for q in r if outside(q)]
        if far:
            first = any(not outside(q) and q.box[0] < head.box[2] for q in r)
            aligned = [q for q in far if left is not None and q.box[0] > left - 1.5 * q.height]
            keep = aligned or ([] if left is not None or first or len(far) == len(r) else far[-1:])
            r = [q for q in r if q not in far or q in keep]
        if r:
            out.append(r)
    return out


def _cells(row: list[Piece], edges: list) -> dict[str, Found]:
    cells: dict[str, Found] = {}
    names: list[Piece] = []
    for q in sorted(row, key=lambda q: q.box[0]):
        x = q.mid[0]
        numeric = bool(re.fullmatch(r"[-▲△\\¥VY(]?[-▲△]?[\d,.]+[円)\-]?", q.plain))
        kind = next((k for k, a, b, h in edges if a <= x < b), None)
        if kind == NAME_COL and numeric and q.box[0] > next(h for k, a, b, h in edges if k == NAME_COL).box[2]:
            later = [k for k, a, b, h in edges if a > next(b2 for k2, a2, b2, h2 in edges if k2 == NAME_COL) - 1]
            kind = later[0] if later else kind
        if kind is None:
            continue
        if kind in (AMOUNT_COL, PRICE_COL):
            got = amounts(q)
            if got:
                a = got[-1] if kind == AMOUNT_COL else got[0]
                cells.setdefault(kind, Found(a.value, a.part, 1.))
                if len(got) == 2 and kind == AMOUNT_COL and PRICE_COL not in cells and any(k == PRICE_COL for k, *_ in edges):
                    cells[PRICE_COL] = Found(got[0].value, got[0].part, .8)
            elif re.search(r"^[※*＊軽]", q.plain):
                cells.setdefault(RATE_COL, Found(8, q.part(0, len(q.plain)), .8))
        elif kind == QTY_COL or kind == UNIT_COL and QTY_COL not in cells and re.match(r"\d", q.plain):
            m = _QTY.match(q.plain) or re.match(r"^(?P<n>\d+(?:\.\d+)?)(?P<unit>\D{1,4})?$", q.plain)
            if m:
                n = float(re.sub(r"[-▲△,]", "", m["n"])) * (-1 if m["n"][0] in "-▲△" else 1)
                cells.setdefault(QTY_COL, Found(n, q.part(*m.span("n")), 1.))
                if m["unit"]:
                    cells.setdefault(UNIT_COL, Found(m["unit"], q.part(*m.span("unit")), 1.))
        elif kind == RATE_COL:
            m = re.search(r"(10|8|0)%?", q.plain)
            if m:
                cells.setdefault(RATE_COL, Found(int(m[1]), q.part(*m.span(1)), 1.))
            elif re.search(r"[※*軽]", q.plain):
                cells.setdefault(RATE_COL, Found(8, q.part(0, len(q.plain)), .8))
        elif kind == NAME_COL:
            names.append(q)
        elif q.plain and kind not in cells and kind != OTHER_COL:
            cells[kind] = Found(q.text, q.part(0, len(q.plain)), 1.)
    if len(names) > 1:          # a remark in the margin stands far away from the column
        head = next(h for k, a, b, h in edges if k == NAME_COL)
        groups = [[names[0]]]
        for q in names[1:]:
            if q.box[0] - groups[-1][-1].box[2] > 3 * q.height:
                groups.append([q])
            else:
                groups[-1].append(q)
        names = min(groups, key=lambda g: max(0., head.box[0] - g[-1].box[2], g[0].box[0] - head.box[2]))
    if names:
        text = " ".join(q.text for q in names)
        mark = re.search(r"[※*＊]\s*$|^[※*＊]|\(軽\)|軽減?(?:税率)?(?:対象)?\)?$|8%", names[0].plain if len(names) == 1 else "".join(q.plain for q in names))
        if mark and RATE_COL not in cells:
            cells[RATE_COL] = Found(8, names[-1].part(0, len(names[-1].plain)), .8)
        clean = re.sub(r"^\s*[※*＊]\s*|\s*[※*＊]\s*$|\s*[(（]軽[)）]\s*$", "", text).strip()
        if any(e[0] == CODE_COL for e in edges) and CODE_COL not in cells:          # the row number was read together with the name
            clean = re.sub(r"^\d{1,2}\s*(?=[^\d\s.,x×φΦ%mkKMtT])", "", clean)
        cells[NAME_COL] = Found(clean, names[0].part(0, len(names[0].plain)), 1.)
    return cells


_TIMES = re.compile(rf"(?P<q>\d+(?:\.\d+)?)\s*(?:{UNITS}|ページ|コ)?\s*[xX×@*]\s*(?:単価?)?\s*[@¥\\]?\s*(?P<p>\d[\d,]*)|[@単]\s*(?P<p2>\d[\d,]*)\s*[xX×]\s*(?P<q2>\d+)|(?P<q3>\d+)\s*(?:コ|個|点)\s*[xX×]?\s*単\s*(?P<p3>\d[\d,]*)")


def _times(m) -> tuple[float, float]:
    q, p = next((m["q" + k], m["p" + k]) for k in ("", "2", "3") if m["q" + k])
    return float(q), float(p.replace(",", ""))


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= 1


def _loose_items(ps: list[Piece], targets: set[int]) -> list[Item]:
    """A letter without a table: rows with a name on the left and an amount on the right, if together they make the subtotal."""
    items = []
    for r in _rows([p for p in ps if p.page == 0]):
        r = sorted(r, key=lambda q: q.box[0])
        line = " ".join(q.plain for q in r)
        if items and re.search(r"^(?:小計|合計|.{0,4}計\b|消費税|税)", line):
            break
        got = amounts(r[-1])
        if len(r) < 2 or not got or not got[-1].yen or len(r[0].plain) < 3 or amounts(r[0]) and amounts(r[0])[0].yen or re.search(r"請求(?:金)?額|合計|小計|消費税|源泉|登録番号|振込|差引|金額|期限|TEL", line):
            continue
        cells = {AMOUNT_COL: Found(got[-1].value, got[-1].part, 1.), NAME_COL: Found(re.sub(r"^[一二三四五六七八九十]+、\s*|^[・●■◆]\s*", "", r[0].text), r[0].part(0, len(r[0].plain)), 1.)}
        for q in r[1:]:
            m = _TIMES.search(q.plain)
            if m:
                k = "" if m["q"] else "2" if m["q2"] else "3"
                cells[QTY_COL], cells[PRICE_COL] = Found(_times(m)[0], q.part(*m.span("q" + k)), 1.), Found(_times(m)[1], q.part(*m.span("p" + k)), 1.)
        items.append(Item(cells, 0, (r[0].box[0], min(q.box[1] for q in r), r[-1].box[2], max(q.box[3] for q in r))))
        if sum(i.get(AMOUNT_COL) for i in items) in targets and len(items) > 1:
            return items
    return items if items and sum(i.get(AMOUNT_COL) for i in items) in targets else []


def _receipt_items(ps: list[Piece]) -> list[Item]:
    """A till receipt has no headings: every row above the subtotal that ends with an amount is an item."""
    items, waiting = [], None
    for r in _rows(ps):
        r = sorted(r, key=lambda q: q.box[0])
        line = " ".join(q.plain for q in r)
        if re.search(r"^(?:小計|合計|お買上|税抜|対象|\(?(?:外|内)税)|点数|^(?:10|8)%", line):
            break
        got = [a for q in r for a in amounts(q)]
        m = _TIMES.search(line)
        money = [a for a in got if a.part.box[2] > max(q.box[2] for q in ps) * .75 and (a.yen or abs(a.value) >= 5)]
        if re.search(r"登録番号|TEL|電話|〒|年.*月|\d{2}:\d{2}|レジ|担当|No", line):
            continue
        name = re.sub(r"[\\¥]?[\d,]+円?(?:[※*軽]|外|内)*$", "", line)
        count = re.search(r"\s(\d{1,3})\s*(?:点|個|コ|本|枚|袋|ケ)\s*$", name)
        name = name[:count.start()] if count else name
        if money and len(name) >= 2 and not m:
            cells = {AMOUNT_COL: Found(money[-1].value, money[-1].part, 1.), NAME_COL: Found(re.sub(r"^[※*]|[※*]$", "", name), r[0].part(0, len(r[0].plain)), 1.)}
            if re.search(r"[※*軽]", line):
                cells[RATE_COL] = Found(8, None, .8)
            if count and money[-1].value % int(count[1]) == 0:
                cells[QTY_COL], cells[PRICE_COL] = Found(float(count[1]), None, .8), Found(money[-1].value / int(count[1]), None, .8)
            if waiting and not re.search(r"[ぁ-んァ-ヴ一-龠]", name):          # 「レギュラー」 and below it 「38.52L @168  6,471円」
                cells[NAME_COL] = Found(waiting.text, waiting.part(0, len(waiting.plain)), 1.)
            items.append(Item(cells, r[0].page, (r[0].box[0], min(q.box[1] for q in r), r[-1].box[2], max(q.box[3] for q in r))))
            waiting = None
        elif m:
            qty, price = _times(m)
            target = items[-1] if items and (not money or _near(items[-1].get(AMOUNT_COL) or 0, qty * price)) else None
            if target is None and money and waiting:
                target = Item({AMOUNT_COL: Found(money[-1].value, money[-1].part, 1.), NAME_COL: Found(waiting.text, waiting.part(0, len(waiting.plain)), 1.)}, r[0].page, waiting.box)
                items.append(target)
            if target:
                target.cells[QTY_COL], target.cells[PRICE_COL] = Found(float(qty), None, .8), Found(float(price), None, .8)
        elif len(line) >= 2:
            waiting = r[0]
    return items


# ---------------------------------------------------------------- amounts with their meaning
@dataclass
class Money:
    value: int
    part: Part
    label: str
    rate: int | None
    kind: str           # tax, base, sub, total, "" or one of ADJUST
    yen: bool = True          # printed like money: ¥, 円 or commas


def _kind(label: str) -> str:
    for name, pattern in ADJUST.items():
        if re.search(pattern, label):
            return name
    if re.search(r"(?:対象|課税)(?:額|計|金額|合計)?(?:\(税[抜込]\))?$|税抜|本体|対象(?!外)", label) and not re.search(r"消費税(?:額)?(?:等)?$|税額$|内税$", label):
        return "base"
    if re.search(r"小計|明細計|課税計", label):
        return "sub"
    if re.search(r"消費税|税額|内税|外税|うち税|税$|Tax", label) and not re.search(r"税込$|税抜$", label):
        return "tax"
    for _, pattern in TOTAL:
        if re.search(pattern, label) and not re.search(NOT_TOTAL, label):
            return "total"
    return ""


def _rate(text: str) -> int | None:
    m = re.findall(r"(?<!\d)(10|8|0)(?:\.0)?%", text)
    if m:
        return int(m[-1])
    if re.search(r"軽減", text):
        return 8
    if re.search(r"標準", text):
        return 10
    if re.search(r"非課税|不課税|対象外|免税", text):
        return 0
    return None


def _all_money(ps: list[Piece], items: list[Item]) -> list[Money]:
    inside = {id(f.part.piece) for it in items for k, f in it.cells.items() if f.part and k in (AMOUNT_COL, PRICE_COL, QTY_COL)}
    out = []
    for p in ps:
        if id(p) in inside:
            continue
        previous = 0
        got = amounts(p)
        for a in got:
            if a.value != int(a.value) or not (a.yen or a.value >= 10 or a.value == 0):
                previous = a.part.end
                continue
            own = p.plain[previous:a.part.start]
            previous = a.part.end
            left, seen = "", 0
            for q in _row_left(p, ps):
                if amounts(q) and not re.search(r"\d%", q.plain) and re.fullmatch(r"[-▲△\\¥VY(]?[-▲△]?[\d,.]+[円)\-]?", q.plain):
                    if left:
                        break
                    seen += 1
                    if seen > 3:
                        break
                    continue
                left = q.plain + "|" + left
                if len(left) > 14:
                    break
            own = own.strip(":|")
            row = left.strip("|:")
            wide = bool(re.search(r"^(?:.{0,4}合計|.{0,2}計|小計|総計)$", row)) and any(amounts(q) for q in _row_left(p, ps) + _row_right(p, ps))
            above = _heading(p, ps, 70 if wide else 6)
            only_rate = re.search(r"^[※*]?\(?(?:(?:軽減|標準)(?:税率)?)?\(?(?:10|8|0)%\D{0,12}$", row)
            label = own if _kind(own) else row if _kind(row) and not ((only_rate or wide) and _kind(above)) else above if _kind(above) else own or row
            rate = next((r for r in (_rate(own), _rate(row), _rate(above)) if r is not None), None)
            if rate is None and _kind(label) in ("tax", "base"):          # 10%対象 | 3,372 | 消費税 | 337
                rate = next((r for r in (_rate(q.plain) for q in _row_left(p, ps)) if r is not None), None)
            kind = _kind(label)
            if not kind and a is got[-1] and not _row_right(p, ps):          # 「立替金（証明書）　3通×300円　④　900円」
                line = "".join(q.plain for q in reversed(_row_left(p, ps)))
                kind = next((k for k, pattern in ADJUST.items() if re.search(pattern, line)), "")
            out.append(Money(int(a.value), a.part, label, rate, kind, a.yen))
    return out


def rounded(exact_num: int, den: int) -> set[int]:
    low = exact_num // den
    return {low, low + (1 if exact_num % den else 0)}


def fits(base: int, tax: int, rate: int, inclusive: bool) -> bool:
    return tax in (rounded(base * rate, 100 + rate) if inclusive else rounded(base * rate, 100))


def _taxes(money: list[Money], total: int | None) -> list[Tax]:
    out: list[Tax] = []
    values = {m.value for m in money}
    rates = sorted({m.rate for m in money if m.rate and m.kind in ("tax", "base")}, reverse=True)
    for r in rates or [None]:
        best = None
        tax = [m for m in money if m.kind == "tax" and (m.rate == r or (m.rate is None and len(rates) < 2))]
        base = [m for m in money if m.kind in ("base", "sub") and (m.rate == r or (m.rate is None and len(rates) < 2))]
        if not base and len(rates) < 2:
            base = [m for m in money if not m.kind and m.value > 0 and m.yen]
        whole = [m for m in money if m.kind == "total" and len(rates) < 2]
        near = [m for m in money if m.kind != "total" and any(m.part.piece.page == b.part.piece.page and abs(m.part.box[1] - b.part.box[1]) < 2.2 * b.part.piece.height and m.part.box[0] > b.part.box[0] and any(fits(b.value, m.value, k, i) for k in ([r] if r else RATES) for i in (False, True)) for b in base if b.value > 99)]
        near += [m for m in money if not m.kind and m.rate == r and r and m not in near and any(fits(b.value, m.value, r, i) for i in (False, True) for b in base if b.value > 99)]
        tax += [m for m in near if m not in tax]          # 「消費税（10%対象 120,152円）　12,015円」: the sum tells which one is the tax
        for t in tax:
            for b, inclusive in [(b, i) for b in [*base, *whole] for i in (False, True)]:
                if b.part is t.part or abs(b.value) < abs(t.value):
                    continue
                for rate in ([r] if r else RATES):
                    ok = fits(b.value, t.value, rate, inclusive)
                    says = "税込" in b.label or "内" in t.label
                    split = inclusive and b.value - t.value in values          # 409,200 with 37,200 inside, but 372,000 is printed as well
                    score = 4 * ok - 1.5 * split + (not inclusive and b.value + t.value in values) + 3 * (ok and len(rates) < 2 and total is not None and b.value + (0 if inclusive else t.value) == total) + (b.kind == "base") + .5 * (b.kind == "sub") + 1.0 * (b.rate == rate) + 1.0 * (t.rate == rate) + .5 * (says == inclusive) + .3 * min(b.part.sure, t.part.sure)
                    if best is None or score > best[0]:
                        best = (score, rate, b, t, inclusive, ok)
        if best:
            _, rate, b, t, inclusive, ok = best
            if not ok:
                inclusive = "税込" in b.label
            out.append(Tax(rate, Found(b.value, b.part, 1.), Found(t.value, t.part, 1.), inclusive, ok))
        elif r and base:
            b = max(base, key=lambda m: m.kind == "base")
            out.append(Tax(r, Found(b.value, b.part, 1.), None, "税込" in b.label, False))
        elif r and tax and not base:
            out.append(Tax(r, None, Found(tax[0].value, tax[0].part, 1.), False, False))
    return out


def _total(ps: list[Piece], money: list[Money], kind: str) -> list[Found]:
    out: list[Found] = []
    heights = sorted(m.part.box[3] - m.part.box[1] for m in money) or [1.]
    biggest, usual = heights[-1], heights[len(heights) // 2]
    for weight, pattern in TOTAL:
        for fit, value, part, label in _near_label(ps, pattern, _money, NOT_TOTAL):
            size = (part.box[3] - part.box[1]) / biggest
            out.append(Found(value, part, weight * (.5 + .5 * fit) + 2 * size - 3 * (value <= 0)))
    for m in money:
        if m.kind == "total" and not any(f.part.box == m.part.box for f in out):
            out.append(Found(m.value, m.part, 5 + 2 * (m.part.box[3] - m.part.box[1]) / biggest))
    for m in money:          # the largest print with a yen sign, even without a label
        if not m.kind and m.value > 0 and re.search(r"[\\¥円VY]", m.part.plain) and (m.part.box[3] - m.part.box[1]) > max(.93 * biggest, 1.25 * usual):
            out.append(Found(m.value, m.part, 9.5))
    if not any(f.value > 0 for f in out):          # only a sum without tax, or an amount in kanji
        out += [Found(value, part, 4 + fit) for fit, value, part, _ in _near_label(ps, r"合計(?:金額|額)?|総額", _money, r"小計|消費税|前回|累計")]
        out += [Found(n, p.part(0, len(p.plain)), 9) for p in ps if (n := kanji_amount(p.plain))]
    best: dict = {}
    for f in sorted(out, key=lambda f: -f.score):
        if f.value in best:
            if best[f.value].part.box != f.part.box and "twice" not in best[f.value].proof and (abs(best[f.value].part.box[1] - f.part.box[1]) > 1 or best[f.value].part.piece.page != f.part.piece.page):
                best[f.value].proof.append("twice")
                best[f.value].score += 1
        else:
            best[f.value] = f
    return sorted(best.values(), key=lambda f: -f.score)


# ---------------------------------------------------------------- the names
def _clean_name(text: str) -> str:
    text = re.sub(r"^(?:発行者|請求元|発行元|会社名|社名|店名|差出人|販売者|供給者|受注者|発注者|注文者|自)[:：\s]+", "", text.strip())
    text = re.sub(r"\s*(?:御中|様|殿|行|宛|㊞|印|\(印\)|（印）)\s*$", "", text)
    text = re.sub(r"\s*[(（]?\s*登録番号.*$", "", text)
    text = re.sub(r"(?<=\S{4})[\s　]+\S{1,8}(?:店|営業所|支店|工場|センター|支社)$", "", text) if re.search(CORP, text) else text
    return text.strip(" 　:：・|")


def _recipient(ps: list[Piece]) -> list[Found]:
    out = []
    for p in ps:
        m = re.search(r"(?:御中|(?<!お客)(?<!皆)様|殿|(?<=[^\d銀])行$)(?:$|\(|分)?", p.plain)
        if not m or re.search(r"お客様|ますよう|いただ|お願|者様|平素", p.plain):
            continue
        name, part = _clean_name(p.part(0, m.start()).text) if m.start() else "", p.part(0, max(1, m.start()))
        if len(name) < 2:
            left = [q for q in _row_left(p, ps) if len(q.plain) > 1]
            left.sort(key=lambda q: not re.search(CORP, q.plain))
            if left:
                name, part = _clean_name(left[0].text), left[0].part(0, len(left[0].plain))
        corp = bool(re.search(CORP, part.plain))
        if not corp:
            up = [q for q in ps if q.page == p.page and -.6 * p.height < part.piece.mid[1] - q.mid[1] < 5 * max(part.piece.height, q.height) and -14 * p.height < q.box[0] - part.piece.box[0] < 4 * p.height and re.search(CORP, q.plain) and not re.search(ADDRESS + "|" + PHONE, q.plain)]
            if up:
                q = max(up, key=lambda q: q.mid[1])
                if re.fullmatch(CORP, q.plain):          # 「株式会社」 in the first row, the name in the second
                    name, corp = _clean_name(q.text) + name, True
                else:
                    name, part, corp = _clean_name(q.text), q.part(0, len(q.plain)), True
        if len(name) >= 2:
            out.append(Found(name, part, 3 + 2 * corp - p.page - part.box[1] / 4000))
    if not out:
        for fit, v, part, _ in _near_label(ps, r"^(?:お届け先|納品先|宛先|お客様名|ご注文主|お名前|会社名)", lambda q: [(_clean_name(q.text), q.part(0, len(q.plain)))] if len(q.plain) > 3 and not re.search(ADDRESS + "|" + PHONE, q.plain) else []):
            out.append(Found(v, part, 1 + fit + bool(re.search(CORP, part.plain))))
    return sorted(out, key=lambda f: -f.score)


def _bare(name: str) -> str:
    name = unicodedata.normalize("NFKC", str(name)).replace("(株)", "株式会社").replace("(有)", "有限会社")
    return re.sub(r"\s|御中|様$|殿$", "", name)


def _issuer(ps: list[Piece], recipient: Found | None, regs: list[tuple], items: list[Item], kind: str) -> list[Found]:
    first = [p for p in ps if p.page == 0]
    low = max((it.box[3] for it in items if it.page == 0), default=0)
    high = min((it.box[1] for it in items if it.page == 0), default=0)
    anchors = [r[1].piece for r in regs] + [p for p in first if re.search(PHONE, p.plain)] + [p for p in first if re.search(r"〒|[都道府県].{0,6}[市区町村郡]", p.plain)]
    strong = {id(r[1].piece) for r in regs}
    big = max((p.height for p in first), default=1)
    out = []
    for p in ps:
        if p.page and out:
            break
        if recipient and recipient.part and (p is recipient.part.piece or _bare(p.plain) == _bare(recipient.value)):
            continue
        if low and high <= p.mid[1] <= low and not re.search(CORP, p.plain):
            continue
        text = p.plain
        if re.search(BANKS + r"|御中|(?<!お客)様$|殿$|口座|名義|支店|普通|登録番号|請求書|納品書|注文書|領収|合計|金額|下記|お願|件名|振込|ください|ます", text):
            m = re.match(rf"(.*?(?:{CORP}).{{0,16}}?)(?:登録番号|$)", text)
            if not (m and re.search("登録番号", text)):
                continue
        corp, trade = re.search(CORP, text), re.search(TRADE, text)
        if re.search(ADDRESS + "|" + PHONE, text) and not corp or re.search(r"^[\d\W]+$", text) or len(text) < 2 or len(text) > 34:
            continue
        near = 0.
        for a in anchors:
            if a is p or a.page != p.page:
                continue
            dy = (a.mid[1] - p.mid[1]) / max(p.height, a.height)
            over = min(a.box[2], p.box[2]) - max(a.box[0], p.box[0])
            if -4 < dy < 9 and over > -2 * p.height:
                near = max(near, (2.2 if id(a) in strong else 1.6) - .12 * abs(dy))
        if not corp and not trade and near < .8 and not kind == "レシート":
            continue
        score = 3 * bool(corp) + 1.2 * bool(trade) + near + .8 * p.height / big
        if amounts(p) or dates(p):
            score -= 2
        if re.search(r"担当|部$|課$|代表|取締役|係", text):
            score -= 1.5
        name = _clean_name(p.text)
        if re.fullmatch(CORP, text):          # 「合同会社」 alone: the name stands below or to the right
            more = (_row_right(p, ps, 4 * p.height) or _below(p, ps, 2))[:1]
            if more and len(more[0].plain) < 24:
                name += _clean_name(more[0].text)
        out.append(Found(name, p.part(0, len(p.plain)), score))
    for fit, v, part, _ in _near_label(first, r"^(?:発行者|請求元|発行元|ご?注文者|発注者|ご?依頼主|ご?依頼元|販売者|ご?注文主|お申込者)", lambda q: [(_clean_name(q.text), q.part(0, len(q.plain)))] if len(q.plain) > 2 and not re.search(ADDRESS + "|" + PHONE, q.plain) else []):
        if not (recipient and _bare(v) == _bare(recipient.value)):
            out.append(Found(v, part, 4 + fit))
    if kind == "レシート":          # on a till slip the name of the shop is the largest print at the top
        for f in out:
            f.score += 3 * f.part.piece.height / big - 2.5 * f.part.piece.mid[1] / max(1., max(p.box[3] for p in first))
            if re.fullmatch(r".{1,5}(?:店|支店|給油所|営業所)", f.part.plain):
                f.score -= 2
    return sorted(out, key=lambda f: -f.score)


def _bank(ps: list[Piece]) -> dict[str, Found]:
    for p in sorted((p for p in ps if re.search(BANKS, p.plain) and not re.search(r"手数料", p.plain)), key=lambda p: (not re.search(r"支店|本店", p.plain), -p.page, p.box[1])):
        around = [q for q in ps if q.page == p.page and -1.2 * p.height < q.mid[1] - p.mid[1] < 6.5 * p.height and q.box[0] > p.box[0] - 14 * p.height and q.box[0] < p.box[2] + 26 * p.height]
        around.sort(key=lambda q: (abs(q.mid[1] - p.mid[1]) > .6 * p.height, q.mid[1] if abs(q.mid[1] - p.mid[1]) > .6 * p.height else q.box[0]))
        out: dict[str, Found] = {}
        for q in around:
            t = q.plain
            m = re.search(rf"([^\s:：、,・|()\[\]【】<>]{{1,12}}?(?:{BANKS})|ゆうちょ銀行)", re.sub(r"^.{0,2}(?:お?振込(?:み)?(?:先|口座)?|(?:取引|取扱|指定)?(?:金融機関|銀行名?(?=[:：]|$))|取引銀行)[】>\])]?[:：]?", lambda k: " " * len(k[0]), t))
            if m and "bank" not in out:
                out["bank"] = Found(m[1].strip(), q.part(*m.span(1)), 1.)
                t2 = " " * m.end() + t[m.end():]
            else:
                t2 = t
            m = re.search(r"((?:[^\s:：、,・|()/]{1,10}?(?:支店|営業部|出張所))|本店(?:営業部)?)", re.sub(r"支店名[:：]?", lambda k: " " * len(k[0]), t2))
            if m and "branch" not in out:
                out["branch"] = Found(m[1], q.part(*m.span(1)), 1.)
            m = re.search(r"普通|当座|貯蓄", t)
            if m and "kind" not in out:
                out["kind"] = Found(m[0], q.part(*m.span()), 1.)
            m = re.search(r"(?<![\d-])(\d{6,8})(?![\d-])", t)
            if m and "number" not in out and not re.search(r"20\d{6}", m[1]):
                out["number"] = Found(m[1], q.part(*m.span(1)), 1.)
            m = re.search(r"(?:名義|口座名)(?:人|義)?[:：]?(.{2,})", t) or re.search(r"((?:[カユドシ]\)|\([カユド]\)?)?[ァ-ヶー・()\s]{4,}(?:\([カユド]\)?)?)$", t)
            if m and "holder" not in out and not re.search(BANKS + "|支店", m[1]):
                out["holder"] = Found(q.part(*m.span(1)).text, q.part(*m.span(1)), 1.)
        if "number" in out:
            return out
    return {}


# ---------------------------------------------------------------- all together
def extract(pages: list[Page], peek=None) -> Paper:
    ps = pieces(pages)
    big = max((p.height for p in ps), default=1.)
    title = None
    for p in ps:
        for name, pattern in TYPES:
            m = re.search(pattern, p.plain)
            if m and p.page == 0 and (len(p.plain) <= 14 or p.height > .75 * big) and not re.search(r"番号|No|日$|金額|同封|送付|代わり|かわり|発行|当社", p.plain):
                f = Found(name, p.part(*m.span()), 3 * p.height / big - p.box[1] / max(1, pages[0].image.height))
                if title is None or f.score > title.score:
                    title = f
    till = bool(re.search(r"お釣|お預|釣銭|レジ(?!袋)|お買上|電子マネー|クレジット|取引番号|領収書の代わり", "".join(p.plain for p in ps)))
    narrow = pages[0].image.width < .62 * pages[0].image.height
    if till and (title is None or title.value == "領収書") and (narrow or title is None or re.search(r"お釣|お預|釣銭", "".join(p.plain for p in ps))):
        title = Found("レシート", title.part if title else None, 1.)
    kind = title or Found("請求書" if any("請求" in p.plain for p in ps) else "領収書" if any("領収" in p.plain for p in ps) else "不明", None, 0.)

    items, table = _items(ps, peek)
    if not items and kind.value == "レシート":
        items = _receipt_items(ps)
    money = _all_money(ps, items)
    if not items and kind.value != "レシート":
        items = _loose_items(ps, {m.value for m in money if m.kind in ("base", "sub", "total")})
        if items:
            money = _all_money(ps, items)
    totals = _total(ps, money, kind.value)
    taxes = _taxes(money, totals[0].value if totals else None)
    adjust = {}
    for m in money:
        if m.kind in ADJUST and m.value:
            old = adjust.get(m.kind)
            if old is None or abs(old.part.box[1] - m.part.box[1]) < old.part.piece.height and m.part.box[0] > old.part.box[0]:
                adjust[m.kind] = Found(m.value, m.part, 1.)

    regs = [(n, part) for p in ps for n, part in reg_numbers(p)]
    regs.sort(key=lambda r: (-bool(re.search("登録", "".join(q.plain for q in [r[1].piece, *_row_left(r[1].piece, ps)[:1]]))), r[1].piece.page))
    recipients = _recipient(ps)
    issuers = _issuer(ps, recipients[0] if recipients else None, regs, items, kind.value)
    fields: dict[str, Found] = {}

    def put(name: str, found: list[Found]):
        if found:
            found[0].others = found[1:6]
            fields[name] = found[0]
    put("reg_no", [Found(n, part, 1.) for n, part in regs])
    put("recipient", recipients)
    put("issuer", issuers)
    put("total", totals)

    inside = {id(p) for p in ps if table and items and any(it.page == p.page and it.box[1] <= p.mid[1] <= it.box[3] for it in items)}
    free = [p for p in ps if id(p) not in inside]
    due = [Found(v.isoformat(), part, fit, []) for fit, v, part, _ in _near_label(free, DUE, dates)]
    when: list[Found] = []
    for weight, pattern in ((3, DATE_GOOD.get(kind.value, DATE_ANY)), (2, DATE_ANY)):
        when += [Found(v.isoformat(), part, weight + fit) for fit, v, part, _ in _near_label(free, pattern, dates, DATE_BAD)]
    for p in free:
        for v, part in dates(p):
            left = "".join(q.plain for q in _row_left(p, ps)[:1])
            around = p.plain[max(0, part.start - 8):part.start] + p.plain[part.end:part.end + 3] + (left if len(left) < 10 else "")
            if not re.search(DATE_BAD, around):
                when.append(Found(v.isoformat(), part, 1.5 - p.page - part.box[1] / max(1, pages[0].image.height)))
    unique: dict = {}
    for f in sorted(when, key=lambda f: -f.score):
        unique.setdefault(f.value, f)
    put("date", list(unique.values()))
    if "date" in fields:
        d = date.fromisoformat(fields["date"].value)
        if not due:
            due = [Found(v.isoformat(), part, fit) for fit, v, part, _ in _near_label(free, DUE, lambda p: dates(p, d.year, d.month))]
    for p in free:          # 「12月28日までにお振り込みください」
        if not due and re.search(r"までに.{0,8}(?:振(?:り)?込|支払)", p.plain):
            d = date.fromisoformat(fields["date"].value) if "date" in fields else None
            due = [Found(v.isoformat(), part, .8) for v, part in dates(p, d.year if d else None, d.month if d else None)[-1:]]
    put("due", due)

    numbers = []

    def read_number(p: Piece):
        out = []
        for m in re.finditer(r"[A-Za-z0-9](?:(?!N[oO]\.)[A-Za-z0-9])*(?:[-_/.][A-Za-z0-9]+)*", p.plain):
            t = m[0]
            if re.search(r"\d", t) and len(t) >= 2 and not re.fullmatch(r"[Tt]\d{13}|No\.?|\d{1,2}|0\d{1,4}-\d{1,4}-\d{3,4}", t) and not (dates(p) and re.fullmatch(r"20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}", t)) and p.plain[m.end():m.end() + 1] not in ("円", "年", "月", ","):
                t = re.sub(r"^(?:No\.?|NO\.?)", "", t)
                start = m.end() - len(t)
                front = re.search(r"第?[一-龠]{1,5}第?[-‐]?$|第$", p.plain[:start])          # 電工-0826, 桐労発第126号
                if front and not re.search(r"(?:番号|伝票|注文|請求|納品|発注|領収|見積|管理)$", front[0].rstrip("第-")):
                    start = front.start()
                elif p.plain[start - 1:start] == "第":
                    start -= 1
                end = m.end() + (p.plain[m.end():m.end() + 1] == "号")
                out.append((p.plain[start:end], p.part(start, end)))
        return out
    for weight, pattern in NUMBER:
        numbers += [Found(v, part, weight + fit - 2 * bool(re.search(r"[ぁ-ん]|貴社|相殺", label.plain[:label.plain.find(v)] if v in label.plain else label.plain[:12])) - part.box[1] / max(1, pages[0].image.height) - part.piece.page) for fit, v, part, label in _near_label(free, pattern, read_number, NOT_NUMBER if kind.value != "注文書" else NOT_NUMBER.replace("|注文(?:書)?番号|貴注番", "")) if not reg_numbers(part.piece)]
    top = pages[0].image.height * .35
    for p in free:          # a number that stands alone near the title
        m = re.fullmatch(r"(?:[A-Z]{1,5}[-_]?\d{2,}(?:[-_/]\w+)*|(?:[一-龠]{1,6})?第?\d[\d-]*号|\d{2,6}-\d{2,6})", p.plain)
        if m and p.page == 0 and p.box[1] < top and not re.match(r"TEL|FAX", p.plain) and not re.search(ADDRESS, "".join(q.plain for q in _row_left(p, ps)[:1])):
            numbers.append(Found(p.plain, p.part(0, len(p.plain)), .8))
    unique = {}
    for f in sorted(numbers, key=lambda f: -f.score):
        unique.setdefault(f.value, f)
    put("number", list(unique.values()))
    source = "text" if all(p.source == "text" for p in pages) else "ocr"
    return Paper(kind, fields, taxes, items, _bank(ps), adjust, source, ps)
