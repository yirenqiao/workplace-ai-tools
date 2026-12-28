"""What counts as evidence for each of the 107 適合基準 of ★3. One line per check, in the order of the official sheet.

These patterns are this program's own reading of the official text. They decide what is shown as a candidate, never whether the
company passes.
"""
from __future__ import annotations

import re
from datetime import date

from . import lifecycle
from .judge import _OTHER_KEYS, NONE, PARTLY, Judge, Material, Result, beside, close, column, either, find, first, ledger, number, practice, rule, yearly
from .reading import DONE, IS, RULE, days, filled, norm

_OFFICER = r"(?:情報)?セキュリティ(?:の|を)?(?:統括|管理|最高)?(?:する)?(?:責任者|役員|担当役員)|統括責任者|統括(?:する)?役員|CISO|最高情報|情報(?:管理|セキュリティ)?(?:統括|総括)|管理責任者|(?:取締役|社長|代表|役員|常務|専務|部長|理事長|施設長|所長)[^。\n]{0,25}(?:統括|責任|任命|充て|あた|兼|務め|とする|指揮)"
_DEPT = r"(?:情報システム|情報企画|情シス|システム|IT|ICT|DX|総務|管理|経営企画|セキュリティ)[^。、\n]{0,10}(?:部|課|室|係|グループ|チーム|担当|委員会|本部)|情シス|事務局|(?:セキュリティ|システム|IT|ICT)(?:の)?(?:担当|推進|委員)|CSIRT|シーサート"
_DUTY = r"責任|権限|役割|任務|統括|承認|決定|指示|策定|推進|管理|対応|教育|周知|監督|担う|担当|行う|務める|掌理|所管|判断|報告"
_ID = r"ユーザー?\s?(?:ID|アカウント)|利用者\s?(?:ID|登録|番号)|アカウント|(?<![A-Za-z])ID(?![A-Za-z])|ログイン情報"
_ADMIN = r"管理者\s?(?:ID|アカウント|権限|用)|特権|root|Administrator|アドミン|admin|管理者として"
_ASK, _YES = r"申請|依頼|届|申し出|申込|起票|連絡票|願|伺い|申し立て|お願い|(?:に|へ)[^。]{0,20}(?:書く|聞く|頼む)", r"承認|許可|決裁|認め|了承|承諾|裁可|OK"
_FW = r"ファイア?ウォ[ー－-]?ル|ルーター|外から中|UTM|ルータ|FW|FortiGate|境界(?:機器|装置)|ゲートウェイ|ネットワーク機器"
_CLOUD = r"クラウド|SaaS|サービス(?:一覧|台帳|リスト)|(?:新しい|契約(?:している)?|使っている)サービス|外部(?:情報)?サービス|外部委託|ASP|ウェブサービス|Webサービス|オンラインサービス|生成AI|外部システム|社外(?:の)?(?:システム|サービス)|利用サービス"
_SECRET = r"機密|秘密|社外秘|重要(?:な)?情報|情報資産|極秘|個人情報|営業秘密|部外秘"
_INC = r"インシデント|セキュリティ事[故件案]|情報(?:漏え?い|漏洩|事故)|事故|緊急(?:時|事態)|異常|ウイルス感染|トラブル"
_TELL = r"周知|通知|お知らせ|掲示|掲載|メール|配布|共有|説明|案内|公開|展開|投稿|回覧|伝え|連絡|アップ"
_DELETE = r"削除|無効|停止|使えなく|取り上げ|回収|止ま|消し(?:て|ま)|抹消|失効|消す|消去|消して|剥奪|解除|はく奪|止め|外す|外し|閉じ|廃止|取り消"
_SOON = r"速やか|直ちに|すぐ|即(?:日|時|座)|当日|同日|その日|最終日|辞める日|\d+\s*(?:営業)?日以内|翌(?:営業)?日|遅滞なく|最終(?:出勤|出社|勤務)日|退職日|までに|\d+\s*時間以内|日付で|時点で"
_PW = r"パスワード|暗証番号|パスコード|PIN|認証|合言葉|ログイン"
_TRAIN = r"教育|訓練|研修|オリエンテーション|オンボーディング|勉強会|講習|eラーニング|e-ラーニング|演習"
_AV = r"ウイルス(?:対策|検査|スキャン|検索)?|マルウェア|ウィルス|アンチウイルス|EDR|Defender|エンドポイント|セキュリティ(?:対策)?ソフト"
_PATCH = r"パッチ|修正プログラム|(?:OS|ソフト|ブラウザ)[^。]{0,8}更新|更新(?:の|を)?(?:適用|当て)|不具合(?:の)?修正|アップデート|更新プログラム|脆弱性|Windows ?Update|セキュリティ更新|ファームウェア|バージョンアップ"
_BACKUP = r"バックアップ|Backup|(?:SSD|HDD|ディスク|NAS)[^。]{0,12}(?:コピー|記録)|(?:毎晩|毎日|毎月|毎週)[^。]{0,12}コピー|複製保管|世代管理|スナップショット|(?:電子)?(?:データ|ファイル)?の?控え(?!室|目|る|て|め)|退避"
_BCP = r"復旧|再開|止まった(?:ら|とき)|止まる|戻す|事業継続|BCP|業務(?:の)?継続|再開|障害"
_DEV = r"ルータ|スイッチ|ファイア?ウォ[ー－-]?ル|UTM|アクセスポイント|無線AP|(?<![A-Za-z])AP(?![A-Za-z])|ネットワーク機器|FortiGate|ONU|VPN装置|ハブ"
_SERVER = r"サーバ|仮想|ハイパーバイザ|ESXi|Hyper-V|NAS|Windows Server|Linux"
_PC = r"パソコン|(?<![A-Za-z])PC(?![A-Za-z])|ノート|デスクトップ|シンクライアント|端末|MacBook|iMac|Mac"
_POLICY = r"(?:情報)?セキュリティ(?:対応|基本|対策)?(?:の|に関する|についての)?(?:方針|ポリシー|宣言|憲章|考え方|約束|基本姿勢)|基本方針"

_MAKER, _OSCOL = r"製造元|メーカー?|メーカ名|機種|型番|製品名|モデル", r"(?<![A-Za-z])OS|オペレーティング|基本ソフト"


def _title(topic: str, needs_text: str = "") -> Judge:
    """A paper of this kind exists: its title or a heading says so, and it holds more than a wish."""
    def run(m: Material) -> dict:
        r = Result(["paper"])
        for draft in (False, True):
            for p in m.papers:
                if p.draft != draft:
                    continue
                for u in p.units:
                    head = norm(f"{p.title} {u.label} {u.head}")
                    if u.kind in ("rule", "contract", "ledger", "notice") and re.search(topic, head, re.I) and (not needs_text or re.search(needs_text, norm(u.text), re.I)):
                        body = [s for s, k in u.sentences if k in (RULE, IS)] or [u.text.split("\n")[0]]
                        r.need["paper"] = True
                        r.add(u, body[0], "paper")
                        if draft:
                            r.say("draft")
                        return close(r)
        return close(r)
    return run


# ---------------------------------------------------------------- judges that need more than words
def _notice(topic: str, also: str = "", within: int = 0) -> Judge:
    """「周知していること」: the notice itself, or a record that it was sent."""
    t, a = re.compile(topic, re.I), re.compile(also or ".", re.I)
    other = _OTHER_KEYS if topic == _PW else None

    def run(m: Material) -> dict:
        r, hits = Result(["told"]), []
        for u in m.units:
            if u.draft or u.kind not in ("notice", "record", "ledger", "rule"):
                continue
            body = norm(u.about())
            if not t.search(body) or not a.search(body) or other and other.search(norm(u.label or u.text[:80])):
                continue
            if u.rows:
                for row in () if re.search(r"入手|収集|脆弱性|更新(?:の)?(?:適用|記録)", norm(u.head)) else u.rows:
                    text = norm(" / ".join(row))
                    if t.search(text) and a.search(text) and re.search(_TELL + r"|" + _TRAIN, norm(u.head + " ".join(u.columns) + text)) and not re.search(r"予定|未実施", text):
                        when = [d for d in days(text) if d <= m.base]
                        if when:
                            hits.append((max(when), u, " / ".join(c for c in row if c)))
                continue
            if u.kind == "notice":
                best = next((s for s, k in u.sentences if t.search(norm(s)) and a.search(norm(s))), None) or next((s for s, k in u.sentences if t.search(norm(s))), u.sentences[0][0] if u.sentences else u.text)
                hits.append((u.day or date.min, u, best))
                continue
            for s, k in u.sentences:
                if k in (DONE, IS) and t.search(norm(s) + norm(u.head)) and a.search(norm(s)) and re.search(_TELL, norm(s)) and not (k == IS and u.kind == "rule" and not re.search(r"(?:て|で)(?:いる|います|ある|あります)", norm(s))):
                    hits.append((u.day or date.min, u, s))
        if hits:
            day, u, text = max(hits, key=lambda h: (h[0], h[1].kind == "notice"))
            r.need["told"] = True
            r.add(u, text, "told", day=None if day == date.min else day)
            if within and day != date.min and (m.base - day).days > within:
                r.say("old", day=day.isoformat(), days=(m.base - day).days)
            from .judge import who
            said = who("\n".join((u.context, *(x for x in u.text.split("\n")[:12]))) if u.kind == "notice" else u.text)
            if said and "staff" in said and not {"temps", "seconded"} & said:         # told to the staff only
                r.need["people"] = False
                r.say("people", groups=[g for g in ("officers", "temps", "seconded") if g not in said])
            r.facts["last"] = "" if day == date.min else day.isoformat()
        else:
            only = Result(["told"])
            find(m, only, topic, {"told": _TELL}, (RULE,), near=also)
            if only.need["told"]:
                r.evidence += only.evidence
                r.say("rule_only")
        return close(r, need_all=False)
    return run


def _password_rule(m: Material) -> dict:
    """8 characters with a second factor or a lock, otherwise 10 with capitals, small letters and digits."""
    r = Result(["length", "guard"])
    found = [x for x in number(m, _PW, r"(\d{1,2})\s*(?:文字|桁|字)(?!以下|以内|まで|未満)", (RULE, IS)) if (not x[1].rows or x[1].ruled) and not re.search(_FW, norm(x[1].head + x[2])) and not re.search(r"Wi-?Fi|無線|来客|ゲスト|zip|ZIP|添付|PIN|スマートフォン|スマホ|暗証|パスコード|ファイル", norm(x[2]))]
    if not found:
        from .judge import _fallback
        _fallback(m, r, _PW, {"length": r"\d\s*(?:文字|桁)|長さ|桁数"})
        return close(r)
    best = max(found, key=lambda x: (x[3] == RULE, x[1].kind == "rule", x[0]))
    value, u, s, _ = best
    r.facts["length"] = value
    r.need["length"] = value >= 8
    r.add(u, s, "length")
    guard = Result(["mfa", "lock", "mix"])
    find(m, guard, _PW + r"|多要素|二段階|ロック", {"mfa": r"多要素|二要素|2要素|2段階|二段階|MFA|認証アプリ|ワンタイム", "lock": r"(?:回)[^。]{0,25}(?:ロック|停止|無効|使えなく|できなく)|ロックアウト|アカウント(?:を)?ロック", "mix": r"大文字[^。]{0,12}小文字[^。]{0,16}数字|英数字?(?:記号)?[^。]{0,8}(?:混在|組み合わせ|組合せ|混ぜ)[^。]{0,12}大(?:文字)?|英大(?:文字)?[^。]{0,4}(?:英)?小(?:文字)?[^。]{0,8}数字"}, (RULE, IS), lists=False)
    guard.evidence = [e for e in guard.evidence if not re.search(_FW, norm(e["quote"] + e["name"]))]
    for n in guard.need:
        guard.need[n] = any(n in e["need"].split(",") for e in guard.evidence)
    for e in guard.evidence:
        r.evidence.append(dict(e, need="guard"))
    protected = guard.need["mfa"] or guard.need["lock"]
    r.need["guard"] = value >= 8 and protected or value >= 10 and guard.need["mix"]
    if value < 8:
        r.say("low", value=value, limit=8)
    elif not r.need["guard"]:
        r.say("low", value=value, limit=10)
    return close(r)


def _lock(m: Material) -> dict:
    r = Result(["lock"])
    for x, u, s, k in number(m, r"ロック|ログオン|ログイン|サインイン|画面|解除|失敗|試行", r"(\d{1,2})\s*回[^。]{0,40}(?:ロック|停止|無効|使え|できな|初期化|消去|待|間隔)|(?:しきい値|閾値|失敗(?:回数)?|試行(?:回数)?)[^\d。]{0,12}(\d{1,2})", (IS, DONE, RULE)):
        if re.search(_FW, norm(u.head + s)) or r.evidence and not (k in (IS, DONE) and r.facts.get("kind") == RULE):
            continue
        r.evidence.clear()
        r.why.clear()
        r.facts.update(times=x, kind=k)
        r.need["lock"] = 0 < x <= 10
        r.add(u, s, "lock", day=u.day)
        if not r.need["lock"]:
            r.say("low", value=x, limit=10)
        if k == RULE and u.kind not in ("setting", "ledger"):
            r.say("rule_only")
    _from_pcs(m, r, "lock", lambda p: 0 < (p.get("lockout_threshold") or 0) <= 10)
    if not r.evidence:
        return practice(r"ロック|ログオン|ログイン|サインイン", {"lock": r"(?:試行|失敗)[^。]{0,30}(?:間隔|ロック|待)|ロックアウト"})(m)
    if any(re.search(r"スマート|スマホ|携帯|タブレット|iPhone|Android|iPad", norm(u.text)) for u in m.units):        # the company has phones: they have to lock as well
        from .judge import concerns
        concerns(m, r, r"(?:スマート|スマホ|携帯|タブレット)[^。]{0,60}(?:ロック|間違|失敗|回)|(?:ロック|間違|まちが|失敗)[^。]{0,60}(?:スマート|スマホ|携帯|タブレット)")
    return close(r)


def _from_pcs(m: Material, r: Result, need: str, ok) -> None:
    """The results of the check of single PCs count for more than a sentence in a paper."""
    if not m.pcs:
        return
    good = [p for p in m.pcs if ok(p)]
    r.facts.update(pcs=len(m.pcs), pcs_ok=len(good))
    r.need[need] = len(good) == len(m.pcs)
    r.why[:] = [w for w in r.why if w[0] not in ("rule_only", "low", "weak")]         # what is set is known now
    r.add(None, "、".join(p["name"] for p in m.pcs if p not in good) or "OK", need, "pc", ok=len(good), of=len(m.pcs))
    if len(good) < len(m.pcs):
        r.say("count", ok=len(good), of=len(m.pcs), names=[p["name"] for p in m.pcs if p not in good][:6])


def _least(m: Material) -> dict:
    """6 characters to open a PC or a phone."""
    r = Result(["length"])
    found = [x for x in number(m, r"ログオン|ログイン|サインイン|ロック|スマートフォン|スマホ|PIN|パスコード|暗証|端末|パソコン", r"(\d{1,2})\s*(?:文字|桁|ケタ)", (IS, DONE, RULE)) if not re.search(r"Wi-?Fi|無線|来客|ゲスト|zip|添付", norm(x[2]), re.I)]
    firm = [x for x in found if x[3] != RULE or x[1].kind in ("setting", "ledger")]
    if firm or found:
        value, u, s, k = min(firm or found, key=lambda x: x[0])
        r.facts["length"] = value
        r.need["length"] = value >= 6
        r.add(u, s, "length", day=u.day)
        if value < 6:
            r.say("low", value=value, limit=6)
        if not firm:
            r.say("rule_only")
    _from_pcs(m, r, "length", lambda p: (p.get("min_password") or 0) >= 6)
    return close(r)


def _applied(m: Material) -> dict:
    """The password rule is really set in the systems, and in every one of them."""
    r = Result(["set"])
    for u in m.units:
        if u.kind not in ("setting", "ledger", "record") or u.draft:
            continue
        for x in u.rows:
            line = norm(" / ".join(f"{n}：{c}" for n, c in zip(u.columns, x)))
            v = re.search(r"(\d{1,2})\s*(?:文字|桁)", line)
            if v and re.search(r"パスワード|PW", line) and not re.search(r"Wi-?Fi|来客|ゲスト|PIN|スマート|携帯|暗証|パスコード|履歴|過去", line, re.I) and int(v[1]) < 8:
                r.add(u, line, "concern", day=u.day)
                r.say("low", value=int(v[1]), limit=8)
    find(m, r, _PW, {"set": r"(?:最小|最短|長さ|桁数|文字数|文字|桁)[^。]{0,30}\d|多要素|MFA|二段階|2段階|ロックアウト|ポリシー[^。]{0,15}(?:適用|設定|強制)"}, (IS, DONE), where=("setting", "record", "ledger", "notice", "rule"))
    _from_pcs(m, r, "set", lambda p: (p.get("min_password") or 0) >= 8)
    if not r.evidence:
        only = _password_rule(m)
        if only["evidence"]:
            r.evidence = only["evidence"][:2]
            r.say("rule_only")
    return close(r, need_all=False)


_THINGS = {"pc": r"パソコン|(?<![A-Za-z])PC(?![A-Za-z])|端末", "server": r"サーバ|NAS", "phone": r"スマート|スマホ|携帯|タブレット", "cloud": r"クラウド|サービス|システム"}


def _default_password(m: Material) -> dict:
    """PCs, servers, phones and cloud services: a rule that names only some of them leaves the others out."""
    out = rule(_PW, {"default": r"(?:初期|デフォルト|出荷時|納入時|工場|仮の|仮パス|購入時|最初|はじめから|付いて|付され|付与され)[^。\n]{0,40}(?:パスワード|PW|設定|もの)[^。\n]{0,70}(?:変更|変え|改め|替え|使用し(?:ない|て)|使わない|そのまま|まま)"})(m)
    if out["status"] == "met":
        text = norm(" ".join(e["quote"] for e in out["evidence"]))
        named = {k for k, p in _THINGS.items() if re.search(p, text)}
        if named and len(named) < 4 and not re.search(r"(?:すべて|全て|あらゆる|各)の?(?:機器|システム|ID)|機器(?:と|及び|や|、)サービス", text):
            return {**out, "status": PARTLY, "why": [*out["why"], ["things", {"things": [k for k in _THINGS if k not in named]}]]}
    return out


def _mfa(m: Material) -> dict:
    """Every cloud service with important information asks for a second factor."""
    r = Result(["mfa"])
    for u in m.units:
        if not u.rows or u.draft:
            continue
        c = column(u, r"多要素|二要素|2要素|MFA|二段階|2段階|追加認証")
        if c < 0:
            continue
        w = column(u, r"機密|重要|大事|情報(?:の)?(?:区分|種類)|取扱(?:い)?情報|扱う情報|データ")
        rows = [x for x in u.rows if filled(x[0])]
        heavy = [x for x in rows if w < 0 or re.search(r"^置く|重要|機密|極秘|秘|あり|有|高|○|◯|個人|顧客|A", norm(x[w])) and not re.search(r"なし|無|置かない|公開(?:情報)?のみ", norm(x[w]))]
        plain = lambda v: re.sub(r"[（(][^（）()]*[）)]", "", norm(v)) or norm(v)  # noqa: E731
        good = [x for x in heavy if re.search(r"全員|オン|有効|あり|有|済|○|◯|必須|ON|はい|認証アプリ|SMS|ワンタイム|適用|設定|アプリ|キー|対応|証明書", norm(x[c]), re.I) and not re.search(r"未|無効|なし|×|不可|非対応|OFF|オフ|任意|一部|管理者だけ|まだ", plain(x[c]), re.I)]
        if heavy:
            r.need["mfa"] = len(good) == len(heavy)
            r.facts.update(services=len(heavy), protected=len(good))
            r.add(u, f"{u.columns[c]}：{len(good)} / {len(heavy)}（{'、'.join(x[0] or x[1] for x in heavy)}）", "mfa", day=u.day)
            if len(good) < len(heavy):
                r.say("count", ok=len(good), of=len(heavy), names=[x[0] or x[1] for x in heavy if x not in good][:6])
            return close(r)
    return practice(_CLOUD + r"|Microsoft|Google|会計|kintone|認証", {"mfa": r"多要素|二要素|2要素|MFA|二段階|2段階|認証アプリ|ワンタイム"}, watch=r"多要素|二要素|2要素|MFA|二段階|2段階")(m)


_FACTOR = r"認証アプリ|ワンタイム|SMS|証明書|指紋|顔認証|生体|セキュリティキー|パスキー|トークン|プッシュ(?:通知|承認)|Authenticator|OTP|確認コード|FIDO"


def _mfa_length(m: Material) -> dict:
    r = Result(["length"])
    found = [x for x in number(m, r"多要素|二要素|MFA|二段階|2段階|クラウド|Microsoft|Google|SSO|パスワード", r"(\d{1,2})\s*(?:文字|桁)(?!以下|以内|まで|未満)", (IS, DONE, RULE)) if not re.search(r"Wi-?Fi|無線|来客|ゲスト|zip|添付|PIN|パスコード|スマートフォン|スマホ|暗証", norm(x[2]), re.I)]
    if found:
        found = [x for x in found if not re.search(_FW, norm(x[1].head + x[2]))] or found
        value, u, s, k = max(found, key=lambda x: (bool(re.search(r"多要素|MFA|クラウド|二段階|2段階|Microsoft|Google|SSO", norm(x[2]))), x[3] != RULE, x[1].kind in ("setting", "ledger"), x[0]))
        each = [x for x in found if x[1] is u and u.rows]          # one line per service: the shortest one counts
        if each:
            value, u, s, k = min(each, key=lambda x: x[0])
        r.facts["length"] = value
        r.need["length"] = value >= 8
        r.add(u, s, "length", day=u.day)
        if value < 8:
            r.say("low", value=value, limit=8)
        elif k == RULE and u.kind not in ("setting", "ledger"):
            r.say("rule_only")
    return close(r)


def _all_rows(topic: str, col: str, good: str, rows: str = "", bad: str = r"未|無効|なし|×|不可|OFF|(?<!有)無(?!線)|不明|期限切れ", words: Judge | None = None, need: str = "all") -> Judge:
    """A list in which every row must say yes."""
    def run(m: Material) -> dict:
        best = None
        for u in m.units:
            if not u.rows or u.draft:
                continue
            c = column(u, col)
            if c < 0 or not re.search(topic, norm(f"{u.head} {u.label} {' '.join(u.columns)}"), re.I):
                continue
            mine = [x for x in u.rows if not rows or re.search(rows, norm(" ".join([u.label, *x])), re.I)]
            if mine and (best is None or len(mine) > len(best[1])):
                best = u, mine, c
        if not best:
            return words(m) if words else Result([need]).out()
        u, mine, c = best
        yes = [x for x in mine if filled(x[c]) and re.search(good, norm(x[c]), re.I) and not re.search(bad, re.sub(r"[（(][^（）()]*[）)]", "", norm(x[c])) or norm(x[c]), re.I)]
        r = Result([need])
        r.need[need] = len(yes) == len(mine)
        r.facts.update(rows=len(mine), ok=len(yes))
        r.add(u, f"{u.columns[c]}：{len(yes)} / {len(mine)}", need, day=u.day)
        if len(yes) < len(mine):
            r.say("count", ok=len(yes), of=len(mine), names=[next((y for y in x if y), "") for x in mine if x not in yes][:6])
        return close(r)
    return run


def _supported(m: Material) -> dict:
    """Nothing in the list is past the end of its support, or it is cut off from the internet."""
    r = Result(["supported", "licensed"])
    gone, soon, known, total = [], [], 0, 0
    for u in m.units:
        if not u.rows or u.draft or u.kind not in ("ledger", "setting", "record"):
            continue
        cells = [i for i, c in enumerate(u.columns) if re.search(_OSCOL + r"|ソフト|バージョン|版|エディション|製品", norm(c), re.I)]
        ends = column(u, r"サポート(?:期限|終了|状況)|EOL|保守期限")
        if not cells or not re.search(_OSCOL, norm(" ".join(u.columns))) or column(u, r"^台数$") >= 0:
            continue
        for x in u.rows:
            total += 1
            text = norm(" ".join(x[i] for i in cells))
            end = lifecycle.end_of(text)
            said = days(x[ends]) if ends >= 0 else []
            end = end or (max(said) if said else None)
            known += bool(end)
            if end and end < m.base:
                (soon if re.search(_APART, _pairs(u, x)) else gone).append((u, x, end))
    if total:
        r.facts.update(rows=total, known=known, expired=len(gone), apart=len(soon))
        r.need["supported"] = known > 0 and not gone
        u, x, end = gone[0] if gone else next((u_, x_, None) for u_ in m.units if u_.rows and re.search(_OSCOL, norm(" ".join(u_.columns))) for x_ in u_.rows)
        r.add(u, " / ".join(c for c in x if c), "concern" if gone else "supported")
        if gone:
            r.say("expired", count=len(gone), names=[f"{next((y for y in x if y), '')}（{end}）" for _, x, end in gone][:6])
    find(m, r, r"ライセンス|正規|自動(?:更新|アップデート)|サポート", {"licensed": r"ライセンス[^。]{0,30}(?:管理|確認|有効|一致|数|台|済|付与)|正規(?:品|ライセンス)|自動(?:更新|アップデート)[^。]{0,20}(?:有効|オン|ON|して)"}, (IS, DONE, RULE))
    for u in m.units:
        c = column(u, r"ライセンス") if u.rows and not u.draft else -1
        if c >= 0 and not r.need["licensed"] and sum(filled(x[c]) for x in u.rows) >= len(u.rows) * .8:
            r.need["licensed"] = True
            r.add(u, f"{u.label}：{u.columns[c]}（{len(u.rows)}行）", "licensed")
    if not total:
        return practice(r"サポート|EOL|更改|ライセンス", {"supported": r"サポート(?:期限|終了|が切れ|切れ|中|内)", "licensed": r"ライセンス|自動(?:更新|アップデート)"})(m)
    if r.need["supported"] and not r.need["licensed"]:
        r.say("missing", items=["licensed"])
    return close(r)


def _within_14(m: Material) -> dict:
    """Release day and day of installation, line by line."""
    r = Result(["fast"])
    for u in m.units:
        if not u.rows or u.draft:
            continue
        over = column(u, r"(?:14\s*日|2\s*週間|期限)[^/]{0,8}(?:超|過ぎ|遅れ|以降)")
        counts = [int(v[0]) for x in u.rows if over >= 0 and (v := re.search(r"\d+", norm(x[over])))]
        if counts:            # a report that only gives the numbers
            r.need["fast"] = not sum(counts)
            r.facts.update(rows=len(counts), late=sum(counts))
            r.add(u, _pairs(u, max(u.rows, key=lambda x: int((re.search(r"\d+", norm(x[over])) or ["0"])[0]))), "fast", day=u.day)
            if sum(counts):
                r.say("late_n", count=sum(counts))
            return close(r)
        a, b = column(u, r"公開|リリース|配信|発表|提供(?:日|開始)|公表|発行"), column(u, r"適用(?:完了)?(?:日|した|$)|当て(?:た|日)|実施日|更新(?:した)?日|完了日|対応(?:した)?日|導入日")
        if a < 0 or b < 0 or a == b:
            continue
        late, done = [], []
        for x in u.rows:
            first, last = days(x[a]), days(x[b])
            if first and last:
                (done if (last[0] - first[0]).days <= 14 else late).append(((last[0] - first[0]).days, x))
            elif first and (m.base - first[0]).days > 14 and not re.search(r"該当(?:機|製品)?(?:なし|せず)|対象(?:外|なし)|不要", norm(" ".join(x))):
                late.append(((m.base - first[0]).days, x))
        if done or late:
            r.facts.update(rows=len(done) + len(late), late=len(late), most=max(d for d, _ in done + late))
            r.need["fast"] = not late
            newest = max((d for _, x in done + late for d in days(" ".join(x)) if d <= m.base), default=None)
            r.add(u, f"{u.label}：{len(done)} / {len(done) + len(late)}", "fast", day=newest)
            for n, x in late[:2]:
                r.add(u, " / ".join(c for c in x if c), "concern", days=n)
            if late:
                r.say("late", count=len(late), most=max(d for d, _ in late))
            return close(r)
    return practice(_PATCH, {"fast": r"14\s*日|(?:2|二|２)\s*週間|(?:1|一)\s*週間以内|[1-7]\s*日以内|自動(?:で)?(?:更新|適用|アップデート|的)"})(m)


def _backup_done(m: Material) -> dict:
    r, best = Result(["done"]), None
    bad: list[tuple] = []
    for u in m.units:
        if u.draft or not re.search(_BACKUP, norm(u.about()), re.I):
            continue
        if u.rows and u.kind in ("record", "setting", "ledger"):
            for x in u.rows:
                text = norm(" / ".join(x))
                when = [d for d in days(text) if d <= m.base]
                if when and re.search(r"失敗|エラー|未取得|NG|中断", text) and (m.base - max(when)).days <= 60:
                    bad.append((max(when), u, " / ".join(c for c in x if c)))
                if when and re.search(r"成功|正常|完了|OK|○|◯|済|問題なし|取得", text) and not re.search(r"失敗|エラー|未取得|NG", text) and (best is None or max(when) > best[0]):
                    best = max(when), u, " / ".join(c for c in x if c)
        elif u.kind in ("record", "notice"):
            for s, k in u.sentences:
                if k in (DONE, IS) and re.search(_BACKUP, norm(s)) and re.search(r"成功|正常|完了|取得|確認", norm(s)) and u.day and not negated_(s) and (best is None or u.day > best[0]):
                    best = u.day, u, s
    if best:
        r.need["done"] = True
        r.add(best[1], best[2], "done", day=best[0])
        r.facts["last"] = best[0].isoformat()
        if (m.base - best[0]).days > 45:
            r.say("old", day=best[0].isoformat(), days=(m.base - best[0]).days)
        if len(bad) >= 3:
            r.add(bad[-1][1], bad[-1][2], "concern", day=bad[-1][0])
            r.say("failed", count=len(bad))
        return close(r)
    return practice(_BACKUP, {"done": r"取得|バックアップ(?:を|して|され)|自動"}, near=_BACKUP)(m)


def _scan(m: Material) -> dict:
    """The day of the last scan, device by device."""
    for u in m.units:
        c = column(u, r"(?:前回|最終|最新|直近)[^/]{0,10}(?:スキャン|検索|検査|フル|全体)|(?:スキャン|検索|検査)[^/]{0,8}(?:日|実施)") if u.rows and not u.draft else -1
        if c < 0 or not re.search(_AV + r"|スキャン|検索", norm(u.about()), re.I):
            continue
        when = [(max(days(x[c])), x) for x in u.rows if days(x[c])]
        if len(when) < len(u.rows) / 2:
            continue
        newest = max(d for d, _ in when)
        late = [(d, x) for d, x in when if (newest - d).days > 31]
        r = Result(["scanned"])
        r.need["scanned"] = not late
        r.facts.update(rows=len(when), ok=len(when) - len(late), last=newest.isoformat())
        r.add(u, f"{u.columns[c]}：{len(when) - len(late)} / {len(when)}", "scanned", day=newest)
        if late:
            r.say("count", ok=len(when) - len(late), of=len(when), names=[next((y for y in x if y), "") for _, x in late][:6])
        return close(r)
    return practice(_AV + r"|スキャン", {"scanned": r"スキャン[^。\n]{0,60}(?:完了|実施|実行|済|検出|異常なし|問題なし|\d{4})|最終スキャン|リアルタイム(?:保護|スキャン|検知)?[^。\n]{0,30}(?:有効|オン|ON)|振る舞い検知[^。\n]{0,20}有効"}, watch=r"スキャン|ウイルス(?:対策|検査)",
                    extra=lambda m, r: _from_pcs(m, r, "scanned", lambda p: p.get("av_realtime") is True or (p.get("scan_age") or 999) <= 14))(m)


def _protected(m: Material) -> dict:
    """Protection on every PC and server: the list of the console against the list of devices."""
    r = Result(["all"])
    if m.pcs:
        _from_pcs(m, r, "all", lambda p: p.get("av_on") is True)
    console = next((u for u in m.units if u.rows and len(u.rows) >= 2 and not u.draft and re.search(_AV, norm(u.head), re.I) and column(u, r"端末|PC|パソコン|ホスト|コンピュータ|機器|デバイス|名称|管理番号") >= 0 and column(u, r"状態|定義|バージョン|リアルタイム|稼働|導入|検索|スキャン") >= 0), None)
    if console is None:
        words = _all_rows(_AV + r"|資産|機器|端末|PC", _AV, r"導入|有効|あり|有|済|○|◯|稼働|正常|ON|Defender|最新|\w{3,}", words=practice(_AV, {"all": r"(?:全|すべて|全て)[^。\n]{0,60}(?:導入|インストール|入れ|稼働|有効|配布)|(?:導入|インストール)[^。\n]{0,30}(?:済|率|完了|100)"}, near=_AV, watch=_AV))
        out = words(m)
        return out if out["evidence"] or not m.pcs else close(r)
    s = column(console, r"状態|稼働|有効|リアルタイム")
    off = [x for x in console.rows if s >= 0 and re.search(r"無効|停止|OFF|未|エラー|異常|切断", norm(x[s]))]
    known = _devices(m)
    r.need["all"] = not off and len(console.rows) >= known
    r.facts.update(rows=len(console.rows), ok=len(console.rows) - len(off), devices=known)
    r.add(console, f"{console.label}：{len(console.rows) - len(off)} / {max(known, len(console.rows))}", "all", day=console.day)
    if off or len(console.rows) < known:
        r.say("count", ok=len(console.rows) - len(off), of=max(known, len(console.rows)), names=[next((y for y in x if y), "") for x in off][:6])
    return close(r)


def _devices(m: Material) -> int:
    """How many PCs and servers the lists of devices hold, without those that are not on the network."""
    count = 0
    for wanted, other in ((_PC, _SERVER + "|" + _DEV), (_SERVER, r"ノート|デスクトップ")):
        best = 0
        for u in m.units:
            if u.rows and not u.draft and u.kind == "ledger" and column(u, _MAKER) >= 0 and column(u, _OSCOL) >= 0 and column(u, r"^台数$") < 0:
                n = sum(bool(re.search(wanted, norm(" ".join([u.label, *x])), re.I)) and not re.search(other, norm(" ".join(x)), re.I) and not re.search(_APART, _pairs(u, x)) for x in u.rows)
                best = max(best, n)
        count += best
    return count


_APART = r"切り離|隔離|オフライン|ネットワーク(?:に)?(?:未接続|非接続|接続なし)|スタンドアロン|インターネット(?:接続)?(?:なし|不可|遮断)|(?:LAN|ネットワーク|接続)[^/]{0,8}[:：]\s*(?:なし|無|×|未接続)|つないでいない|接続していない|ESU|延長(?:セキュリティ)?更新"


def _pairs(u, x) -> str:
    return norm(" / ".join(f"{n}：{c}" for n, c in zip(u.columns, x) if c))


def _admin_removed(m: Material) -> dict:
    """The day somebody left against the day the administrator ID was stopped."""
    base = practice(_ADMIN, {"removed": rf"(?:退職|不要|異動|未使用|使わ|契約(?:終了|満了)|離任|棚卸|状態)[^。\n]{{0,80}}(?:{_DELETE})|(?:{_DELETE})[^。\n]{{0,10}}(?:日|済|完了|しました|した)"}, near=_ADMIN)(m)
    r = Result(["removed"])
    r.need, r.evidence, r.why, r.facts = base["need"], base["evidence"], base["why"], base["facts"]
    for u in m.units:
        stop = column(u, rf"(?:{_DELETE})(?:した)?(?:日|年月日)") if u.rows and not u.draft and re.search(_ADMIN, norm(u.about())) else -1
        for x in u.rows if stop >= 0 else ():
            text = norm(" ".join(x))
            left = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)\s*(?:付)?(?:で|に)?\s*(?:退職|離任|異動|契約終了)", text)
            gone, ended = days(left[1]) if left else [], days(x[stop])
            if gone and ended and (ended[0] - gone[0]).days > 7:
                r.add(u, _pairs(u, x), "concern", day=ended[0])
                r.say("late_removal", days=(ended[0] - gone[0]).days)
            elif re.search(r"退職|離任|契約終了", text) and not ended and not re.search(rf"状態[:：][^/]*(?:{_DELETE})", _pairs(u, x)):
                r.add(u, _pairs(u, x), "concern")
                r.say("concern")
    return close(r, need_all=not any(w[0] in ("rule_only", "weak", "says_no", "draft") for w in r.why))


def _least_rights(m: Material) -> dict:
    """Everybody with the highest rights is not 「必要最低限」."""
    base = first(ledger(_ADMIN, {"use": r"用途|目的|対象|業務|システム|作業|(?:何|なん)のため", "scope": r"権限|範囲|ロール|役割|できること"}, full=True), practice(_ADMIN, {"use": r"用途|目的|業務|作業|運用", "scope": r"(?:最小|最低限|必要(?:な|最)|限定|限っ|のみ)[^。\n]{0,30}(?:権限|付与|操作)?|権限を(?:分け|分離|細分)"}, near=_ADMIN))(m)
    for u in m.units:
        c = column(u, r"権限|ロール") if u.rows and not u.draft and re.search(_ADMIN, norm(u.head + " ".join(u.columns))) else -1
        if c < 0:
            continue
        live = [x for x in u.rows if not re.search(r"停止|削除|無効", _pairs(u, x))]
        top = [x for x in live if re.search(r"Domain Admins|全(?:体|社)?管理者|グローバル管理者|全権限|フル(?:コントロール|権限|アクセス)|すべての(?:権限|操作)|特権管理者|Enterprise Admins", norm(x[c]), re.I)]
        if len(live) >= 3 and len(top) >= 3 and len(top) >= len(live) * .5:
            r = Result([])
            r.need, r.evidence, r.why, r.facts = base["need"], base["evidence"], base["why"], base["facts"]
            r.add(u, _pairs(u, top[-1]), "concern")
            r.say("all_top", count=len(top), of=len(live))
            return close(r)
    return base


def _fw_removed(m: Material) -> dict:
    """Rules of the firewall that are still on although their reason has gone."""
    base = practice(_FW + r"|ルール|フィルタ|ポリシー", {"removed": rf"(?:不要|使(?:わ|用し)な|未使用|古い|役目を終|終了した|旧)[^。\n]{{0,60}}(?:ルール|ポリシー|設定|ポート|許可)?[^。\n]{{0,40}}(?:{_DELETE})"}, near=_FW + r"|ルール|ポリシー|ポート", where=("rule", "notice", "record", "setting"))(m)
    r = Result(["removed"])
    r.need, r.evidence, r.why, r.facts = base["need"], base["evidence"], base["why"], base["facts"]
    for u in m.units:
        if u.rows and not u.draft and column(u, r"送信元|アクセス元|接続元|source") >= 0:
            for x in u.rows:
                text = _pairs(u, x)
                if re.search(r"(?:取引|契約|保守|利用|使用|工事|案件)[^/]{0,8}(?:終了|終わ|満了|解約)|旧|不要|使っていない|未使用|廃止|撤去", text) and not re.search(rf"(?:状態|動作|有効)[^/]*[:：][^/]*(?:{_DELETE}|拒否|済)", text):
                    r.add(u, text, "concern")
                    r.say("concern")
                    break
    return close(r, need_all=not any(w[0] in ("rule_only", "weak", "says_no", "draft") for w in r.why))


def _judged(m: Material) -> dict:
    """Suspicious events, and whether somebody said that they are an incident or not."""
    for u in m.units:
        c = column(u, r"判定|判断|当たるか|該当(?:する|か)|インシデント(?:か|該当)") if u.rows and not u.draft and u.kind in ("record", "ledger") else -1
        if c < 0 or not re.search(r"ログ|記録|アラート|警報|点検|検知|監視", norm(u.head)) or len(u.rows) < 2 or column(u, r"記入欄") >= 0:
            continue
        odd = [x for x in u.rows if not re.search(r"異常なし|目立つものなし|問題なし|特になし|不審なし", norm(" ".join(x[:c])))]
        blank = [x for x in odd if not filled(x[c])]
        r = Result(["judged"])
        r.need["judged"] = len(odd) > len(blank)
        r.facts.update(rows=len(odd), ok=len(odd) - len(blank))
        if odd:
            r.add(u, _pairs(u, next((x for x in odd if x not in blank), odd[0])), "judged", day=u.day)
        if blank:
            r.add(u, _pairs(u, blank[0]), "concern", day=u.day)
            r.say("blanks", cells=len(blank), rows=len(odd))
        return close(r)
    return practice(r"ログ|アラート|不審|検知|異常|" + _INC, {"judged": r"(?:不審|異常|疑わし|検知|アラート|警報|該当)[^。\n]{0,120}(?:判断|判定|該当|切り分け|見極|トリアージ|認定|当たるか)"}, rule_ok=True)(m)


def negated_(s: str) -> bool:
    from .reading import negated
    return negated(s)


def _records_kept(m: Material) -> dict:
    """The record that is here has been kept; a rule about how long makes it complete."""
    r = Result(["kept"])
    table = ledger(_TRAIN + r"|受講", {"when": r"日|時期|年月", "who": r"受講|参加|氏名|対象|出席|人数"})(m)
    if table["need"].get("when") and table["evidence"]:
        r.need["kept"], r.evidence = True, [dict(table["evidence"][0], need="kept")]
    else:
        find(m, r, _TRAIN + r"|記録", {"kept": r"保管|保存|残し|ファイリング|綴"}, (IS, DONE), near=r"記録|受講|教育|訓練|研修|名簿")
        if not r.need["kept"]:
            only = Result(["kept"])
            find(m, only, _TRAIN, {"kept": r"保管|保存|残す"}, (RULE,), near=r"記録|受講|教育|訓練|研修|名簿")
            if only.evidence:
                r.evidence = only.evidence
                r.say("rule_only")
    return close(r, need_all=False)


def _contacts(topic: str, needs: dict[str, str], plain: str = "") -> Judge:
    """A list with telephone numbers or addresses in which these people and places are named."""
    how = re.compile(r"\d{2,4}-\d{2,4}-\d{3,4}|内線\s*\d+|[\w.+-]+@[\w.-]+|#\d{4}|\b1(?:10|19)\b|Slack|Teams|チャット|https?://")

    def run(m: Material) -> dict:
        r = Result(list(needs))
        for u in m.units:
            if u.draft or not re.search(topic, norm(f"{u.about()} {m.by_id[u.doc].title}"), re.I) or not how.search(norm(u.text)):
                continue
            if plain and re.search(plain, norm(f"{u.head} {u.label}"), re.I):
                continue
            pieces = [" / ".join(c for c in x if c) for x in u.rows] if u.rows else [s for s, _ in u.sentences] or u.text.split("\n")
            named = u.rows and column(u, r"電話|内線|メール|連絡先|携帯|TEL|アドレス|番号") >= 0
            for x in u.rows if named else ():
                if re.search(_OFFICER + r"|役員|取締役|社長", norm(" ".join(x))) and not how.search(norm(" ".join(x))):
                    r.add(u, _pairs(u, x), "concern")
                    r.say("blanks", cells=sum(not filled(c) for c in x) or 1, rows=len(u.rows))
            for need, pattern in needs.items():
                if r.need[need]:
                    continue
                for s in pieces:
                    if re.search(pattern, norm(s), re.I) and (how.search(norm(s)) or named and how.search(norm(s))):
                        r.need[need] = True
                        r.add(u, s, need)
                        break
        return close(r)
    return run


def _yearly_training(m: Material) -> dict:
    """Material handed out to new people and every year."""
    r = Result(["material", "yearly", "newcomers"])
    topic = _TRAIN
    about = r"インシデント|事故|不審|異常|ウイルス|感染|情報漏|漏え|漏洩|標的型|フィッシング|紛失|セキュリティ"
    for u in m.units:
        if u.draft or not re.search(topic, norm(u.about()), re.I) or not re.search(about, norm(u.about())):
            continue
        for s, k in _pieces(u):
            line = norm(s)
            if k not in (DONE, IS) or not (re.search(about, line) or re.search(about, norm(u.head))) or re.search(r"予定|未実施|延期", line):
                continue
            when = [d for d in days(s) if d <= m.base] or ([u.day] if u.day and u.day <= m.base else [])
            fresh = when and (m.base - max(when)).days <= 366
            if re.search(r"資料|教材|テキスト|スライド|動画|配布|掲示|配信|eラーニング|e-ラーニング|ハンドブック|冊子", line) or re.search(r"資料|教材", norm(" ".join(u.columns))):
                r.need["material"] = True
                r.add(u, s, "material", day=max(when) if when else None)
            if fresh:
                r.need["yearly"] = True
                r.add(u, s, "yearly", day=max(when))
            elif when and not r.need["yearly"]:
                r.facts["old"] = max(filter(None, (r.facts.get("old"), max(when).isoformat())))
                r.add(u, s, "yearly", day=max(when))
            if re.search(r"新入|入社|新規(?:採用|受入|受け入れ)|受入(?:時|れ時)|着任|新人|オンボーディング|採用時|配属時", line):
                r.need["newcomers"] = True
                r.add(u, s, "newcomers", day=max(when) if when else None)
    if not r.need["yearly"] and r.facts.get("old"):
        d = date.fromisoformat(r.facts["old"])
        r.say("old", day=r.facts["old"], days=(m.base - d).days)
    only = Result(["rule"])
    find(m, only, topic, {"rule": r"入社|新規|受入|年\s*\d*\s*回|毎年"}, (RULE,), near=_TRAIN)
    if only.evidence and not all(r.need.values()):
        r.evidence += [dict(e, need="rule") for e in only.evidence]
        r.say("rule_only") if not any(r.need.values()) else None
    from .judge import _people
    if any(r.need.values()):
        _people(m, r)
    return close(r)


def _pieces(u):
    from .judge import _lines
    return _lines(u)


def _training_held(m: Material) -> dict:
    r, best = Result(["held"]), None
    for u in m.units:
        if u.draft or not re.search(_TRAIN, norm(u.about()), re.I):
            continue
        for s, k in _pieces(u):
            line = norm(s)
            if k not in (DONE, IS) or re.search(r"予定|未実施|延期|中止", line) or not re.search(r"eラーニング|e-ラーニング|集合|研修|勉強会|訓練|講習|演習|オンライン|対面|会議室|開催|講義|動画", line, re.I) or not re.search(r"セキュリティ|インシデント|事故|不審|情報|標的型|フィッシング|ウイルス|漏え|漏洩", line + norm(u.head)):
                continue
            when = [d for d in days(s) if d <= m.base] or ([u.day] if u.day and u.day <= m.base else [])
            if when and (best is None or max(when) > best[0]):
                best = max(when), u, s
    if best:
        r.need["held"] = True
        r.add(best[1], best[2], "held", day=best[0])
        r.facts["last"] = best[0].isoformat()
        if (m.base - best[0]).days > 366:
            r.say("old", day=best[0].isoformat(), days=(m.base - best[0]).days)
        from .judge import _people
        _people(m, r)
        return close(r)
    return practice(_TRAIN, {"held": r"実施|開催|受講|行"}, near=_TRAIN, people=True)(m)


def _inbound_rules(m: Material) -> dict:
    """A list of the rules of the firewall, or a paper that says which connections are let in."""
    r = Result(["rules"])
    for u in m.units:
        if u.rows and not u.draft and (column(u, r"送信元|アクセス元|接続元|どこから|source") >= 0 and column(u, r"宛先|どこへ|どうする|ポート|サービス|許可|動作|アクション|プロトコル|dest") >= 0) and re.search(_FW + r"|ルール|ポリシー|フィルタ|通信", norm(u.about()), re.I):
            r.need["rules"] = True
            r.facts["rows"] = len(u.rows)
            r.add(u, f"{u.label}：{'、'.join(u.columns)}（{len(u.rows)}行）", "rules", day=u.day)
            return close(r)
    return rule(_FW, {"rules": r"(?:インバウンド|外部から|インターネットから|外から|内向き|受信)[^。]{0,60}(?:許可|拒否|遮断|ルール|ポート|限|通)|(?:許可|開放)する(?:通信|ポート)"})(m)


def _both(a: Judge, b: Judge) -> Judge:
    """Two things that both have to be told."""
    def run(m: Material) -> dict:
        x, y = a(m), b(m)
        if x["status"] == "met" and y["status"] != "met":
            return {**x, "status": PARTLY, "why": [*x["why"], ["missing", {"items": ["leak"]}]]}
        return x
    return run


def _shared_cases(m: Material) -> dict:
    return _notice(r"事例|注意喚起|10大脅威|被害|ヒヤリ|他社|ランサム|手口|不審(?:な)?メール|なりすまし|フィッシング|攻撃", r"対策|対応|注意|気を付け|気をつけ|防|お願い|ください|再発|ポイント|事例|共有", within=366)(m)


def _serious_shared(m: Material) -> dict:
    """A serious case that was passed on when it happened."""
    r = _notice(r"(?:重大|大規模|緊急|他社|同業|国内|当社|取引先|グループ会社)[^。\n]{0,40}(?:インシデント|事故|攻撃|被害|漏え?い|漏洩|ランサム|感染|停止)|(?:ランサム|サイバー攻撃|不正アクセス|情報漏)[^。\n]{0,30}(?:発生|被害|報道|受けた|ありました|やられ|止ま|感染)", r"対策|対応|注意|ください|再発|共有|確認", within=0)(m)
    if r["status"] == NONE:
        return practice(_INC, {"told": r"重大[^。]{0,40}(?:共有|周知|知らせ|通知|展開)|(?:発生|起き)[^。]{0,20}(?:その都度|都度|臨時|直ち|速やか)[^。]{0,20}(?:共有|周知|知らせ|展開)"})(m)
    return r


_CONTRACT_NEEDS = {"definition": r"(?:機密|秘密)(?:情報)?(?:と)?(?:は|とは|の定義)|定義|(?:機密|秘密)である旨", "use": r"目的(?:以外|外)|本(?:契約|業務|件)[^。]{0,20}(?:以外|のみ|ために)|使用(?:し|する)[^。]{0,12}(?:ない|限)|利用(?:制限|目的)", "keep": r"保管|善良な管理|管理者の注意|施錠|厳重に管理|適切に管理",
                   "copy": r"複製|複写|コピー|写し", "third": r"第三者|開示[^。]{0,10}(?:しない|ならない|禁)|再委託|漏え?い[^。]{0,8}(?:しない|ならない)", "back": r"返還|返却|返す|返し|廃棄|破棄|消去|処分"}

SPECS: dict[str, Judge] = {
    # 1 ガバナンスの整備
    "1-2-1-1①": rule(r"セキュリティ|情報管理|情報システム|体制", {"officer": _OFFICER, "dept": _DEPT}),
    "1-2-1-1②": rule(r"セキュリティ|情報管理|情報システム|体制", {"officer_duty": rf"(?:{_OFFICER})[^。\n]{{0,90}}(?:{_DUTY})", "dept_duty": rf"(?:{_DEPT})[^。\n]{{0,90}}(?:{_DUTY})"}),
    "1-2-1-2①": _contacts(r"連絡先|連絡網|体制|名簿|窓口|問い合わせ", {"officer": _OFFICER + r"|役員|取締役|社長|代表|理事|責任者|部長", "dept": _DEPT + r"|担当"}, plain=r"インシデント|緊急|事故"),
    "1-2-1-3①": yearly(r"(?<!インシデント)(?:体制|連絡先|役割|組織図|連絡網|責任者|担当者)"),
    "1-2-3-1①": rule(r"秘密|守秘|機密|漏", {"secrecy": r"(?:秘密|機密|業務上知|知り得|職務上)[^。\n]{0,80}(?:漏|洩|口外|開示|第三者|保持|守|他に)|守秘義務|秘密(?:を)?保持"}, people=True),
    "1-2-3-2①": practice(r"守秘|秘密|誓約|機密", {"explained": r"(?:入社|受入|受け入れ|採用|着任|契約時|初日|オリエンテーション|オンボーディング|新入)[^。\n]{0,80}(?:説明|署名|提出|読み合わせ|渡|配布|誓約|確認)|(?:説明|誓約書|署名)[^。\n]{0,60}(?:入社|受入|採用|新入|初日)"}),
    "1-3-1-1①": either(_title(_POLICY, r"セキュリティ|情報"), rule(r"セキュリティ", {"paper": _POLICY})),
    "1-3-1-2①": practice(_POLICY, {"open": r"ピン留め|(?:ポータル|ナビ|規程集|イントラ|掲示|共有(?:フォルダ|ドライブ)|サイト|Wiki|wiki|Notion|グループウェア|壁|入口|食堂|休憩室|ホームページ|社内ページ)[^。\n]{0,60}(?:掲|載|閲覧|見|置|参照|公開|貼|アクセス)|(?:いつでも|常時|常に|誰でも)[^。\n]{0,30}(?:見|閲覧|参照|読)"}, near=r"方針|ポリシー|宣言", watch=r"(?:方針|ポリシー|ポータル|ナビ|規程集|掲示)[^。\n]{0,80}(?:見られ(?:ない|て|ず)|入れない|閲覧でき(?:ない|ず)|届かない|読めない)"),
    "1-3-1-3①": _notice(_POLICY, r"改[定正訂]|見直|変更|更新|新しく|第\d+版|改め"),
    # 2 取引先管理
    "2-1-1-1①": first(ledger(_CLOUD + r"|取引先|接続先|外部接続|EDI", {"system": r"サービス|システム|名称|接続先|ツール", "provider": r"提供|事業者|会社|ベンダー?|取引先|運営|契約先|管理(?:元|者)|どこの"}), practice(_CLOUD + r"|接続", {"system": r"(?:一覧|台帳|リスト|ツール|管理表)[^。\n]{0,40}(?:管理|把握|記録|登録|整理)"})),
    "2-1-1-1②": ledger(_CLOUD + r"|取引先|接続先|外部接続|EDI", {"system": r"サービス|システム|名称|接続先|ツール", "provider": r"提供|事業者|会社|ベンダー?|取引先|運営|契約先|管理(?:元|者)|どこの"}, full=True),
    "2-1-1-2①": yearly(_CLOUD + r"|接続先|外部接続|取引先(?:との)?(?:接続|システム)|EDI"),
    "2-1-2-1①": rule(r"秘密|機密|開示|受領者|甲|乙", _CONTRACT_NEEDS, where=("contract",)),
    "2-1-4-1①": rule(r"取引先|委託|受託|甲|乙|再委託|協力会社|パートナー|子会社", {"report": rf"(?:{_INC}|漏え?い|漏洩|侵害|不正アクセス|紛失)[^。\n]{{0,80}}(?:報告|通知|連絡|知らせ)", "roles": r"(?:調査|原因|対応|復旧|費用|損害|協力|再発防止|役割|責任|分担|負担)[^。\n]{0,60}(?:行|負|協力|担|とる|講じ|定め|分担|負担|従|賠償)"}, near=r"漏|事故|インシデント|事案|不正アクセス|侵害|紛失|異常", where=("contract",)),
    # 3 リスクの特定
    "3-1-1-1①": first(ledger(_PC + r"|資産|機器", {"maker": _MAKER, "os": _OSCOL}, rows=_PC, skip_rows=_SERVER + "|" + _DEV), practice(_PC, {"maker": r"(?:資産管理|MDM|Intune|Jamf|台帳|ツール|一覧)[^。\n]{0,50}(?:管理|把握|収集|記録|登録)"})),
    "3-1-1-1②": ledger(_PC + r"|資産|機器", {"maker": _MAKER, "os": _OSCOL}, rows=_PC, skip_rows=_SERVER + "|" + _DEV, full=True),
    "3-1-1-2①": ledger(_SERVER + r"|資産|機器", {"maker": _MAKER, "os": _OSCOL}, rows=_SERVER, skip_rows=r"ノート|デスクトップ"),
    "3-1-1-2②": ledger(_SERVER + r"|資産|機器", {"maker": _MAKER, "os": _OSCOL}, rows=_SERVER, skip_rows=r"ノート|デスクトップ", full=True),
    "3-1-1-3①": rule(_PC + r"|機器|ソフト|サーバ", {"rule": r"(?:機器|端末|パソコン|PC|ソフト|サーバ|USB)[^。\n]{0,80}(?:承認|許可|管理|禁|申請|届|持ち|導入|設置|接続|台帳|限)"}),
    "3-1-1-3②": rule(_PC + r"|機器|ソフト|サーバ|ネットワーク", {"acquire": r"導入|購入|調達|インストール|リース|選定", "place": r"設置|配置|据え?付|置き場|置く|持ち出|持出|施錠", "connect": r"接続|つなぐ|つなが|つない|LAN", "patch": _PATCH + r"|最新(?:の)?(?:状態|版)"}, near=r"機器|端末|パソコン|PC|ソフト|サーバ|OS|ネットワーク|LAN|USB|Update|更新|パッチ|アップデート|脆弱性"),
    "3-1-1-4①": yearly(r"(?:機器|端末|パソコン|PC|ソフト|IT|ルール|規程|細則|規則|セキュリティ)[^。\n]{0,40}(?:遵守|順守|守ら|守って|点検票|自己点検|監査|ルール(?:の)?点検|チェック(?:シート|リスト))|(?:遵守|順守|自己点検|内部監査)", r"遵守|順守|守ら|守って|点検|監査|チェック|違反"),
    "3-1-2-1①": first(ledger(r"ネットワーク|LAN|回線|拠点|VLAN|セグメント|Wi-?Fi", {"net": r"ネットワーク|LAN|回線|セグメント|VLAN|名称|名前|なまえ|SSID|IP|アドレス|区画"}, never=_OSCOL), practice(r"ネットワーク", {"net": r"(?:ネットワーク|構成)(?:図|一覧|台帳)[^。\n]{0,40}(?:管理|作成|更新|把握|保管|記載|あり)"})),
    "3-1-2-1②": ledger(r"ネットワーク|LAN|回線|拠点|VLAN|セグメント|Wi-?Fi", {"place": r"所在|場所|拠点|設置|フロア|事業所|階", "purpose": r"用途|目的|利用(?:者|内容|範囲)|使い(?:道|みち)|(?:何|なに)に使|役割|説明"}, full=True, never=_OSCOL),
    "3-1-2-2①": ledger(r"ネットワーク|機器|資産|" + _DEV, {"device": r"機器|機種|名称|型番|モデル|製品|種別|種類"}, rows=_DEV),
    "3-1-2-2②": ledger(r"ネットワーク|機器|資産|" + _DEV, {"maker": r"製造元|メーカー?", "model": r"モデル|型番|機種|型式|製品名", "support": r"保守(?!期限)|(?:こわれ|壊れ|故障)|ベンダー?|サポート(?:窓口|先|会社)|委託先|連絡先|業者"}, rows=_DEV, full=True),
    "3-1-3-1①": rule(_CLOUD, {"rule": r"(?:選定|利用|契約|導入|委託|申し込|使いたい|使う前)[^。\n]{0,80}(?:見ます|見る|見て|基準|要件|条件|確認|評価|審査|満た|承認|チェック|認証|ISMAP|ISMS|SOC)|(?:要件|基準|条件|チェックリスト)"}),
    "3-1-3-1②": first(ledger(_CLOUD, {"checked": r"(?<!つ目の)(?<!本人)(?<!本人の)確認|評価|審査|チェック|承認|適合|判定|要件|使う前"}, full=True), practice(_CLOUD, {"checked": r"(?:要件|基準|条件|チェック(?:シート|リスト)|安全性|セキュリティ)[^。\n]{0,60}(?:確認|評価|審査|満た|チェック|照ら)"})),
    "3-1-3-2①": first(ledger(_CLOUD, {"agreed": r"契約(?:書|日|内容)|規約|取り?決め|情報の(?:取り?)?扱い|秘密保持|NDA|合意|機密(?:情報)?(?:の)?取扱|データ取扱|覚書"}, full=True), practice(_CLOUD, {"agreed": r"(?:規約|契約|秘密保持|NDA|覚書|合意|公開情報|ホワイトペーパー|データ(?:の)?取扱)[^。\n]{0,70}(?:締結|確認|結|交わ|取り交わ|保管|同意|済)"})),
    "3-1-4-1①": rule(_SECRET, {"rule": r"(?:機密|秘密|情報(?:資産)?|極秘|社外秘)[^。\n]{0,60}(?:管理|区分|取扱|取り扱|分類|保管|扱)"}),
    "3-1-4-1②": rule(_SECRET + r"|区分|エリア|区域|立入", {"identify": r"洗い出|見分け|(?:守るべき|情報のうち)[^。\n]{0,40}(?:特定|選び|判断)|(?:機密|秘密|重要)(?:な)?(?:情報|である)?[^。\n]{0,40}(?:とは|特定|洗い出|指定|定義|判断|該当)|(?:次|以下|下記)[^。\n]{0,20}(?:機密|秘密|情報)", "classify": r"極秘|社外秘|部外秘|(?:機密|秘密|秘)(?:区分|レベル|ランク)|(?:区分|レベル|ランク|分類)[^。\n]{0,30}(?:する|分け|定め|とおり)|[3３三4４四]\s*(?:段階|区分|つに)", "mark": r"表示|明示|明記|朱印|印(?:を|が|の)|押印|スタンプ|ラベル|ヘッダー?|記載する|朱書|マーク|赤字|冒頭に|ファイル名に",
                      "handling": r"(?:持ち?出|複写|複製|コピー|写し|保管|廃棄|処分|送付|送信|施錠|印刷|閲覧|暗号|シュレッダ)", "area": r"エリア|区域|(?:場所|部屋|フロア)[^。\n]{0,20}(?:分け|入れ|だけ|まで)|執務室|立ち?入|入室|ゾーン|来訪者|来客|サーバ(?:ー)?室"}),
    "3-1-4-2①": yearly(r"(?:機密|秘密|情報の区分|区分と取扱|情報管理|情報資産|情報の取扱|情報取扱|取扱(?:い)?(?:ルール|規程|基準)|情報分類|秘密区分)"),
    "3-1-4-3①": ledger(_SECRET + r"|資産台帳|情報(?:管理)?台帳", {"info": r"情報(?:名|資産)?|名称|件名|資料|書類|データ", "manager": r"管理(?:者|責任者|担当)|責任者|担当者|オーナー", "dept": r"部署|部門|所管|課|所属", "place": r"保管(?:場所|先|方法)?|保存(?:場所|先)|場所|所在|格納", "until": r"期限|期間|保存年|廃棄(?:予定|時期)|まで", "to": r"開示|閲覧|共有(?:先|範囲)|提供先|アクセス|公開範囲|利用者", "contact": r"連絡先|内線|電話|メール|TEL"}, full=True),
    # 4 攻撃等の防御
    "4-1-1-1①": rule(_ID, {"give": r"付与|発行|新規|作成|登録|追加|開設|作る|作って", "change": r"変更|異動|修正", "remove": _DELETE + r"|退職", "ask": _ASK, "yes": _YES}, people=True, near=_ID + r"|申請|承認"),
    "4-1-1-2①": rule(_ID + r"|共用|共有", {"shared": r"(?:共有|共用|貸し?借り|使い回|貸与|一人|1人|ひとり|個人(?:ごと|別|に)|他人|複数(?:人|名))[^。\n]{0,70}(?:禁|しない|ない|記録|管理簿|特定|台帳|日報|ログ|不可|一つ|1つ|ID|アカウント)"}, near=_ID, watch=r"(?:共通|共用|共有)(?:の|で)?[^。\n]{0,20}(?:ID|アカウント|使)|だれが使ったか|誰が使ったか"),
    "4-1-1-3①": rule(_ID, {"unused": rf"(?:退職|不要|使用(?:し|され)な|使わ(?:な|れ)|未使用|利用(?:し|され)な|休眠|離任|契約(?:終了|満了)|辞め|長期|\d+\s*(?:日|か月|ヶ月|カ月)[^。\n]{{0,12}}(?:ログイン|利用|使用))[^。\n]{{0,90}}(?:{_DELETE})", "soon": _SOON}, near=_ID + "|退職|不要", skip=_ADMIN),
    "4-1-1-4①": rule(r"権限|アクセス権|閲覧権", {"revoke": rf"(?:異動|担当(?:替え|変更|が変)|役割|職務|不要|変わ|変更|兼務|役職|退職)[^。\n]{{0,80}}(?:権限|アクセス)?[^。\n]{{0,30}}(?:{_DELETE}|見直|変更|改め|戻)", "soon": _SOON}, near=r"権限|アクセス"),
    "4-1-2-1①": first(ledger(_SERVER + "|" + _DEV + r"|機器|システム", {"admin": r"(?:システム)?管理者|管理担当|運用担当|担当者?|見ている人|世話", "owner": r"責任者|オーナー|管理責任"}, rows=_SERVER + "|" + _DEV, full=True), rule(_SERVER + "|" + _DEV + r"|システム", {"admin": r"(?:システム|サーバ(?:ー)?|ネットワーク|機器)[^。\n]{0,20}(?:管理者|担当者)", "owner": r"責任者"}, near=r"サーバ|ネットワーク|機器|システム")),
    "4-1-2-2①": rule(_ADMIN, {"limited": r"限(?:定|る|り|ら)|のみ|だけ|必要(?:な|最小限|最低限)|最小|\d+\s*(?:名|人)", "shared": r"共有|共用|個人(?:ごと|別|に)|一人|1人|各自|貸|使用簿|記録|作業日報|誰が"}, near=_ADMIN),
    "4-1-2-3①": _least_rights,
    "4-1-2-4①": practice(r"開発|テスト環境|検証環境|本番|ステージング|prod", {"apart": r"(?:prod|本番)[^。\n]{0,40}(?:見るだけ|読み取り|閲覧のみ|変えられない|さわれない)|本番[^。\n]{0,80}(?:分離|分け|別|できない|できません|不可|付与し(?:て|な)|禁|限|切り離|権限(?:は|を)?(?:ない|持た)|アクセス)|(?:開発|テスト|検証)[^。\n]{0,60}(?:本番)[^。\n]{0,60}(?:ない|別|分|不可|禁|限)"}),
    "4-1-2-5①": first(ledger(_ADMIN, {"id": r"ID|アカウント|システム|対象|機器|サービス", "holder": r"だれ|誰|使う人|持っている人|保有|利用者|使用者|氏名|担当|付与(?:先|者)|所有|名前|社員|管理者名|保持"}), practice(_ADMIN, {"id": r"(?:台帳|一覧|リスト|管理表|IDaaS|ツール)[^。\n]{0,50}(?:管理|把握|記録|記載|登録)"}, near=_ADMIN)),
    "4-1-2-6①": _admin_removed,
    "4-1-2-7①": rule(_ADMIN, {"give": r"付与|発行|新規|作成|登録|追加", "change": r"変更|異動|修正", "remove": _DELETE, "ask": _ASK, "yes": _YES}, near=_ADMIN + r"|申請|承認"),
    "4-1-2-8①": either(rule(_ADMIN, {"who": r"(?:付与|発行|作成|変更|削除|登録|設定)[^。\n]{0,60}(?:のみ|限|だけ|行う|担当)|(?:のみ|だけ|限)[^。\n]{0,40}(?:付与|発行|作成|変更|削除)"}, near=_ADMIN + r"|管理者(?:の)?権限(?:の)?付与")),
    "4-1-2-8②": rule(_SERVER + "|" + _DEV + r"|設定変更|設定", {"who": r"(?:設定|構成)(?:内容)?(?:の|を)?(?:変更|作業)?[^。\n]{0,60}(?:のみ|限|だけ|以外[^。\n]{0,20}(?:ない|禁|不可)|権限)|(?:のみ|だけ|限)[^。\n]{0,40}(?:設定|変更)"}, near=_SERVER + "|" + _DEV + r"|設定"),
    "4-1-3-1①": practice(_ID + r"|認証|ログイン|ログオン|サインイン", {"auth": r"(?:ID|アカウント|個人|一人|各自|ひとり|全(?:員|社員|システム|端末))[^。\n]{0,70}(?:パスワード|認証|PIN|生体|ログイン|サインイン)|(?:ログイン|ログオン|サインイン|起動)[^。\n]{0,40}(?:必要|必須|求め|要求|入力)"}, watch=r"サインイン|ログイン|ログオン|認証|共通(?:の)?(?:ID|アカウント)", calm=r"多要素|二段階|2段階|リモート|来客|Wi-?Fi|VPN"),
    "4-1-3-2①": _mfa,
    "4-1-3-3①": practice(r"多要素|二要素|2要素|MFA|二段階|2段階|認証", {"factor": _FACTOR}),
    "4-1-3-4①": _mfa_length,
    "4-1-4-1①": _lock,
    "4-1-4-2①": _least,
    "4-1-5-1①": _default_password,
    "4-1-5-2①": rule(_PW, {"guess": r"(?:推測|類推|想像|容易|簡単|単純|辞書|氏名|名前|誕生日|生年月日|社名|会社名|連番|123|password|キーボード)[^。\n]{0,70}(?:禁|ない|避け|不可|使用し|用い|NG|ダメ|だめ|やめ)|(?:禁|ダメ|だめ|NG|使わない|いけない)[^。\n]{0,40}(?:名前|氏名|誕生日|生年月日|会社名|社名|推測|連番|1234|password|思いつく)"}, near=r"パスワード|PW|文字列|推測|類推"),
    "4-1-5-3①": _password_rule,
    "4-1-5-3②": _applied,
    "4-1-5-4①": rule(_PW, {"reuse": r"使い?(?:回|まわ)|流用|(?:同じ|同一)(?:の)?(?:パスワード|PW|もの)|(?:他|ほか)の[^。\n]{0,30}(?:と同じ|同一)|共通(?:の)?(?:パスワード|化)|サービスごと|システムごと|それぞれ(?:異|別|違)"}, near=r"パスワード|PW|使い回|同じもの"),
    "4-1-5-5①": _notice(_PW, r"文字|桁|推測|使い?回|設定(?:ルール|方法|の決まり)?|初期|変更|ルール|規程|細則|決まり"),
    "4-1-6-1①": rule(_PW, {"keep": r"(?:パスワード)?(?:管理(?:アプリ|ツール|ソフト)|マネージャ|1Password|Bitwarden|KeePass|LastPass)|(?:付箋|ふせん|メモ|紙|手帳|ノート|貼)[^。\n]{0,60}(?:施錠|鍵|禁|ない|保管)|(?:保管|管理)[^。\n]{0,20}(?:施錠|安全|厳重)|平文"}, near=r"パスワード|PW|パスワード管理"),
    "4-1-6-2①": rule(_PW + r"|漏", {"when": r"(?:漏え?い|漏洩|漏れ|もれ|流出|盗|知られ|見られ)[^。\n]{0,60}(?:疑|おそれ|恐れ|場合|とき|時|可能性|判明)|(?:通知|連絡|報道|ダークウェブ|不審なログイン|身に覚えのない)[^。\n]{0,50}(?:場合|とき|受けた|あった)"}, near=r"パスワード|PW|アカウント|認証情報|ID"),
    "4-1-6-2②": rule(_PW + r"|漏", {"change": r"(?:漏え?い|漏洩|漏れ|もれ|流出|疑|おそれ|恐れ|知られ|不審)[^。\n]{0,110}(?:変更|変え|再設定|リセット|再発行|出しなお)", "soon": _SOON + r"|まず|ただち|至急|ほかのことより先"}, near=r"パスワード|PW"),
    "4-1-6-3①": _both(_notice(_PW, r"保管|管理(?:アプリ|ツール|ルール)?|メモ|付箋|しまう|貼|覚え|マネージャ|漏|流出"), _notice(_PW, r"漏|もれ|流出|知られ|疑")),
    "4-1-7-1①": rule(r"アクセス権|権限|入退室|入室|立ち?入|鍵|カードキー|セキュリティカード|フォルダ", {"system": r"(?:アクセス権|権限|フォルダ|ファイル|システム|ログオン|ログイン)[^。\n]{0,80}(?:付与|設定|管理|限|申請|承認|与え)", "room": r"(?:サーバ(?:ー)?室|入退?室|立ち?入|施錠|鍵|カードキー|部屋|執務室|書庫)[^。\n]{0,80}(?:許可|限|申請|承認|管理|禁|記録|者)"}),
    "4-1-7-1②": rule(r"アクセス権|権限|入退室|入室|立ち?入|鍵|カードキー", {"ask": rf"(?:{_ASK})[^。\n]{{0,60}}(?:{_YES})|(?:{_YES})[^。\n]{{0,40}}(?:得|受け|要)", "least": r"必要(?:な|最小限|最低限)[^。\n]{0,30}(?:範囲|者|限|権限|人|情報)|最小限|業務上必要", "review": r"棚卸|見直|定期(?:的)?(?:に)?(?:確認|点検)|(?:年|半年|四半期|毎月)[^。\n]{0,20}(?:確認|点検|見直|棚卸)", "keep": r"台帳|管理簿|申請書[^。\n]{0,30}(?:保管|保存|管理)|記録[^。\n]{0,20}(?:保管|保存|残|管理)|一覧[^。\n]{0,20}(?:管理|記録|更新)"}, near=r"アクセス|権限|入退?室|立ち?入|鍵|カード|棚卸|申請|承認|台帳"),
    "4-2-2-1①": _yearly_training,
    "4-2-2-1②": _training_held,
    "4-2-2-2①": ledger(_TRAIN + r"|受講", {"what": r"内容|テーマ|科目|研修名|教育名|名称|題名|項目|タイトル|中身", "how": r"方法|形式|形態|手段|区分|種別|場所|やり方|実施の仕方", "when": r"日|時期|年月", "who": r"受講|参加|出席|人数|修了|状況|対象|氏名"}, full=True),
    "4-2-2-2②": _records_kept,
    "4-2-2-3①": yearly(r"(?:セキュリティ|情報|事故|インシデント)[^。\n]{0,30}(?:教育|訓練|研修|教材|講習)|(?:教育|訓練|研修|講習|教材|eラーニング)(?:の)?(?:内容|計画|資料|中身|実施内容)", r"見直|内容[^。\n]{0,12}(?:点検|確認|更新|改)|点検|評価|改善|レビュー|計画(?:の)?(?:検討|見直)"),
    "4-3-4-1①": rule(_BACKUP, {"what": r"対象|サーバ|データ|ファイル|システム|フォルダ|DB|データベース|メール", "often": r"毎(?:日|週|月|晩|時|朝)|日次|週次|月次|(?:1|一)\s*日\s*\d*\s*回|週\s*\d+\s*回|\d+\s*時間(?:ごと|毎)|夜間|頻度|周期|リアルタイム", "long": r"\d+\s*(?:世代|日(?:間|分)|週(?:間)?|か月|ヶ月|カ月|年)(?:間)?[^。\n]{0,15}(?:保管|保存|保持|残|分)|世代|保管期間|保存期間|残す期間"}, near=_BACKUP + r"|世代|周期|頻度"),
    "4-3-4-1②": _backup_done,
    "4-3-4-2①": practice(_BACKUP, {"far": r"遠隔|金庫|抜いて|別(?:の)?(?:拠点|場所|事業所|建物|サイト)|クラウド|オフサイト|オフライン|支店|支社|営業所|倉庫|データセンター|AWS|Azure|S3|取り外|外付け|テープ|貸金庫|物理的に"}, near=_BACKUP + r"|複製|同期"),
    "4-3-4-3①": either(_title(r"リストア|復元|戻し方|戻すとき|復旧手順", r"戻|復元|リストア|手順|復旧"), rule(_BACKUP + r"|リストア|復元", {"paper": r"(?:リストア|復元|戻す|戻し方)[^。\n]{0,40}(?:手順|方法|とおり|次の|選|実行|クリック)|手順書[^。\n]{0,30}(?:リストア|復元)"})),
    "4-4-1-1①": practice(r"ソフト|インストール|アプリ", {"locked": r"止める設定|(?:インストール|導入|追加|ソフト[^。\n]{0,10}入れ)[^。\n]{0,70}(?:制限|できない|できません|不可|禁|ブロック|権限|管理者|許可)|(?:許可|承認)[^。\n]{0,30}(?:していない|以外|外の)[^。\n]{0,40}(?:削除|無効|アンインストール|制限|ブロック)|ホワイトリスト|アプリ(?:ケーション)?制御|AppLocker|MDM|許可一覧"}, watch=r"(?:ソフト|アプリ|インストール)", calm=r"ウイルス|ライセンス|更新|保守|サポート|脆弱性"),
    "4-4-1-2①": practice(r"自動(?:実行|再生)|auto-?run|auto-?play|USB|外部記[憶録]媒体|グループポリシー|設定", {"off": r"(?:自動(?:実行|再生)|auto-?run|auto-?play|オートラン|オートプレイ)[^。\n]{0,60}(?:無効|オフ|OFF|禁止|しない|停止|切)|USB[^。\n]{0,40}(?:使用不可|使えない|接続(?:を)?(?:禁止|ブロック|不可)|制限)"},
                             extra=lambda m, r: _from_pcs(m, r, "off", lambda p: p.get("autorun_off") is True)),
    "4-4-1-3①": rule(_SERVER + "|" + _DEV + r"|設定変更|変更管理|構成変更", {"ask": rf"(?:設定|構成|変更|ルール)[^。\n]{{0,80}}(?:{_ASK})", "yes": rf"(?:{_YES})"}, near=r"設定|変更|構成"),
    "4-4-4-1①": _supported,
    "4-4-4-2①": first(ledger(_PC + "|" + _SERVER + r"|資産|ソフト", {"os": _OSCOL, "version": r"バージョン|版|ビルド|ソフト|アプリ|ブラウザ|Office"}), practice(r"ソフト|機器|資産|端末", {"os": r"(?:資産管理|MDM|Intune|Jamf|台帳|ツール|一覧)[^。\n]{0,60}(?:把握|管理|収集|確認)", "version": r"OS|バージョン|ソフト"})),
    "4-4-4-2②": practice(r"脆弱性|" + _PATCH + r"|JPCERT|IPA|JVN|注意喚起", {"news": r"(?:JPCERT|IPA|JVN|ベンダー?|メーカー?|製造元|Microsoft|マイクロソフト|公的機関|脆弱性情報|メールマガジン|メーリング|RSS)[^。\n]{0,120}(?:確認|収集|購読|受信|登録|把握|チェック|見|届|配信|入手|該当|適用|当て|\d{4}-\d)"}, where=("rule", "notice", "record")),
    "4-4-4-2③": _within_14,
    "4-4-4-2④": practice(_PATCH, {"instead": r"(?:適用でき(?:ない|なか)|間に合わ|遅れ|できない(?:場合|とき)|保留|見送|未適用|期限内)[^。\n]{0,100}(?:計画|代替|回避|無効|隔離|切り離|遮断|監視|記録|対策|制限)|対応計画|暫定(?:対策|対応|措置)|回避策|ワークアラウンド"}),
    "4-4-5-1①": _protected,
    "4-4-5-2①": rule(_AV + r"|スキャン", {"range": r"フル(?:スキャン)?|クイック|完全|全(?:ドライブ|ファイル|体|領域)|すべてのファイル|Cドライブ|スキャン(?:範囲|対象)|リアルタイム|常時", "often": r"毎(?:日|週|月|朝|晩)|週\s*(?:に)?\s*\d+\s*回|月\s*(?:に)?\s*\d+\s*回|日次|週次|月次|定時|\d+\s*時|昼休み|曜日|リアルタイム|常時"}, near=_AV + r"|スキャン"),
    "4-4-5-2②": _scan,
    "4-4-5-3①": practice(_AV + r"|パターン|定義ファイル|シグネチャ", {"fresh": r"(?:パターン(?:ファイル)?|定義(?:ファイル|ファイル)?|シグネチャ|エンジン)[^。\n]{0,70}(?:自動|最新|毎日|更新|1日|時間)|自動(?:更新|アップデート)[^。\n]{0,30}(?:パターン|定義)"}, extra=lambda m, r: _from_pcs(m, r, "fresh", lambda p: (999 if p.get("av_signature_age") is None else p["av_signature_age"]) <= 7)),
    "4-5-1-1①": _all_rows(_FW + r"|機器|設定", r"(?:初期|デフォルト|管理(?:者)?)(?:の)?(?:パスワード|PW)|リモート(?:管理|アクセス)", r"変更(?:済|ずみ)?|済|無効|○|◯|はい|実施|完了|固有|強固", bad=r"未|初期(?:値)?のまま|×|いいえ|不明|デフォルト(?:の)?まま|有効$", rows="", words=practice(_FW, {"all": r"(?:初期|デフォルト|出荷時|工場|買ったとき|管理(?:者|用)?|機械)[^。\n]{0,30}(?:パスワード|PW|もの|値)[^。\n]{0,50}(?:変更|変え)|リモート(?:管理|アクセス|ログイン)[^。\n]{0,30}(?:無効|オフ|禁止|停止)|外部からの管理[^。\n]{0,20}(?:無効|不可)"}, watch=r"パスワード|PW|出荷時|初期", within_topic=True, calm=r"パソコン|スマート|携帯|クラウド")),
    "4-5-1-2①": rule(_FW, {"how": r"(?:パスワード|PW)[^。\n]{0,60}(?:変更|変え|更新)[^。\n]{0,60}(?:手順|方法|次|する|画面|こと|以下|とき|\d[)）.])|(?:変更|更新)手順"}, near=r"パスワード|PW"),
    "4-5-1-3①": practice(_FW, {"strong": r"(?:1[0-9]|2[0-9]|[89])\s*(?:文字|桁)|多要素|MFA|強固|ランダム"}, near=_FW + r"|パスワード", watch=r"(?:管理(?:者|用)?|初期|納入時)[^。\n]{0,20}(?:パスワード|PW)|続けて間違え|ロック", calm=r"パソコン|PC|スマート|携帯|クラウド", within_topic=True),
    "4-5-1-4①": practice(_FW, {"deny": r"(?:通さない|閉じて)|(?:既定|デフォルト|原則|それ以外|その他|以外|全て|すべて|明示|暗黙|未許可|許可(?:していない|のない|されていない)|インバウンド|外部から|インターネットから|any)[^。\n]{0,70}(?:拒否|遮断|破棄|deny|ブロック|不許可|通さない|drop)"}),
    "4-5-1-5①": _inbound_rules,
    "4-5-1-6①": _fw_removed,
    "4-5-1-7①": practice(_FW, {"guard": r"(?:インターネット|外部|WAN|リモート|社外|遠隔|クラウド)[^。\n]{0,80}(?:多要素|MFA|二段階|2段階|証明書|IPアドレス|固定IP|制限|許可しない|できない|不可|無効|VPN|禁)"}, near=r"管理|設定|変更|ログイン|アクセス|操作"),
    # 5 攻撃等の検知
    "5-1-1-1①": practice(r"検知|遮断|防御|UTM|IPS|IDS|EDR|プロキシ|フィルタ|不正アクセス|DNS", {"in": r"通さない|(?:外部|インターネット|社外|外)[^。\n]{0,20}から[^。\n]{0,60}(?:検知|遮断|防|ブロック|侵入)|侵入(?:検知|防止)|IPS|不正侵入|双方|両方向|内外", "out": r"(?:社内|内部|端末|中)[^。\n]{0,20}(?:から|より)[^。\n]{0,60}(?:検知|遮断|ブロック|防)|不正(?:な)?(?:サーバ|サイト|通信先)|C&C|C2|URLフィルタ|Webフィルタ|ウェブフィルタ|DNS(?:フィルタ|セキュリティ)|アウトバウンド|出口|双方|両方向|内外|EDR|振る舞い"}),
    "5-1-1-2①": practice(r"ログ(?!イン|オン|アウト|オフ)|アラート|検知|警告|警報", {"looked": r"(?:ログ(?!イン|オン|アウト|オフ)|アラート|警告|警報|レポート)[^。\n]{0,70}(?:確認|分析|点検|見|チェック|レビュー|調)|(?:異常|不審)(?:な(?:通信|ログ|アクセス))?(?:は)?(?:なし|ありませんでした|見られ)"}, within=0),
    "5-1-1-2②": rule(_INC, {"line": r"線引き|(?:次|以下|下記|いずれか|該当)[^。\n]{0,60}(?:インシデント|事故(?:とする|とみなす|として))|(?:該当|当たる|当てはまる)[^。\n]{0,30}(?:もの|とき|場合)[^。\n]{0,30}(?:インシデント|事故)|(?:インシデント|事故)[^。\n]{0,30}(?:とは|の定義|の基準|判断基準|判定|レベル|区分|に該当|とみなす|として扱)|判断基準|重大度|レベル\s*[1-4１-４]"}),
    "5-1-1-2③": _judged,
    "5-1-1-3①": practice(r"アラート|通知|検知|UTM|EDR|IPS|警告|レポート", {"alert": r"(?:アラート|警告|検知|異常)[^。\n]{0,70}(?:メール|通知|届|発報|自動|即時|すぐ|Slack|Teams|リアルタイム|連絡|入る)|(?:メール|通知)[^。\n]{0,30}(?:届|送信|飛)", "report": r"レポート|報告書|速報|サマリ|月報|日報"}),
    # 6 インシデントへの対応
    "6-1-1-1①": either(_title(r"(?:インシデント|事故|緊急|トラブル|情報漏え?い|セキュリティ事)[^\n]{0,20}(?:対応|対処|手順|マニュアル|フロー|時の|発生|起き|とき)"), rule(_INC, {"paper": r"(?:報告|連絡|初動|対応)[^。\n]{0,60}(?:する|行う|こと|ない|ください)"}, near=_INC)),
    "6-1-1-1②": rule(_INC + r"|復旧|再発", {"found": r"(?:発見|気付|気づ|見つけ|検知|疑い|知った)[^。\n]{0,80}(?:報告|連絡|通報|知らせ|届|電話|書く)|第一発見|発見・?報告|一報|報告受付", "first": r"初動|初期対応|応急|すぐやる|切り離|Wi-?Fi\s*を切|ケーブル[^。\n]{0,10}抜|ネットワークから(?:外|切)|LANケーブル|遮断|隔離|停止|証拠保全|拡大(?:を)?防", "search": r"調査|調べ|原因(?:の)?(?:究明|特定|分析|を調)|影響範囲|解析|封じ込め|特定", "back": r"復旧|復元|再開|元に戻|戻す|リカバリ|再稼働|初期化", "last": r"最終報告|完了報告|結果(?:を)?(?:報告|まとめ)|報告書|再発防止|顛末|事後|終息|クローズ"}),
    "6-1-1-2①": _contacts(_INC + r"|緊急|CSIRT", {"inside": r"情シス|情報システム|責任者|社長|役員|担当|部長|課長|内線|委員|総務|管理者|施設長|本部", "outside": r"ベンダー?|保守|委託|弁護士|保険|JPCERT|IPA|株式会社|有限会社|サポート|取引先|業者|専門|相談窓口|事業者", "office": r"警察|個人情報保護委員会|(?:経済産業|総務|厚生労働|国土交通|農林水産)省|監督官庁|所管|市役所|区役所|県(?!外)|都庁|保健所|労働基準|厚生局|自治体|市(?:の|担当)"}),
    "6-1-1-2②": rule(_INC + r"|緊急", {"route": r"(?:報告|連絡|共有|通報|エスカレーション)[^。\n]{0,80}(?:ルート|経路|順|→|⇒|直ちに|速やか|まで|へ|に(?:報告|連絡)|こと|する)|(?:→|⇒)|連絡(?:ルート|体制|フロー|網)"}),
    "6-1-1-3①": rule(_INC + r"|緊急|CSIRT|対策本部", {"officer_duty": rf"(?:{_OFFICER}|社長|本部長|役員|代表|理事|部長)[^。\n]{{0,100}}(?:承認|指揮|決定|判断|統括|責任|指示|公表|説明|任命|本部長)", "dept_duty": rf"(?:{_DEPT}|CSIRT|対応チーム|担当者)[^。\n]{{0,100}}(?:調査|受付|判断|原因|対応|復旧|切り分け|分析|報告|記録|連絡|窓口|とりまとめ)"}),
    "6-1-1-4①": yearly(r"(?:インシデント|緊急|事故|CSIRT|対策本部|非常時|有事)[^。\n]{0,30}"),
    "6-1-1-5①": either(_title(r"(?:インシデント|事故|事案|トラブル|ヒヤリ|セキュリティ)[^\n]{0,20}(?:報告書|報告票|報告フォーマット|報告フォーム|報告様式|報告シート|連絡票|記録票)|報告(?:書|票|シート|フォーム|フォーマット|様式|テンプレ|の(?:ひな形|型))"), rule(_INC, {"paper": r"(?:様式|フォーマット|書式|フォーム|所定の|別紙|報告書|報告票|テンプレート)[^。\n]{0,60}(?:報告|記入|提出|使|記載|作成)|(?:報告)[^。\n]{0,40}(?:様式|フォーマット|書式|フォーム|別紙|テンプレート)"})),
    "6-1-1-6①": _shared_cases,
    "6-1-1-6②": _serious_shared,
    # 7 インシデントからの復旧
    "7-1-1-1①": rule(_BCP, {"goal": r"いつまでに|目標復旧|RTO|RPO|(?:\d+|[一二三四五六七八九十]+)\s*(?:時間|日|営業日|週間)(?:以内)?[^。\n]{0,40}(?:復旧|再開|戻|回復|継続)|(?:復旧|再開|回復)[^。\n]{0,40}(?:\d+|[一二三四五六七八九十]+)\s*(?:時間|日|営業日)", "cyber": r"サイバー|ランサム|不正アクセス|ウイルス|マルウェア|攻撃|暗号化され|乗っ取"}),
    "7-1-1-1②": rule(_BCP + r"|代替|手作業", {"means": r"代替|代わり|予備|テザリング|手作業|手書き|紙(?:の|で|伝票)|FAX|ファックス|待機系|クラウド(?:環境|側|に切)|バックアップ(?:から|データ)|復元|リストア|冗長|人手"}, near=_BCP + r"|代替|停止|使え|止ま|予備"),
}


def judge(key: str, m: Material) -> dict:
    spec = SPECS.get(key)
    if spec is None:              # a check of a newer sheet that this program does not know yet
        return {"status": NONE, "why": [["unknown_check", {}]], "need": {}, "evidence": [], "facts": {}}
    return beside(m, spec(m))


__all__ = ["SPECS", "judge", "PARTLY"]
