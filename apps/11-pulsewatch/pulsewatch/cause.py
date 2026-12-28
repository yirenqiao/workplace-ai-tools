"""What changed before it stopped, and which of these changes fits? Plain rules, no AI, and every point has a reason that is shown.

judge() takes one failure and the changes before it. It gives each change points for: how well this kind of change explains this kind of
failure, whether it touched the thing that failed (or something it needs), how long before, and what the error message says. It takes
points away for changes that say themselves that they are harmless. If nothing gets enough points, the answer is "nothing found": an
honest answer, because disks break and memory leaks without anybody having changed anything.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timedelta

from ai_core.textindex import TextIndex, tokenize

KINDS = ("deploy", "config", "cert", "disk", "traffic", "depend", "network", "os", "job", "access", "other")
DAYS, AFTER = 7, 125          # how far back; and how many seconds a sign may be seen after the stop (checks run in intervals)
STRONG, ENOUGH = 6.8, 4.8

# how well does a change of this kind explain this failure? 0 = hardly ever, 3 = typical
_FIT = {
    "connect_failed": dict(deploy=2, config=2, cert=.5, disk=1.5, traffic=.5, depend=1.5, network=2.5, os=3, job=.5, access=1, other=1),
    "timeout": dict(deploy=1.5, config=2, cert=.3, disk=1.3, traffic=2.5, depend=2.5, network=2.5, os=1.5, job=2, access=.8, other=1),
    "slow": dict(deploy=2, config=2, cert=0, disk=1.5, traffic=3, depend=2, network=1.5, os=1, job=3, access=.3, other=1),
    "http_5xx": dict(deploy=3, config=2.5, cert=.5, disk=2, traffic=1.8, depend=2.5, network=1, os=1.8, job=1.2, access=2, other=1),
    "http_4xx": dict(deploy=2.3, config=2.5, cert=.5, disk=.3, traffic=.8, depend=1, network=1, os=.8, job=.3, access=3, other=1),
    "tls_error": dict(deploy=.8, config=1.8, cert=3.5, disk=.2, traffic=0, depend=.5, network=1.2, os=1.5, job=0, access=.5, other=.8),
    "dns_failed": dict(deploy=.3, config=1.8, cert=.3, disk=.5, traffic=.2, depend=2, network=3.5, os=1.8, job=.2, access=.8, other=1),
    "keyword_missing": dict(deploy=3, config=2.5, cert=.2, disk=1, traffic=.5, depend=2.3, network=.7, os=.7, job=1.8, access=1.5, other=1.3),
    "beat_missing": dict(deploy=2, config=2.5, cert=1, disk=2.3, traffic=.5, depend=2, network=1.8, os=2.5, job=1.5, access=2.5, other=1),
}
_FIT["bad_response"] = _FIT["http_5xx"]
# hours until half of the suspicion is gone. A certificate or a password can wait for days, a rush of visitors cannot
_HALF = dict(deploy=20, config=40, cert=120, disk=60, traffic=1.2, depend=1.5, network=36, os=10, job=3, access=72, other=24)

# what an error or a change talks about, whatever kind somebody chose for it
_TOPIC = {name: re.compile(p, re.I | re.A) for name, p in {
    "disk": r"no space|enospc|errno 28|disk (?:is )?full|ディスク|空き容量|容量(?:不足|が)|満杯|使用率|quota|1653|\bWAL\b|ログ(?:レベル|が肥大)|磁盘|ORA-00257|archiver",
    "cert": r"certificate|証明書|\bcert\b|certbot|\bssl\b|\btls\b|x509|中間証明|handshake|证书",
    "cipher": r"handshake|protocol version|cipher|暗号(?:方式|スイート)|TLS ?v?1\.[0-3]|sslv3|セキュリティポリシー",
    "login": r"auth|password|passwd|パスワード|unauthori[sz]ed|access ?denied|forbidden|permission|権限|アカウント|invalid[_ ]?key|APIキー|api key|token|トークン|credential|login failed|ログオン|ロックアウト|公開鍵|鍵|\b40[13]\b|公開|パブリック|ORA-28|密码",
    "dns": r"\bdns\b|nxdomain|resolv|名前解決|ネームサーバー|レコード|servfail|hosts|ドメイン",
    "many": r"too many (?:connections|requests)|\b429\b|connection slots|接続(?:数|枠|プール)|pool|max_connections|同時接続|workers? (?:are )?busy|max_?clients|キュー|ORA-00020|スレッド|回数制限|流量制限|rate ?limit|\bWAF\b|session|セッション数",
    "memory": r"out of memory|\boom|memory|メモリ|heap|swap",
    "code": r"syntax|exception|keyerror|typeerror|undefined|traceback|null ?pointer|module ?not ?found|no such (?:method|column|table|file)|stack ?trace|unknown column|does not exist|参照",
    "lock": r"dead ?lock|lock wait|ロック(?!アウト)|blocked|排他|コミット待ち|table is locked",
    "db": r"\bsql|postgres|mysql|oracle|\bora-|database|データベース|\bdb\b|数据库",
    "route": r"unreachable|no route|firewall|ファイアウォール|\bFW\b|ルーター|\bvpn\b|回線|スイッチ|ポート|proxy|プロキシ|ルール|セグメント|拠点間|upstream|\bLB\b|ロードバランサ",
    "time": r"cron|タスクスケジューラ|スケジュール|実行時刻|タイムゾーン|開始時刻|時刻",
}.items()}
_KIND_TOPIC = {"disk": "disk", "cert": "cert", "access": "login", "traffic": "many"}
_SHARP = {"disk", "cert", "login", "dns", "memory", "lock", "many", "cipher"}          # if an error names one of these, a change that has nothing to do with it is less likely

# words with which people say that something was small, over, elsewhere or only announced
_CALM = [(re.compile(p, re.I | re.A), n) for p, n in (
    (r"文言|誤字|フッター|バナー|画像(?:を)?(?:差し替え|追加)|見出し|色(?:を|味)|デザイン|レイアウト|並び順|並び替え|ロゴ|robots|お知らせ(?:欄|文|の)|案内(?:文|表示)|マニュアル|手順書|ドキュメント|readme", 1.6),
    (r"(?:正常(?:に)?(?:終了|完了)|完了(?!後)|終了(?!後)|終わり|済み?[。\s）)]*$|解消|復旧(?:済|しました)|無事)", 1.0),
    (r"変更なし|変化なし|影響なし|問題なし|異常なし|(?:平常|いつも|普段|通常)(?:並み|どおり|通り|の範囲|程度|の)|安定|無効のまま|未使用|使っていない", 1.5),
    (r"(?:送信|動作|表示|確認|負荷試験|疎通|テスト|稼働)[^。]{0,6}(?:OK|ok|良好|正常)|その後(?:も)?(?:正常|問題)", .9),
    (r"予定(?:の|です|を|$)|事前(?:案内|告知|連絡)|案内メール|来週|来月|見積|相談|検討|打ち合わせ", 1.5),
    (r"検証環境|ステージング|テスト環境|開発環境|検証機|開発用|staging|社内掲示|監視(?:の|間隔|設定|しきい)|アラートの", 2.2),
    (r"毎(?:朝|日|週|晩|月)|定時|日次|週次|月次|定例|同じ(?![くD])|例年", 1.3),
    (r"カレンダー|(?:祝日|休業日|休診日)(?:の|を)|件(?:を)?(?:追加|登録|削除)|(?:商品|顧客|社員)(?:マスタ|データ)の(?:登録|追加)", 1.2),
    (r"退職|アルバイト|パートさん|閲覧(?:権限|のみ|用)|(?:新人|新入|異動)|アカウント(?:を)?(?:\S{0,6})(?:追加|発行|停止|作成|無効)|二段階認証", 1.6),
)]
_WORDING = re.compile(r"文言|見出し|タイトル|表記|トップ|テンプレート|レイアウト|デザイン|ページ")
_LATER = re.compile(r"(?:次(?:回|の)|再起動|再読み込み|リロード|リサイクル|reload|restart)[^。]{0,12}(?:反映|有効|効く|適用|のとき|まで|後|必要|予定|未|してい?な|せず|なし|まだ)|(?:反映|適用)は|(?:再起動|リロード|再読み込み)(?:は)?(?:して(?:い)?ない|まだ|未|せず|なし|後日)")
_ENDS = re.compile(r"(?:有効期限|期限|失効|有効|まで|旧(?:キー|鍵|パスワード|トークン)|切り?替え日)")
_DATE = re.compile(r"(?<![\d/.])(1[0-2]|0?[1-9])\s*[/月]\s*(3[01]|[12]\d|0?[1-9])(?![\d/])")
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*[%％]")
_TIMES = re.compile(r"(\d+(?:\.\d+)?)\s*倍")
_ARROW = re.compile(r"([\d,]+(?:\.\d+)?)\D{0,14}(?:→|->|から|⇒)\D{0,4}([\d,]+(?:\.\d+)?)")
_SLOWLY = re.compile(r"じわじわ|徐々に|少しずつ|(?:数|何)(?:か|ヶ|カ)月|gradual|(?:ここ)?数週間")
_LEFT = re.compile(r"(?:残り(?:日数)?|あと|期限まで)\s*(\d+)\s*日")
_BIG_JOB = re.compile(r"一括|大量|全件|\d+\s*万件|取り?込み|再構築|インデックス|移行|バックアップ|集計|再計算|フル|bulk|reindex|vacuum", re.I)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text or ""))


def when(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromtimestamp(value) if isinstance(value, (int, float)) else datetime.fromisoformat(value)


def topics(text: str) -> set[str]:
    return {name for name, p in _TOPIC.items() if p.search(text)}


def _words(text: str) -> set[str]:
    return {w for w in tokenize(text) if not w.isdigit() and len(w) > 1}


def _needs(service: str, depends: dict[str, list[str]]) -> dict[str, int]:
    """Everything the service needs, with the number of steps to it."""
    out, todo = {}, [(service, 0)]
    while todo:
        name, n = todo.pop(0)
        for d in depends.get(name, []):
            if d not in out and d != service:
                out[d] = n + 1
                todo.append((d, n + 1))
    return out


_COMMON = _words("システム サーバー サービス サイト 管理 連携 送信 画面 データ アプリ 業務 基幹 夜間 API DB Web")


def _relation(change: dict, service: str, needs: dict[str, int], users: dict, names: set[str], text: str) -> str:
    target = _norm(change.get("target"))
    if target == service:
        return "same"
    if target in needs:
        return "needed"
    if not target:          # nobody wrote where: the text may say it
        said = [n for n in names if len(n) > 1 and n in text]
        if service in said:
            return "same"
        if any(n in needs for n in said):
            return "needed"
        if said:
            return "other"
        return "likely" if (_words(service) - _COMMON) & _words(text) else "open"
    if service in users.get(target, ()):          # it uses the thing that failed, and may have asked too much of it
        return "user"
    return "other"


def _size(kind: str, text: str) -> float | None:
    """How big is it? About -2 (nothing) to +1.5 (a lot). None: no number was given."""
    if kind == "disk":
        found = [float(x) for x in _PCT.findall(text)]
        if not found or re.search(r"(?:掃除|削除|整理|増設|拡張|減)", text):
            return -1.2 if found else None
        top = found[-1]
        return 2.2 if top >= 95 else 1.2 if top >= 90 else .2 if top >= 85 else -.8 if top >= 80 else -2
    if kind == "traffic":
        ratio = None
        if m := _TIMES.search(text):
            ratio = float(m[1])
        elif m := _ARROW.search(text):
            a, b = (float(x.replace(",", "") or 0) for x in m.groups())
            ratio = b / a if a else None
        elif m := re.search(r"([+-])\s*(\d+)\s*[%％]", text):
            ratio = 1 + (1 if m[1] == "+" else -1) * float(m[2]) / 100
        if ratio is None:
            return None
        return 1.8 if ratio >= 5 else 1.2 if ratio >= 3 else .3 if ratio >= 2 else -1 if ratio >= 1.5 else -2.2
    if kind == "cert" and re.search(r"切れ(?:た|まし)|expired", text):
        return 2.0
    if kind == "cert" and (m := _LEFT.search(text)):
        return 1.5 if int(m[1]) <= 1 else .3 if int(m[1]) <= 7 else -2.5
    return None


def _score(c: dict, failure: dict, start: datetime, needs: dict, users: dict, names: set[str], restarts: list, error_topics: set[str], past: list[dict]) -> dict:
    kind, text = c.get("kind") if c.get("kind") in KINDS else "other", _norm(c.get("text"))
    symptom, error = failure["symptom"], _norm(failure.get("text"))
    at, why = when(c["at"]), []

    def add(points: float, code: str, **params) -> float:
        why.append({"code": code, "points": round(points, 2), "params": params})
        return points
    hours = (start - at).total_seconds() / 3600
    points = add(_FIT.get(symptom, _FIT["http_5xx"])[kind], "fit" if _FIT.get(symptom, _FIT["http_5xx"])[kind] >= 2 else "fit_weak", kind=kind, symptom=symptom)

    rel = _relation(c, failure["service"], needs, users, names, text)
    greedy = symptom in ("slow", "timeout") or bool(error_topics & {"many", "lock"})
    points += add({"same": 2.4, "needed": 1.7, "likely": 1.6, "open": .8, "user": 1.0 if greedy and kind in ("deploy", "config", "job", "traffic") else -1.5, "other": -1.9}[rel], f"rel_{rel}", target=c.get("target") or "")

    # time: close is suspicious; but some things work with a delay, and they say so
    share = .5 ** (max(0.0, hours) / _HALF[kind])
    points += add(2.6 * share + (.8 if -.04 <= hours <= .5 else 0), "near" if hours <= 1 else "before", minutes=round(hours * 60))
    if _LATER.search(text):
        r = next((r for r in restarts if at < r["at"] <= start + timedelta(seconds=AFTER) and (start - r["at"]).total_seconds() < 6 * 3600 and (not r["target"] or r["target"] == (c.get("target") or r["target"]))), None)
        points += add(3.2, "woke_up", at=r["at"].isoformat()) if r else add(-.5, "not_yet") if hours < 1 else 0
    if _ENDS.search(text):
        for m in _DATE.finditer(text):
            try:
                day = datetime(start.year, int(m[1]), int(m[2]))
            except ValueError:
                continue
            if 0 <= (start - day).total_seconds() < 2 * 86400:
                points += add(3.0, "ran_out", date=f"{int(m[1])}/{int(m[2])}")
                break

    left = _LEFT.search(text)
    if kind == "cert" and left and not any(w["code"] == "ran_out" for w in why) and -1 <= hours / 24 - int(left[1]) <= 1.2:          # "4 days left", four days ago
        points += add(4.0, "ran_out", date=f"{(at + timedelta(days=int(left[1]))):%m/%d}")
    if hours > 30 and kind in ("deploy", "config", "network", "os", "job") and not any(w["code"] in ("woke_up", "ran_out") for w in why):
        points += add(-1.0, "worked_since", hours=round(hours))
    elif c.get("fine") and kind in ("deploy", "config", "network", "access", "other") and not any(w["code"] in ("woke_up", "ran_out") for w in why):
        points += add(-min(1.8, .6 * c["fine"]), "fine_after", n=c["fine"])
    if _SLOWLY.search(error):
        points += add(-2.0, "crept")

    mine = topics(text) | ({_KIND_TOPIC[kind]} if kind in _KIND_TOPIC else set())
    both = (error_topics & mine) - {"db", "route"}
    if both:
        points += add(2.6, "error_says", topic=sorted(both)[0], text=error[:120])
    elif error_topics & mine:
        points += add(1.0, "error_says", topic=sorted(error_topics & mine)[0], text=error[:120])
    elif error_topics & _SHARP and kind not in ("deploy", "config", "os", "depend"):
        points += add(-1.2, "error_other")
    shared = sorted((_words(text) - _words(c.get("target") or "") - _words(failure["service"])) & _words(error), key=len, reverse=True)
    if shared and not both:
        points += add(min(1.6, .8 * len(shared)), "same_words", words=shared[:3])

    size = _size(kind, text)
    if size:
        points += add(size, "big" if size > 0 else "small_number")
    if kind == "job" and symptom in ("slow", "timeout") and _BIG_JOB.search(text) and hours < 6:
        points += add(.7, "big_job")
    calm = max((n for p, n in _CALM if p.search(text)), default=0)
    if symptom == "keyword_missing" and _WORDING.search(text):          # the page may be fine, and only the word that was looked for is gone
        calm = 0
        points += add(1.5, "wording")
    if kind == "job" and re.search(r"終了|完了|正常終了|終わり", text) and not re.search(r"開始", text):
        calm = max(calm, 2.4)
    if kind == "depend" and re.search(r"解消|復旧|予定|案内", text):
        calm = max(calm, 2.4)
    if calm:
        points += add(-calm, "says_harmless")
    if c.get("undone_at") and c.get("cured"):
        points += add(2.5, "undone_cured", minutes=round((when(c["cured"]) - when(c["undone_at"])).total_seconds() / 60, 2))
    elif c.get("undone_at") and when(c["undone_at"]) < start:
        points += add(-3, "undone_before")
    before = [p for p in past if p.get("cause_kind") == kind and p.get("symptom") == symptom and p.get("service") in (failure["service"], c.get("target"))]
    if before:
        points += add(.8, "seen_before", id=before[0].get("id"))
    return {"id": c["id"], "kind": kind, "points": round(points, 2), "relation": rel, "minutes": round(hours * 60, 3), "why": why}


def judge(failure: dict, changes: list[dict], depends: dict[str, list[str]] | None = None, past: list[dict] | None = None, after: float = AFTER) -> dict:
    """failure: service, started_at, symptom, text. changes: id, at, kind, target, text. depends: {service: [services it needs]}.

    fine (if known): how many checks after the change were still all right. Returns {found, candidates: [{id, points, level, why}], looked_at}. level: strong, possible, weak.
    """
    depends, past = depends or {}, past or []
    failure = failure | {"service": _norm(failure["service"])}
    depends = {_norm(k): [_norm(x) for x in v] for k, v in depends.items()}
    start, needs = when(failure["started_at"]), _needs(failure["service"], depends)
    names = {_norm(n) for n in (*depends, *(x for v in depends.values() for x in v))}
    inside = [c for c in changes if start - timedelta(days=DAYS) <= when(c["at"]) <= start + timedelta(seconds=after if c.get("kind") in ("depend", "disk", "traffic", "cert") else 1)]
    users = {n: set(_needs(n, depends)) for n in names}
    restarts = [{"at": when(c["at"]), "target": _norm(c.get("target"))} for c in inside if re.search(r"再起動|再読み込み|リロード|リサイクル|reload|restart|reboot|入れ替え後|デプロイ|リリース", _norm(c.get("text")), re.I) and not _LATER.search(_norm(c.get("text")))]
    error_topics = topics(_norm(failure.get("text"))) | ({"cert"} if failure["symptom"] == "tls_error" else {"dns"} if failure["symptom"] == "dns_failed" else set())
    rows = sorted((_score(c, failure, start, needs, users, names, restarts, error_topics, past) for c in inside), key=lambda r: -r["points"])
    for r in rows:
        r["level"] = "strong" if r["points"] >= max(STRONG, rows[0]["points"] - 1.5) else "possible" if r["points"] >= ENOUGH else "weak"
    return {"found": bool(rows) and rows[0]["points"] >= ENOUGH, "candidates": rows, "looked_at": len(inside), "topics": sorted(error_topics)}


def similar(failure: dict, past: list[dict], kind: str = "", top: int = 3) -> list[dict]:
    """Past outages that look alike: same effect, same place, same kind of cause, same words. past: id, service, symptom, text, cause_kind, cause, fix."""
    if not past:
        return []
    said = f"{_norm(failure.get('text'))} {_norm(failure.get('changed'))}"
    index = TextIndex([f"{_norm(p.get('text'))} {_norm(p.get('cause'))} {_norm(p.get('fix'))}" for p in past])
    cover = {r["index"]: r["coverage"] for r in index.search(said, len(past))} if said.strip() else {}
    mine, out = topics(said) - {"db", "route", "code"}, []
    for i, p in enumerate(past):
        why, points = [], 0.0
        if p.get("symptom") == failure["symptom"]:
            points += 1.6
            why.append("symptom")
        if _norm(p.get("service")) == _norm(failure["service"]):
            points += 1.0
            why.append("service")
        if kind and p.get("cause_kind") == kind:
            points += 2.2
            why.append("kind")
        shared = mine & topics(f"{_norm(p.get('text'))} {_norm(p.get('cause'))}")
        if shared:
            points += 1.5
            why.append("topic")
        points += 2 * math.sqrt(cover.get(i, 0))
        if points >= 4.6 and ("kind" in why or "topic" in why):
            out.append({"id": p["id"], "points": round(points, 2), "why": why})
    return sorted(out, key=lambda r: -r["points"])[:top]
