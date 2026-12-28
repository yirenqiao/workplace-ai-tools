"""Emergencies: found by fixed rules, answered by fixed cards that people wrote. AI never answers them.

The local model may read the text as well, but it can only raise an alarm, never cancel one.
A false alarm costs a phone call, a missed one costs an incident, so the rules lean towards the alarm.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

CARDS = json.loads((Path(__file__).resolve().parent / "urgent_cards.json").read_text(encoding="utf-8"))
KINDS = tuple(CARDS)

# Every rule is a list of word groups that all have to occur somewhere in the text, in any order.
# People in a hurry do not write in the order that a longer pattern would expect.
_OOPS = r"しまい|しまっ|ちゃ(?:っ|い)|じゃっ|ちまっ|間違え|まちがえ|間違っ|誤って|うっかり|よく見たら|よく見ると|あとで|後で|後から|気づいた"
_THING = (r"スマ(?:ー)?ト?フォン|スマホ|携帯|アイフォン|iPhone|タブレット|iPad|端末|ノートPC|ノートパソコン|PC|パソコン|USB|SDカード|ハードディスク|社員証|入館証|IDカード|名札|"
          r"セキュリティカード|カードキー|鍵|カギ|カバン|鞄|かばん|バッグ|リュック|名簿|書類|契約書|手帳|封筒|ファイル(?:を|も)?(?:電車|車|店)")
_GONE = (r"(?:なく|無く|失く)し(?:た|て|ました|ちゃ)|失くな|紛失し|落とし(?:た|て|ました|ちゃ|たかも)|置き忘れ|置いてき|置きっぱ|忘れてき|忘れて(?:しま|降り|帰|来)|忘れちゃ|忘れました|見当た|"
         r"(?:が|も|は|、)(?:どこにも)?見つから|盗ま|盗難|盗られ|取られ|持って(?:いか|行か)れ|すられ|ひったくり|どこ(?:か)?に(?:も)?(?:いっ|行っ|ない|ありません)|(?:カバン|鞄|机|ポケット)に(?:入って)?ない")
_ODD = (r"不審|怪し|あやし|変な|変でし|変だ|おかしな|見覚えのない|身に覚えのない|心当たりのない|見たことのない|見たことない|知らない(?:人|相手|会社|アドレス|差出人|ところ|番号|メアド)|詐欺|フィッシング|なりすまし|偽|にせ|"
        r"名乗|装っ|騙|本物")
_MAIL = r"メール|添付|リンク|URL|サイト|SMS|ショートメッセージ|ショートメール|ログイン画面|サインイン画面|QRコード"
_CLICKED = (r"開い(?:た|て|ちゃ)|開け(?:た|て|ちゃ)|(?:開|空)けて|クリック|タップ|押し(?:た|て|ちゃ)|踏ん|入力し|入れ(?:た|て|ちゃ|ろ)|打(?:っ|ち)|実行し|ダウンロードし|有効化")
_SEND = r"送(?:っ|信|付|りつけ|ちゃ|りま)|貼(?:っ|り)|共有|公開|アップ|投稿|FAX|ファックス|渡し|届い|見え|見られ|閲覧|開ける|転送"
_WRONG = (r"別の(?:人|会社|お客|客|取引先|相手|方|宛先|部署)|違う(?:人|会社|お客|客|取引先|相手|方|宛先|部署|番号)|知らない(?:人|会社|相手|方|ところ)|関係(?:の)?ない(?:人|会社|方|部署|相手)|他社|"
          r"全社員|社外(?:の人|秘)?|外部|だれでも|誰でも|ネットで|辞めた(?:人|方)|退職(?:した|者)|競合|別人|同姓|宛先")
_PRIVATE = (r"個人情報|顧客(?:情報|名簿|リスト|データ)|名簿|機密|社外秘|給与|給料|賞与|人事|評価|履歴書|保険証|免許証|マイナンバー|診断|病歴|原価|見積|契約書|住所録|連絡先一覧|口座|カード番号|社内資料|パスワード(?:一覧|表)")
_LOGIN = r"ログイン|サインイン|承認|認証|確認コード|ワンタイム|アカウント|復旧用|パスワード(?:が|を)?(?:変更|変わ)|履歴|自動で?転送|転送(?:設定|される|され)|請求"
_NOT_ME = (r"(?:自分|私|僕|俺|本人)(?:は|で(?:は|も)?)[^。]{0,10}(?:何も|して(?:い)?ない|して(?:い|お)?り?ません|やって(?:い)?ない)|(?:身に)?覚え(?:が|の|は)?な|見覚えのない|心当たり(?:が|の|は)?な|知らない(?:番号|場所|国|端末|機器|アドレス|人)|"
           r"見たことの?ない|して(?:い)?ないのに|設定して(?:お|い)?り?ません|休んで|夜中|深夜|海外|外国|勝手に|乗っ取|何(?:回|度)も(?:来|届)|誰かが|だれかが")
_MANY = (r"全員|全社|みんな|皆(?!様)|全部|だれも|誰も|まるごと|丸ごと|ごと|(?:私|自分|1人|一人)だけ(?:じゃ|では)な|(?:他|ほか|周り|隣)の(?:人|席|課|部)も|複数|一斉|(?:フロア|支店|営業所|事務所|工場|店舗|本社|倉庫|\d階)(?:の)?(?:全体|全員|中|みんな|人たち|が|で)")
_DOWN = (r"つなが(?:ら|りま|って(?:い)?な)|繋が(?:ら|りま|って(?:い)?な)|使え(?:な|ま|ず)|見(?:え|られ)(?:な|ませ)|止ま|落ち(?:て|ま|た)|開(?:け|か)(?:な|ま)|ダウン|入れ(?:な|ま)|届か|送れ(?:な|ま)|だめ|ダメ|駄目|死んで|動か(?:な|ず|ま)|"
         r"応答(?:が|し)な|真っ暗|仕事にならない|業務が(?:でき|止)")

_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("malware", (r"ウイルス(?:に|が|を)?.{0,8}(?:感染|検出|かかっ|入っ|見つか)|ウィルス.{0,8}(?:感染|検出|かかっ)|マルウェア|ランサム|身代金|脅威.{0,6}(?:検出|見つか)|遠隔操作(?:され|させ|を(?:許|され))|中(?:了|毒)?病毒|勒索|"
                 r"\b(?:virus|malware|ransomware)\b(?! scan| definition| software update)",)),
    ("malware", (r"警告|感染|サポート(?:センター|窓口|に電話)?|脅威|アラート", r"鳴|ピーピー|大音量|電話しろ|電話(?:して|する|を)|(?:消え|閉じられ)(?:な|ま)|何(?:回|度)も出", r"画面|表示|ポップアップ|音")),
    ("malware", (r"勝手に", r"マウス|カーソル|文字が(?:打|入)|ウィンドウ|画面が(?:動|開)|操作され|アプリが(?:開|入)|ソフトが(?:開|入)")),
    ("malware", (r"拡張子|ファイル", r"暗号化|脅迫|ビットコイン|お金を(?:払|要)|支払(?:え|わ)|(?:全部|ぜんぶ|みんな|すべて|一斉に).{0,12}(?:読めな|開けな|変わ)|見慣れない(?:名前|拡張子)")),
    ("malware", (r"拾った|落ちていた|もらった|届いた", r"USB", r"挿し|差し|つない|開い")),
    ("malware", (r"黒い画面|真っ黒の画面|見慣れない(?:画面|ソフト|アプリ)", r"一瞬|勝手|それから|その後|重(?:い|く)")),
    ("leak", (r"誤送信|漏(?:えい|洩|れてしま)|情報が?流出|误发|发错|泄露|泄漏|sent.{0,24}(?:wrong (?:person|address|customer|company)|by mistake)|(?:data|information) (?:leak|breach)|leaked",)),
    ("leak", (_SEND, _WRONG, _OOPS + "|" + _PRIVATE)),
    ("leak", (_SEND, _PRIVATE, _OOPS + r"|まずく|やば|(?:全員|みんな|社員|他の人)(?:から|に|が)")),
    ("leak", (r"BCC", r"TO|CC|宛先", _SEND + r"|入れ", _OOPS)),
    ("phishing", (_ODD, _MAIL)),
    ("phishing", (_MAIL, _CLICKED, _OOPS + r"|アプリ(?:を)?入れ")),
    ("phishing", (r"迷惑メール|ショートメッセージ|SMS|ショートメール", r"荷物|再配達|配達|口座|支払|未納|当選|アカウント(?:が|を)")),
    ("phishing", (r"パスワード|ID|暗証番号|カード番号", r"入力|入れ|打(?:っ|ち)|教え", _OOPS, r"サイト|画面|ページ|電話|メール|相手")),
    ("phishing", (r"(?:可疑|奇怪|钓鱼|诈骗).{0,6}(?:邮件|链接|短信|网站)|(?:suspicious|phishing|scam|strange|weird).{0,12}(?:e-?mail|link|message|site|attachment)",)),
    ("intrusion", (r"不正(?:アクセス|ログイン|利用)|乗っ取ら|(?:账号|帐号|账户).{0,6}(?:被盗|被黑|异常登录)|hacked|unauthori[sz]ed (?:access|login|sign)|account (?:was )?(?:taken over|compromised)",)),
    ("intrusion", (_LOGIN, _NOT_ME)),
    ("intrusion", (r"(?:私|自分|僕)(?:の|から)[^。]{0,12}メール|送信済み", r"送(?:った|って)?覚えのない|勝手に|送っていない|送ってない|知らないメール")),
    ("lost", (_THING, _GONE)),
    ("lost", (r"(?:手机|电脑|笔记本|平板|U盘|工牌|门禁卡|钥匙|包)", r"丢了|弄丢|不见了|被偷|忘在|找不到|丢失")),
    ("lost", (r"\b(?:phone|laptop|pc|tablet|usb|badge|id card|keys?|bag)\b", r"\b(?:lost|stolen|missing|misplaced|gone|left (?:it|my|the))\b")),
    ("outage", (_MANY, _DOWN)),
    ("outage", (r"大家|所有人|全公司|整个(?:楼层|办公室)|\b(?:everyone|everybody|whole (?:office|floor|company)|nobody|no one)\b", r"连不上|不能用|打不开|断网|connect|offline|down|access|work|internet|network")),
]
_COMPILED = [(kind, [re.compile(p, re.I) for p in groups]) for kind, groups in _RULES]
# Questions about the paperwork or about prevention, not about something that has just happened.
_CALM = re.compile(r"(?:なくした|紛失した|無くした|盗まれた|落とした)(?:とき|時|場合)の?(?:手続|手順|流れ|ルール|連絡先|決まり)|紛失届の(?:様式|用紙|書式|書き方)|見分け方|見分ける|訓練|研修|勉強会|対策を(?:教え|知り)|"
                   r"(?:見つかりました|見つかった|出てきました|戻ってきました)")


def find(text: str, extra: dict[str, list[str]] | None = None) -> dict | None:
    """{"kind", "word"} when the text describes an emergency. ``extra``: words the company added per kind."""
    norm = unicodedata.normalize("NFKC", text or "")
    norm = re.sub(r"[ \t]*\n[ \t]*", " ", norm)
    for kind, words in (extra or {}).items():
        for word in words:
            if word and unicodedata.normalize("NFKC", word).lower() in norm.lower():
                return {"kind": kind, "word": word}
    if _CALM.search(norm) and not re.search(r"しまい|しまっ|ちゃっ|ちゃい", norm):
        return None
    for kind, groups in _COMPILED:
        hits = [p.search(norm) for p in groups]
        if all(hits):
            return {"kind": kind, "word": "・".join(dict.fromkeys(h.group()[:20] for h in hits))}
    return None
