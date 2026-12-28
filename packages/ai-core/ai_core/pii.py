"""Rule-based PII masking for Japanese and English text (the English rules are in pii_en.py).

Copied from the author's own medical demo and extended: names, addresses and old dates are now also
found without a label such as 「氏名：」.

Everything that is sent to an LLM goes through :func:`mask` first.
Pure Python + regex, no external calls, no heavy NLP models.

The rules are a safety net, not a guarantee: they prefer masking a little too
much over letting personal data through.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import pii_en, words_en

# --------------------------------------------------------------------------- #
# Types
# --------------------------------------------------------------------------- #
NAME = "name"
PHONE = "phone"
EMAIL = "email"
POSTAL = "postal"
ADDRESS = "address"
BIRTH = "birth"
ID_NUMBER = "id"
MY_NUMBER = "national"

PLACEHOLDERS: dict[str, str] = {
    NAME: "［氏名］",
    PHONE: "［電話］",
    EMAIL: "［メール］",
    POSTAL: "［郵便番号］",
    ADDRESS: "［住所］",
    BIRTH: "［生年月日］",
    ID_NUMBER: "［番号］",
    MY_NUMBER: "［個人番号］",
}
PLACEHOLDERS_EN: dict[str, str] = {NAME: "[name]", PHONE: "[phone]", EMAIL: "[email]", POSTAL: "[postcode]", ADDRESS: "[address]",
                                   BIRTH: "[date of birth]", ID_NUMBER: "[number]", MY_NUMBER: "[national number]"}

# Lower number = wins when two detections overlap.
_PRIORITY: dict[str, int] = {
    EMAIL: 0,
    MY_NUMBER: 1,
    ID_NUMBER: 2,
    PHONE: 3,
    POSTAL: 4,
    BIRTH: 5,
    ADDRESS: 6,
    NAME: 7,
}


@dataclass(frozen=True)
class Span:
    """One detection. Positions refer to the ORIGINAL text."""

    start: int
    end: int
    type: str
    placeholder: str


@dataclass
class MaskResult:
    masked_text: str
    counts: dict[str, int] = field(default_factory=dict)
    spans: list[Span] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


# --------------------------------------------------------------------------- #
# Normalization (1 character -> 1 character, so positions stay aligned)
# --------------------------------------------------------------------------- #
_NORMALIZE_MAP = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}  # full-width ASCII
_NORMALIZE_MAP.update(
    {
        0x3000: 0x20,  # full-width space
        0x2010: 0x2D,  # hyphen
        0x2011: 0x2D,
        0x2012: 0x2D,
        0x2013: 0x2D,  # en dash
        0x2014: 0x2D,  # em dash
        0x2015: 0x2D,
        0x2212: 0x2D,  # minus sign
        0xFF70: 0x2D,  # half-width katakana long vowel, often typed as a hyphen
    }
)


def normalize(text: str) -> str:
    """Full-width digits/letters/hyphens -> half-width. Length is preserved."""
    return text.translate(_NORMALIZE_MAP)


# --------------------------------------------------------------------------- #
# Simple patterns (applied to the normalized text)
# --------------------------------------------------------------------------- #
_KANJI = r"一-龥々〆ヶ"
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")

_RE_PHONE = re.compile(
    r"(?<![\dA-Za-z\-])"
    r"(?:0\d{1,4}-\d{1,4}-\d{3,4}|0\d{1,4}\(\d{1,4}\)\d{3,4}|\(0\d{1,4}\)\d{1,4}-\d{3,4}|0\d{9,10})"
    r"(?![\d\-])"
)
# 「+81 90-1234-5678」「090 1234 5678」, and mobile numbers of mainland China
_RE_PHONE_OTHER = re.compile(
    r"\+81[ \-]?\(?0?\)?\d{1,4}[ \-]?\d{1,4}[ \-]?\d{3,4}(?!\d)|(?<![\dA-Za-z\-])0[5789]0[ .]\d{4}[ .]\d{4}(?!\d)"
    r"|(?:\+?86[ \-]?)?(?<![\dA-Za-z\-])1[3-9]\d[ \-]?\d{4}[ \-]?\d{4}(?![\d\-])"
)

_RE_MY_NUMBER = re.compile(r"(?<![\dA-Za-z\-])\d{4}[ \-]?\d{4}[ \-]?\d{4}(?![\d\-])")

_RE_POSTAL = re.compile(r"〒 ?\d{3}-?\d{4}(?!\d)|(?<![\dA-Za-z\-])\d{3}-\d{4}(?![\d\-])")

# Labels that announce a personal identifier. A bare 「番号」 is accepted too, except
# after words that make it a non-personal number (資産番号, 型番号, 内線番号 ...).
_RE_ID_NUMBER = re.compile(
    r"(?:被保険者番号|保険者番号|保険証番号|保険証の番号|患者ID|患者番号|カルテ番号|診察券番号|利用者番号|"
    r"個人番号|マイナンバー|記号|"
    r"(?<!資産)(?<!型)(?<!製造)(?<!機器)(?<!管理)(?<!注文)(?<!内線)(?<!電話)(?<!郵便)(?<!記録)"
    r"(?<!受付)(?<!伝票)(?<!部品)(?<!ロット)(?<!シリアル)(?<!整理)(?<!問い合わせ)番号)"
    r"(?:は|が)?[:： \t]{0,3}"
    r"(?P<value>(?=[A-Za-z\-]*\d)[A-Za-z0-9][A-Za-z0-9\-]{0,19})"
)

_ERA = r"(?:明治|大正|昭和|平成|令和)"
# Era dates up to Heisei are in the past by definition -> treated as a birth date.
_RE_BIRTH_ERA_OLD = re.compile(r"(?:明治|大正|昭和|平成)(?:\d{1,2}|元)年\d{1,2}月\d{1,2}日")
_RE_DATE_ANY = re.compile(
    rf"(?:{_ERA}(?:\d{{1,2}}|元)年\d{{1,2}}月\d{{1,2}}日"
    r"|(?<!\d)(?:19|20)\d{2}(?:年\d{1,2}月\d{1,2}日|[/\-.]\d{1,2}[/\-.]\d{1,2}(?!\d)))"
)
# An old date without a label is treated as a birth date too, unless it is clearly the date of a rule or a company.
_RE_OLD_WESTERN = re.compile(
    r"(?<!\d)(?:19\d{2}|200\d|201[0-2])(?:年\d{1,2}月\d{1,2}日|[/\-.]\d{1,2}[/\-.]\d{1,2}(?!\d))")
_RE_NOT_BIRTH = re.compile(r"制定|施行|改[定訂正]|設立|創[業立]|発[行効足]|適用|開[始業設]|締結|付け?(?=[^\w]|$)")
_RE_BIRTH_BEFORE = re.compile(r"(?:生年月日|誕生日|生まれ|お生まれ|DOB|dob)[^\n。]{0,6}$")
_RE_BIRTH_AFTER = re.compile(r"^ ?(?:生まれ|生\b|生(?=[)）\s、。]|$))")

_PREFECTURES = (
    "北海道|東京都|京都府|大阪府|"
    "(?:青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|神奈川|新潟|富山|石川|福井|山梨|長野|"
    "岐阜|静岡|愛知|三重|滋賀|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|山口|徳島|香川|愛媛|高知|福岡|"
    "佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄)県"
)
_ADDR_CHARS = rf"{_KANJI}ァ-ヴー"
_ADDR_NUMBER = r"\d{1,4}(?:丁目|番地|-)(?:\d{1,4}(?:番地|番|号|-)?){0,3}"
_RE_ADDRESS = re.compile(
    rf"(?:(?:{_PREFECTURES})(?:[{_ADDR_CHARS}ぁ-ん]{{1,8}}?[市区郡町村]){{1,3}}"
    rf"|[{_ADDR_CHARS}ぁ-ん]{{1,6}}?[市区郡](?:[{_ADDR_CHARS}]{{1,6}}?[区町村]){{0,2}})"
    rf"[{_ADDR_CHARS}のが]{{0,12}}?{_ADDR_NUMBER}"
    # with a prefecture in front, any place name is accepted (「神奈川県横浜市西区みなとみらい2-3-1」)
    rf"|(?:{_PREFECTURES})[{_ADDR_CHARS}ぁ-ん]{{2,24}}?{_ADDR_NUMBER}"
)

# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #
_RE_HONORIFIC = re.compile(r"様|さん|氏(?!名)|殿")
_RE_KANJI_CHAR = re.compile(rf"[{_KANJI}]")
_RE_HIRAGANA = re.compile(r"[ぁ-ん]")
_RE_KATAKANA = re.compile(r"[ァ-ヴー]")

# Words that are a role / relation, not a name (「患者さん」「ご家族様」「担当者様」...).
_ROLE_WORDS = (
    "患者", "利用者", "家族", "担当者", "担当", "看護師", "医師", "薬剤師", "先生", "部長", "課長",
    "係長", "社長", "主任", "所長", "院長", "上長", "上司", "長女", "長男", "次女", "次男", "三女",
    "三男", "息子", "旦那", "主人", "母親", "父親", "祖母", "祖父", "両親", "本人", "職員", "社員",
    "業者", "取引先", "関係者", "責任者", "管理者", "各位", "得意先", "病院", "施設", "代表", "同僚",
    "一人", "二人", "一行", "夫婦", "団体", "法人", "御社", "貴社", "苦労", "世話", "馳走", "皆々",
    "連絡先", "連絡者", "氏名", "名前", "訪問先", "お客",
)
_ROLE_SORTED = tuple(sorted(_ROLE_WORDS, key=len, reverse=True))
# Single kanji that are a role when they stand alone before an honorific (「奥様」「娘さん」).
_SINGLE_ROLE = set("皆客奥娘母父兄姉弟妹孫嫁婿妻夫子嬢姫名方誰某俺僕私君陰")
# Common words that merely end in an honorific character (「仕様」「同様」「彼氏」「神殿」).
_STOP_COMPOUNDS = {
    "仕様", "多様", "同様", "模様", "一様", "異様", "有様", "何様", "貴様", "神様", "仏様", "王様",
    "殿様", "左様", "逆様", "各様", "両様", "別様", "今様", "彼氏", "源氏", "摂氏", "華氏", "某氏",
    "両氏", "同氏", "諸氏", "平氏", "杜氏", "神殿", "宮殿", "本殿", "拝殿", "御殿", "貴殿", "湯殿",
    "沈殿", "社殿", "正殿",
}
_DEPT_SUFFIX = set("部課係室科所店社院会")
# Frequent surnames: used where a name must be recognized without an honorific.
_SURNAMES = frozenset(
    "佐藤 鈴木 高橋 田中 伊藤 渡辺 渡邊 山本 中村 小林 加藤 吉田 山田 佐々木 山口 松本 井上 木村 斎藤 "
    "斉藤 齋藤 清水 山崎 森 池田 橋本 阿部 石川 山下 中島 石井 小川 前田 岡田 長谷川 藤田 後藤 近藤 "
    "村上 遠藤 青木 坂本 福田 太田 西村 藤井 金子 岡本 藤原 三浦 中野 中川 原田 松田 竹内 小野 田村 "
    "中山 和田 石田 森田 上田 原 内田 柴田 酒井 宮崎 横山 高木 安藤 宮本 大野 小島 谷口 工藤 今井 "
    "高田 増田 丸山 杉山 村田 大塚 新井 小山 平野 藤本 河野 上野 野口 武田 松井 千葉 岩崎 菅原 木下 "
    "久保 佐野 野村 松尾 市川 菊地 菊池 杉本 古川 大西 島田 水野 桜井 高野 渡部 吉川 山内 西田 飯田 "
    "西川 小松 北村 安田 五十嵐 川口 平田 関 中田 久保田 服部 東 岩田 土屋 川崎 福島 本田 辻 樋口 "
    "秋山 田口 永井 山中 中西 吉村 川上 石原 大橋 松岡 馬場 浜田 森本 星野 矢野 浅野 大久保 松下 "
    "吉岡 小池 野田 荒木 大谷 内藤 松浦 熊谷 黒田 尾崎 永田 川村 望月 田辺 松村 荒井 堀 大島 平井 "
    "早川 西山 広瀬 岡崎 本間 林 堤 谷 泉 岡 星 柳 菅 岸 浜 沢 滝 橘 榊 楠 境 畑 梅 桂 南 西 北".split()
)
_SINGLE_SURNAMES = frozenset(s for s in _SURNAMES if len(s) == 1)
_SURNAME_SORTED = tuple(sorted(_SURNAMES, key=len, reverse=True))

# Kanji that can be part of a name (honorific characters excluded).
_NAME_KANJI = "一-\u69d7\u69d9-\u6bbe\u6bc0-龥々"  # all kanji except 様 (U+69D8) and 殿 (U+6BBF)
_NAME_BODY = rf"[{_NAME_KANJI}]{{1,4}}(?: ?[{_NAME_KANJI}]{{1,4}}| ?[ァ-ヴー]{{2,3}}(?![ァ-ヴー]))?"
# 「氏名：山田 太郎」 — a label with a colon is a strong signal.
_RE_NAME_LABEL_COLON = re.compile(
    r"(?:氏名|姓名|お?名前|患者名|患者氏名|利用者名|担当者名|担当者|担当|患者|利用者|連絡者|ご?家族|申請者|報告者)"
    rf" ?[:：] ?(?P<name>{_NAME_BODY})"
)
# 「患者 山田花子が」 — label + space, accepted only when it starts with a known surname.
_RE_NAME_LABEL_SPACE = re.compile(
    rf"(?:患者|利用者|担当者|担当|氏名) +(?P<name>{_NAME_BODY})"
)


# 「田中太郎」 without a label or an honorific: a frequent surname followed by something that ends like a given name,
# or 4-5 kanji that end in a character which is typical for given names (「石田健太郎」).
_GIVEN_END = ("郎子美介也太香恵之樹斗翔輝一二三平雄夫男彦人志司明博浩誠健剛修進勇隆豊実守勝清茂正弘稔豪淳純潤亮諒涼翼蓮陽葵凛花華"
              "菜奈那乃里理莉梨絵江枝代世加佳織衣依音央真麻希紀貴輔祐佑裕優悠結愛咲桜楓沙紗智知友朋典憲徳則規伸信慎晋晴春夏秋海空"
              "大拓匠匡崇孝航洋宏寛広幸行久仁義良吉善和康靖泰哲徹敏俊敦篤昭彰章晃光充満聡慧悟暁元基治次継嗣秀英栄瑛衛重繁成政雅昌"
              "暢直尚忠保穂歩武猛毅龍竜琉瑠璃玲鈴澪雫雪月星心生")
_STRONG_END = "郎子美介也香恵之樹斗輔彦雄夫男織菜奈乃莉"
_KANA_GIVEN = ("さくら|ひなた|あおい|ひかり|あかり|かおり|ゆかり|みどり|めぐみ|のぞみ|まなみ|なおみ|ひろみ|あゆみ|くみこ|さおり|しおり|はるか|"
               "ほのか|まどか|みゆき|ゆうこ|ようこ|けいこ|ゆみこ|まさし|たかし|ひろし|つよし|まこと|さとし|あきら|いずみ|まゆみ|ともみ|えみ|ゆい|"
               "りん|れん")
_NOT_NAME = re.compile(
    r"大学|高校|学園|支店|支社|本店|工場|商店|第[一二三]|方面|地[方区域]|空港|製|電[気機子]|"
    r"菓子|原子|[女男]子|椅子|帽子|調子|様子|分子|団子|親子|冊子|障子|[種粒量因]子|遺伝子|丈夫|工夫|賛美|優美|甘美|街路樹|果樹|葉樹|"
    r"[紹媒仲厄]介|芳香|知恵|[長次三]男|課長|部長|会議|平成|令和|昭和|[一二三四五六七八九十正今来先]月|年|[一二三]人")
_RE_BARE_NAME = re.compile(
    rf"(?<![{_KANJI}])(?:"
    rf"(?:{'|'.join(s for s in _SURNAME_SORTED if len(s) > 1)}) ?"
    rf"(?:[{_NAME_KANJI}]{{0,2}}[{_GIVEN_END}](?![{_KANJI}ァ-ヴー])|(?:{_KANA_GIVEN})(?![ぁ-ん]{{4}})|[ァ-ヴー]{{2,3}}(?![{_KANJI}ァ-ヴー]))"
    rf"|(?:{'|'.join(_SINGLE_SURNAMES)}) ?[{_NAME_KANJI}]{{1,2}}[{_STRONG_END}](?![{_KANJI}ァ-ヴー])"
    rf"|[{_NAME_KANJI}]{{1,3}} [{_NAME_KANJI}]{{1,2}}[{_STRONG_END}](?![{_KANJI}ァ-ヴー])"
    rf"|[{_NAME_KANJI}]{{3,4}}[{_STRONG_END}](?![{_KANJI}ァ-ヴー]))"
)


def _is_kanji(ch: str) -> bool:
    return bool(_RE_KANJI_CHAR.match(ch))


def _run_back(text: str, end: int, pattern: re.Pattern[str], limit: int) -> int:
    """Start index of the run of characters matching *pattern* that ends at *end*."""
    start = end
    while start > 0 and end - start < limit and pattern.match(text[start - 1]):
        start -= 1
    return start


def _strip_roles(run: str) -> str:
    """Cut a kanji run after the last role word in it (「患者山田花子」 -> 「山田花子」)."""
    cut = 0
    for word in _ROLE_SORTED:
        idx = run.rfind(word)
        if idx >= 0:
            cut = max(cut, idx + len(word))
    return run[cut:]


def _starts_with_surname(name: str) -> bool:
    return any(name.startswith(s) for s in _SURNAME_SORTED)


def _name_before_honorific(norm: str, h_start: int, honorific: str) -> tuple[int, int] | None:
    """Return (start, end) of a personal name that ends right before an honorific."""
    end = h_start
    if end == 0:
        return None
    last = norm[end - 1]

    # --- kana given name after a kanji surname: 「山田ハナ様」「鈴木 さくらさん」
    if _RE_KATAKANA.match(last) or _RE_HIRAGANA.match(last):
        is_kata = bool(_RE_KATAKANA.match(last))
        kana_start = _run_back(norm, end, _RE_KATAKANA if is_kata else _RE_HIRAGANA, 8)
        kana_len = end - kana_start
        if not 2 <= kana_len <= 3:
            return None
        gap = kana_start
        if gap > 0 and norm[gap - 1] == " ":
            gap -= 1
        k_start = _run_back(norm, gap, _RE_KANJI_CHAR, 8)
        surname = _strip_roles(norm[k_start:gap])
        if not surname or len(surname) > 4:
            return None
        # Hiragana runs are usually grammar (「社員のみなさん」), so require a known surname.
        if not is_kata and surname not in _SURNAMES:
            return None
        if is_kata and surname not in _SURNAMES and len(surname) < 2:
            return None
        return gap - len(surname), end

    if not _is_kanji(last):
        return None

    # --- kanji run right before the honorific
    run_start = _run_back(norm, end, _RE_KANJI_CHAR, 12)
    run = norm[run_start:end]
    if run[-1] + honorific[0] in _STOP_COMPOUNDS and run not in _SURNAMES:
        return None
    if any(run.endswith(word) for word in _ROLE_WORDS):
        return None
    name = _strip_roles(run)
    if not name:
        return None
    if len(name) > 6:
        name = name[-4:]
    start = end - len(name)

    # --- optional 「姓 名」 with a space in between
    if start == run_start and start > 0 and norm[start - 1] == " " and len(name) <= 3:
        prev_end = start - 1
        prev_start = _run_back(norm, prev_end, _RE_KANJI_CHAR, 8)
        prev = _strip_roles(norm[prev_start:prev_end])
        if (
            prev
            and len(prev) <= 3
            and prev[-1] not in _DEPT_SUFFIX
            and not (len(prev) == 1 and prev in _SINGLE_ROLE)
            and (prev in _SURNAMES or len(name) <= 2)
        ):
            return prev_end - len(prev), end

    if len(name) == 1:
        if name in _SINGLE_ROLE or name not in _SINGLE_SURNAMES:
            return None
    return start, end


def _find_names(norm: str) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for m in _RE_HONORIFIC.finditer(norm):
        hit = _name_before_honorific(norm, m.start(), m.group())
        if hit:
            found.append(hit)
    for m in _RE_NAME_LABEL_COLON.finditer(norm):
        name = m.group("name")
        if not any(name.startswith(w) or name.endswith(w) for w in _ROLE_WORDS):
            found.append(m.span("name"))
    for m in _RE_NAME_LABEL_SPACE.finditer(norm):
        if _starts_with_surname(m.group("name")):
            found.append(m.span("name"))
    found += [m.span() for m in _RE_BARE_NAME.finditer(norm)
              if not _NOT_NAME.search(m.group()) and not any(m.group().endswith(w) for w in _ROLE_WORDS)]
    return found


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def _candidates(norm: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    out += [(m.start(), m.end(), EMAIL) for m in _RE_EMAIL.finditer(norm)]
    out += [(m.start(), m.end(), MY_NUMBER) for m in _RE_MY_NUMBER.finditer(norm)]
    out += [(*m.span("value"), ID_NUMBER) for m in _RE_ID_NUMBER.finditer(norm)]
    for m in _RE_PHONE.finditer(norm):
        digits = sum(ch.isdigit() for ch in m.group())
        if 10 <= digits <= 11:
            out.append((m.start(), m.end(), PHONE))
    out += [(m.start(), m.end(), PHONE) for m in _RE_PHONE_OTHER.finditer(norm)]
    out += [(m.start(), m.end(), POSTAL) for m in _RE_POSTAL.finditer(norm)]
    out += [(m.start(), m.end(), BIRTH) for pattern in (_RE_BIRTH_ERA_OLD, _RE_OLD_WESTERN) for m in pattern.finditer(norm)
            if not _RE_NOT_BIRTH.search(norm[max(0, m.start() - 6) : m.start()] + " " + norm[m.end() : m.end() + 6])]
    for m in _RE_DATE_ANY.finditer(norm):
        before = norm[max(0, m.start() - 12) : m.start()]
        after = norm[m.end() : m.end() + 4]
        if _RE_BIRTH_BEFORE.search(before) or _RE_BIRTH_AFTER.search(after):
            out.append((m.start(), m.end(), BIRTH))
    out += [(m.start(), m.end(), ADDRESS) for m in _RE_ADDRESS.finditer(norm)]
    out += [(s, e, NAME) for s, e in _find_names(norm)]
    return out + pii_en.candidates(norm)


def find_spans(text: str) -> list[Span]:
    """Detect personal data. Returns non-overlapping spans sorted by position."""
    if not text:
        return []
    norm = normalize(text)
    ranked = sorted(set(_candidates(norm)), key=lambda c: (_PRIORITY[c[2]], c[0], -(c[1] - c[0])))
    taken: list[tuple[int, int, str]] = []
    for start, end, kind in ranked:
        if start >= end:
            continue
        if all(end <= s or start >= e for s, e, _ in taken):
            taken.append((start, end, kind))
    taken.sort()
    words = PLACEHOLDERS_EN if words_en.is_english(text) else PLACEHOLDERS
    return [Span(s, e, kind, words[kind]) for s, e, kind in taken]


def mask(text: str) -> MaskResult:
    """Replace personal data with typed placeholders such as 「［氏名］」 or "[name]", in the language of the text.

    Idempotent: masking an already masked text changes nothing.
    """
    text = text or ""
    spans = find_spans(text)
    parts: list[str] = []
    counts: dict[str, int] = {}
    pos = 0
    for span in spans:
        parts.append(text[pos : span.start])
        parts.append(span.placeholder)
        counts[span.type] = counts.get(span.type, 0) + 1
        pos = span.end
    parts.append(text[pos:])
    return MaskResult(masked_text="".join(parts), counts=counts, spans=spans)
