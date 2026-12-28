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

from ai_core import dates, words_en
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

# what an error or a change talks about, whatever kind somebody chose for it: (English words, Japanese words)
_TOPIC = {name: re.compile("|".join(filter(None, both)), re.I | re.A) for name, both in {
    "disk": (r"no space|enospc|errno 28|\bdisks?\b|(?:free|low on|out of|enough) (?:disk )?space|\b\d+ ?[GM]B (?:free|left)|\d ?% (?:full|used)|filled up|filling|could not allocate|allocate space|filegroup|tablespace|insufficient system resources|partition|quota|1653|\bWAL\b|log ?level|\bdebug\b|verbose|ORA-00257|archiver",
             r"ディスク|空き容量|容量(?:不足|が)|満杯|使用率|ログ(?:レベル|が肥大)|磁盘"),
    "cert": (r"certificate|\bcerts?\b|certbot|let'?s encrypt|\bssl\b|\btls\b|x509|handshake|self.signed|wildcard|\bissuer\b", r"証明書|中間証明|证书"),
    "cipher": (r"handshake|protocol version|unsupported protocol|cipher|TLS ?v?1\.[0-3]|sslv3|(?:legacy|common|old) (?:TLS|protocols?)|negotiation failed|hardening|security policy", r"暗号(?:方式|スイート)|セキュリティポリシー"),
    "login": (r"auth(?!ors?\b)|passw(?:or)?d|passphrase|\bpwd?\b|\bsvc|unauthori[sz]ed|access ?(?:is )?denied|forbidden|permission|privilege|\brights\b|\baccounts?\b|invalid[_ ]?(?:key|client|grant)|\bapi ?key|\b(?:ssh|host|public|private|signing|old|new) keys?\b|token|credential|\bcreds\b|log[- ]?(?:in|on)\b|sign[- ]?in\b|locked[- ]?out|lockout|\bMFA\b|\bSSO\b|\b40[13]\b|geo-?block|block ?list|web (?:filter|firewall)|\bdeny\b|ORA-28",
              r"パスワード|権限|アカウント|APIキー|トークン|ログオン|ロックアウト|公開鍵|鍵|公開|パブリック|密码"),
    "dns": (r"\bdns\b|nxdomain|resolv|name ?servers?\b|servfail|\bhosts\b|\bhostname|no such host|host not found|name or service|\bdomains?\b|registrar|\bC ?NAME\b|\bA record|\bMX\b|unknown host|getaddrinfo", r"名前解決|ネームサーバー|レコード|ドメイン"),
    "many": (r"too many|\b429\b|connection (?:slots|limit)|\bpool|max_connections|concurrent|workers? (?:are )?busy|max_?clients|queue|ORA-00020|\bthreads?\b|rate ?limit|throttl|overload|exhausted|\bWAF\b|session", r"接続(?:数|枠|プール)|同時接続|キュー|スレッド|回数制限|流量制限|セッション数"),
    "memory": (r"out ?of ?memory|\boom|memory|heap|swap(?!p)|\bRAM\b", r"メモリ"),
    "code": (r"syntax|exception|keyerror|typeerror|undefined|traceback|null ?pointer|module ?not ?found|no such (?:method|column|table|file)|stack ?trace|unknown column|does not exist|fatal error|critical error|plug-?in|\bPHP\b", r"参照"),
    "lock": (r"dead ?lock|lock wait|(?<!account )(?<!user )\block(?:s|ed)?\b(?! ?out)|blocked|uncommitted", r"ロック(?!アウト)|排他|コミット待ち"),
    "db": (r"\bsql|postgres|mysql|mariadb|oracle|\bora-|database|\bdb\b", r"データベース|数据库"),
    "route": (r"unreachable|no route|firewall|\bFW\b|router|\bvpn\b|\bswitch(?:es)?\b|\bports?\b|proxy|\brules?\b|\bVLAN|subnet|upstream|\bLB\b|load balancer|broadband|\bleased line|\bISP\b|\bNAT\b|(?<!bad )gateway|tunnel|patch panel|comms room|\bcables?\b|\bfibre\b|access points?|wi-?fi",
              r"ファイアウォール|ルーター|回線|スイッチ|ポート|プロキシ|ルール|セグメント|拠点間|ロードバランサ"),
    "time": (r"cron|task scheduler|\bschedule\b|time ?zone|\bBST\b|\bGMT\b|\bUTC\b|\bNTP\b|\bclocks?\b|start time|\b\d\d[:.]\d\d ?- ?\d\d[:.]\d\d\b", r"タスクスケジューラ|スケジュール|実行時刻|タイムゾーン|開始時刻|時刻"),
    "licence": (r"licen[cs]\w+|activation|not activated|subscription|\btrial\b|evaluation period", r"ライセンス"),
    "size": (r"\b413\b|\b552\b|too large|exceeds .{0,20}(?:size|limit)|\bmax(?:imum)?\.? (?:of )?\d+ ?[KMG]B|\d+ ?[KMG]B (?:max|limit)|(?:attachment|upload|message|mailbox|size) (?:size|limit)|attachments? max", ""),
    "scanner": (r"anti-?virus|virus scan|endpoint protection|\bdefender\b|\bEDR\b", ""),
    "power": (r"\bpower\b|\bUPS\b|\bPSU\b|breaker|electric|generator|\bmains\b", r"停電|電源|ブレーカー"),
}.items()}
_KIND_TOPIC = {"disk": "disk", "cert": "cert", "access": "login", "traffic": "many"}
_TOPIC_KIND = {"disk": "disk", "cert": "cert", "login": "access", "dns": "network", "route": "network", "many": "traffic", "power": "os", "time": "job"}
_SHARP = {"disk", "cert", "login", "dns", "memory", "lock", "many", "cipher", "licence", "size", "power"}          # if an error names one of these, a change that has nothing to do with it is less likely

# words with which people say that something was small, over, elsewhere or only announced
_COSMETIC = re.compile(r"(?i)\btypos?\b|wording|reword|spelling|footer|banner|slideshow|carousel|\b(?:image|picture|photo)s?\b|heading|colou?rs?\b|\blogos?\b|layout|\bdesign\b|sort order|robots|\bnotice\b|announcement|manual\b|documentation|readme|leaflet|poster|\bFAQ\b|hold music|how-to|user guide|opening (?:hours|times)|signature|out of office|\b(?:fav)?icons?\b|cosmetic|proper name|labelled")
_PLANNED = re.compile(r"(?i)\bplanned\b|\bplan(?:s|ning)? to\b|\bin advance\b|heads[- ]up|\breminder\b|next (?:week|month|year|quarter)|\bquot(?:e|ation)\b|\bmeeting\b|discuss|to be (?:done|replaced|decided)|looking at (?:options|replacing)")
_PEOPLE = re.compile(r"(?i)\bleavers?\b|\bstarters?\b|\bjoiners?\b|\btemps?\b|\bread[- ]only\b|\bread access\b|view(?:ing)? (?:access|rights)|two.factor|\bMFA\b|\b2FA\b|password reset|\b(?:logins?|accounts?|rights|access|passes|cards?) (?:for|to) (?:the|a|an|two|three|four|five|six|\d+|new)\b")
_SYSTEMIC = re.compile(r"(?i)\bsvc|\bservice|\bapi\b|\bkeys?\b|token|password(?! reset)|\bpwd?\b|polic(?:y|ies)|\brules?\b|session|expir|allowed|allow-?list|whitelist|\bgroups?\b|tidied|cleared|cleaned|disabled|revoke|old ones|credential|\bcreds\b")
_CALM = [(_COSMETIC, 1.6), (_PLANNED, 1.5), (_PEOPLE, 1.6), *((re.compile(p, re.I | re.A), n) for p, n in (
    (r"(?:finished|completed?|done|ended|resolved|restored|\bover)\b[^.]{0,20}$|successful|(?:no|without) errors|back to normal|\ball (?:clear|good|fine|ok)\b", 1.0),
    (r"\bno (?:changes?|impact|issues?|problems?|effect|downtime)\b|nothing (?:changed|unusual|else|replugged)|unchanged|as (?:usual|normal|always)|\bnormal\b(?! \d)|usual (?:level|range|load|peak|for)|still disabled|not (?:in use|used|live)|\bunused\b|\bstable\b|\bonly (?:the|touches|affects|changes)\b", 1.5),
    (r"(?:sending|tested|checked|verified|tests?|works?|working|running|looks?|looking|came up)[^.]{0,20}\b(?:ok|good|fine|passed|normally|clean)\b|\b(?:fine|ok|good) (?:since|afterwards|after)|\bafterwards\b|came (?:back|through)|\b(?:up|back) again\b|by (?:itself|themselves)|straight away|clicked through|nothing odd|quicker|no complaints|smoke test|(?:all|services) green", .9),
    (r"staging|\btest (?:server|system|environment|box|machine|site|copy)|training (?:system|copy|site|database)|\bUAT\b|\bdev\b|development|sandbox|pre-?prod|intranet (?:page|news|notice)|\bmonitoring\b|check interval|\balert(?:s|ing)?\b", 2.2),
    (r"\b(?:daily|nightly|weekly|monthly|yearly|routine|regular)\b|every (?:day|night|morning|week|month)|same (?:as|time) (?:last|every)|as every", 1.3),
    (r"calendar|bank holiday|\b(?:\d+|two|three|four|five|six|ten) (?:more |new )?(?:products|customers|suppliers|items|staff|users|titles|handsets|extensions)\b", 1.2),
    (r"文言|誤字|フッター|バナー|画像(?:を)?(?:差し替え|追加)|見出し|色(?:を|味)|デザイン|レイアウト|並び順|並び替え|ロゴ|robots|お知らせ(?:欄|文|の)|案内(?:文|表示)|マニュアル|手順書|ドキュメント|readme", 1.6),
    (r"(?:正常(?:に)?(?:終了|完了)|完了(?!後)|終了(?!後)|終わり|済み?[。\s）)]*$|解消|復旧(?:済|しました)|無事)", 1.0),
    (r"変更なし|変化なし|影響なし|問題なし|異常なし|(?:平常|いつも|普段|通常)(?:並み|どおり|通り|の範囲|程度|の)|安定|無効のまま|未使用|使っていない", 1.5),
    (r"(?:送信|動作|表示|確認|負荷試験|疎通|テスト|稼働)[^。]{0,6}(?:OK|ok|良好|正常)|その後(?:も)?(?:正常|問題)", .9),
    (r"予定(?:の|です|を|$)|事前(?:案内|告知|連絡)|案内メール|来週|来月|見積|相談|検討|打ち合わせ", 1.5),
    (r"検証環境|ステージング|テスト環境|開発環境|検証機|開発用|staging|社内掲示|監視(?:の|間隔|設定|しきい)|アラートの", 2.2),
    (r"毎(?:朝|日|週|晩|月)|定時|日次|週次|月次|定例|同じ(?![くD])|例年", 1.3),
    (r"カレンダー|(?:祝日|休業日|休診日)(?:の|を)|件(?:を)?(?:追加|登録|削除)|(?:商品|顧客|社員)(?:マスタ|データ)の(?:登録|追加)", 1.2),
    (r"退職|アルバイト|パートさん|閲覧(?:権限|のみ|用)|(?:新人|新入|異動)|アカウント(?:を)?(?:\S{0,6})(?:追加|発行|停止|作成|無効)|二段階認証", 1.6),
))]
_VERSION = re.compile(r"(?i)\d\.\d|\bv\d|releas|roll(?:ed|ing)? out|deploy|version|updat|upgrad|plug-?in|hotfix|fixpack|install|migrat|theme|template|new (?:app|widget|theme|template|feature)")
_WORDING = re.compile(r"(?i)\b(?:wording|heading|titles?|text|home ?page|templates?|layout|design|pages?|banner|labels?|renamed?|rebrand\w*)\b|文言|見出し|タイトル|表記|トップ|テンプレート|レイアウト|デザイン|ページ")

# what a change does
_CROWD = re.compile(r"(?i)newsletter|mailing|mailshot|\b(?:letters?|leaflets?|flyers?|e?-?mails?) (?:went|are|is|goes|go|gone) out|survey|campaign|\badverts?\b|\bon (?:the )?(?:tv|radio|telly)\b|\b(?:general|flash|online|spring|summer|autumn|winter|january) sale\b|\bon sale\b|pre-?sale|black friday|\bQR code|special offer|give-?away|competition|went viral|\b(?:bookings?|registrations?|enrolments?|applications?) opens?\b|results day")
_TOOK = re.compile(r"(?i)\b(?:removed?|deleted?|took out|taken out|closed|cleared|tidied|cancelled|dropped|disabled|revoked|retired|decommissioned|blocked|(?:switched|turned) off|is off|off (?:at|as|for)|gone)\b|\blet .{0,30}\bgo\b")
_EVERYWHERE = re.compile(r"(?i)\b(?:all|every|each)(?: of)?(?: the| our)? (?:servers?|machines?|VMs?|computers?|systems?|PCs)\b|\beverywhere\b")
_LOADS = re.compile(r"(?i)\b(?:load(?:ing|ed)?|import(?:ing|ed)?|cop(?:y|ied|ying)|upload(?:ing|ed)?|restor(?:e|ing|ed)|snapshots?|scan(?:ning|ned)|archiv\w+)\b")
_OFTEN = re.compile(r"(?i)\bhourly\b|\bevery (?:hour|(?:\d+|few|five|ten|fifteen|thirty) (?:min|sec)\w*)\b|\bmore often\b")
_BIG_JOB = re.compile(r"一括|大量|全件|\d+\s*万件|取り?込み|再構築|インデックス|移行|バックアップ|集計|再計算|フル|bulk|re-?index|vacuum|\bfull\b|\ball (?:products|customers|orders|records|rows|items)\b|\d[\d,.]*\s*(?:million|m|k|thousand)\b|import|re-?build|\bindex|migrat|back-?up|totals|re-?calculat|re-?sync|export|archiv|integrity check|(?:year|month)[- ]end|stock-?take|histor(?:y|ic)", re.I)
_STARTED = re.compile(r"(?i)開始|\bstart(?:ed|s|ing)?\b|kicked off|set off|(?:still|now) running|under ?way|in progress")
_FINISHED = re.compile(r"(?i)終了|完了|正常終了|終わり|\b(?:finished|completed?|done|ended|closed|ok|successful(?:ly)?|exported|released|imported fine)\b|(?:no|without) errors|\b(\d+) ?(?:of|/) ?\1\b")
_SOLVED = re.compile(r"(?i)解消|復旧|予定|案内|resolved|restored|\bfixed\b|all clear|back to normal|\bplanned\b|\bscheduled\b|\bnotice\b|announce|no downtime")
_TROUBLE = re.compile(r"(?i)\belevated\b|degraded|\boutage\b|\bincident\b|investigating|\bproblems?\b|\b(?:is|are|went) down\b|unavailable|disruption|\bdelays?\b")
_CLEANED = re.compile(r"(?i)(?:掃除|削除|整理|増設|拡張|減)|\bclean|\bclear(?:ed|ing)|\bdelet|tidied|\bpurg|\bfreed|\bextend|\bexpand|\badded (?:\d+ ?[GT]B|space|a disk)|has space again")

# when a change begins to count, and when something ends
_RESTART = r"(?:re-?start|re-?boot|re-?load|re-?cycl)(?:s|e|ed|ing)?"
_LATER = re.compile(rf"(?i)\b(?:next|after (?:a|the)|until|needs?|requires?|pending|with the|on|at the)\b[^.;]{{0,18}}\b{_RESTART}\b|\b(?:not|n't|yet|without|still to)\b[^.;]{{0,18}}\b{_RESTART}\b|\b{_RESTART}\b[^.;]{{0,12}}\b(?:later|needed|required|pending|to follow|outstanding|not done|tonight|tomorrow|at the weekend|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b|next (?:boot|log-?on)"
                    r"|(?:次(?:回|の)|再起動|再読み込み|リロード|リサイクル|reload|restart)[^。]{0,12}(?:反映|有効|効く|適用|のとき|まで|後|必要|予定|未|してい?な|せず|なし|まだ)|(?:反映|適用)は|(?:再起動|リロード|再読み込み)(?:は)?(?:して(?:い)?ない|まだ|未|せず|なし|後日)")
_WOKEN = re.compile(r"(?i)re-?start|re-?boot|reload|re-?cycl(?:ed|ing)|power.?cycled|\bbounced\b|fail(?:ed)? ?over\b|redeploy|rolled out|\breleased?\b|\bpatch(?:ed|es)\b|windows updates?|再起動|再読み込み|リロード|リサイクル|入れ替え後|デプロイ|リリース")
_ENDS = re.compile(r"(?i)\bexpir|\bvalid (?:un)?til|\bvalid to\b|\bruns? out|\bends?\b|\buntil\b|\btill\b|\bold (?:key|password|token|certificate|cert|one)s?\b|switch(?:ed|es)? off|cut-?over|有効期限|期限|失効|有効|まで|旧(?:キー|鍵|パスワード|トークン)|切り?替え日")
_LEFT = re.compile(r"(?i)(?:残り(?:日数)?|あと|期限まで|days left\W{0,3}|\b(?:expir(?:es?|ing)|ends?|runs? out|due) in)\s*(\d+)\s*(?:日|days?|\b)|(\d+)\s*days? (?:left|remaining|to go)")
_GONE = re.compile(r"(?i)切れ(?:た|まし)|expired")
_RENEWED = re.compile(r"(?i)renewed|replaced|\bnew (?:one|cert)|入れ替え|更新")
_SLOWLY = re.compile(r"(?i)じわじわ|徐々に|少しずつ|(?:数|何)(?:か|ヶ|カ)月|gradual|(?:ここ)?数週間|\bcreep|\bcrept|slowly|bit by bit|getting (?:slower|worse)|(?:for|over) (?:the (?:last|past) )?(?:\w+ )?(?:weeks|months)")
_DATE = re.compile(r"(?<![\d/.])(1[0-2]|0?[1-9])\s*[/月]\s*(3[01]|[12]\d|0?[1-9])(?![\d/])")
_DAY_EN = rf"(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?(?: of)?[ -]?{words_en.MONTH}\b|\b{words_en.MONTH} \d{{1,2}}(?:st|nd|rd|th)?\b(?!:)|(?<![\d/.])(?P<d>[0-3]?\d)/(?P<m>[01]?\d)(?:/\d{{2,4}})?(?![\d/])"
_NAMED = re.compile(rf"(?P<front>\b\w+ (?:the )?)?(?:{_DAY_EN}|(?P<nth>\b[0-3]?\d)(?:st|nd|rd|th)\b|\b(?P<week>mon|tue|wed|thu|fri|sat|sun)(?:s|rs|urs|sday|nesday|rsday|urday|day)?\b|(?P<month>\b(?:end of (?:the |this )?month|(?:with|at) the month(?: end)?|first of (?:the |next )?month)\b)|\bin (?P<in>\d+) days\b|(?P<weekend>\b(?:at the|over the|this|the) weekend\b)|(?P<night>\b(?:tonight|this evening|(?:at|from) midnight)\b)|(?P<tomorrow>\btomorrow\b))", re.I)
_BY = re.compile(r"(?i)\b(?:last|since|every|each|a|for|before|usual)\b")
_WEEK = "mon tue wed thu fri sat sun".split()

# how much
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:[%％]|per ?cent)")
_FREE = re.compile(r"(?i)(?P<n>\d+(?:\.\d+)?)\s*(?P<unit>%|per ?cent|[GMT]B)\s*(?:of (?:disk )?space )?(?:free|left|remaining|available)|(?:free|left|remaining)(?: (?:disk )?space)?\W{0,3}(?:only |just )?(?P<n2>\d+(?:\.\d+)?)\s*(?P<unit2>%|per ?cent|[GMT]B)")
_OF = re.compile(r"(?i)(\d+(?:\.\d+)?) ?(?:[GT]B )?(?:of|/) ?(\d+(?:\.\d+)?) ?[GT]B")
_TIMES = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:倍|x\b|×|times\b)")
_FOLD = {"doubled": 2, "twice": 2, "tripled": 3, "three times": 3, "quadrupled": 4, "four times": 4, "five times": 5, "six times": 6, "ten times": 10, "dozen times": 12, "twenty times": 20}
_ARROW = re.compile(r"([\d,]+(?:\.\d+)?)\D{0,14}(?:→|->|から|⇒|\bto\b)\D{0,4}([\d,]+(?:\.\d+)?)")
_USUALLY = re.compile(r"(?i)([\d,]+(?:\.\d+)?)[^\d(]{0,25}\(?\b(?:usual(?:ly)?|normal(?:ly)?|average|avg\.?|instead of|against|vs\.?)\D{0,12}([\d,]+(?:\.\d+)?)")
_RUSH = re.compile(r"(?i)\b(?:spikes?|surge|rush|flood(?:ed)?|swamped|hammer(?:ed|ing)?|crawlers?|\bbots?|ddos)\b")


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


_COMMON = _words("system server service site management screen data app office online main internal daily nightly システム サーバー サービス サイト 管理 連携 送信 画面 データ アプリ 業務 基幹 夜間 API DB Web")


def _relation(change: dict, service: str, needs: dict[str, int], users: dict, names: set[str], text: str) -> str:
    target = _norm(change.get("target"))
    if target == service:
        return "same"
    if target in needs:
        return "needed"
    if not target:          # nobody wrote where: the text may say it
        said = [n for n in names if len(n) > 1 and re.search(rf"(?i)(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", text)]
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


def _size(kind: str, text: str, left: int | None = None) -> float | None:
    """How big is it? About -2 (nothing) to +1.5 (a lot). None: no number was given."""
    if kind == "disk":
        found = [float(x) for x in _PCT.findall(text)]
        if m := _FREE.search(text):          # "3 GB left", "4% free", "free space 4%"
            n, unit = float(m["n"] or m["n2"]), (m["unit"] or m["unit2"]).upper()
            found = [100 - n if unit[0] in "%P" else 100 if unit == "MB" else 0 if unit == "TB" else 96 if n < 2 else 91 if n < 6 else 86 if n < 12 else 50]
        elif not found and (m := _OF.search(text)):          # "46 of 50 GB"
            found = [100 * float(m[1]) / (float(m[2]) or 1)]
        if not found or _CLEANED.search(text):
            return -1.2 if found else None
        top = found[-1]
        return 2.2 if top >= 95 else 1.2 if top >= 90 else .2 if top >= 85 else -.8 if top >= 80 else -2
    if kind == "traffic":
        ratio = None
        if m := _TIMES.search(text):
            ratio = float(m[1])
        elif said := next((n for w, n in _FOLD.items() if w in text.lower()), 0):
            ratio = said
        elif m := _USUALLY.search(text):          # "900 a minute (usually 60)"
            a, b = (float(x.replace(",", "") or 0) for x in m.groups())
            ratio = a / b if b else None
        elif m := _ARROW.search(text):
            a, b = (float(x.replace(",", "") or 0) for x in m.groups())
            ratio = b / a if a else None
        elif m := re.search(r"([+-])\s*(\d+)\s*[%％]", text):
            ratio = 1 + (1 if m[1] == "+" else -1) * float(m[2]) / 100
        if ratio is None:
            return -2.2 if re.search(r"(?i)\b(?:normal|usual)\b", text) else 1.2 if _RUSH.search(text) else None
        return 1.8 if ratio >= 5 else 1.2 if ratio >= 3 else .3 if ratio >= 2 else -1 if ratio >= 1.5 else -2.2
    if kind == "cert" and _GONE.search(text) and not _RENEWED.search(text):
        return 2.0
    if kind == "cert" and left is not None:
        return 1.5 if left <= 1 else .3 if left <= 7 else -2.5
    return None


def _left(text: str) -> int | None:
    m = _LEFT.search(text)
    return int(m[1] or m[2]) if m else None


def _due(text: str, at: datetime, start: datetime) -> datetime | None:
    """A note names a day to come (28 October, the 1st, Tuesday, the end of the month, tonight), and the stop is on this day or in the night after it.

    12/10 is 12 October in an English note and 10 December in a Japanese one. A Japanese note is only read for dates that end something.
    """
    out, today = [], datetime(at.year, at.month, at.day)

    def add(year: int, month: int, day: int) -> None:
        try:
            out.append((datetime(year + (month - 1) // 12, (month - 1) % 12 + 1, day), 36))
        except ValueError:
            pass
    if not words_en.is_english(text):
        for m in _DATE.finditer(text) if _ENDS.search(text) else ():
            add(start.year, int(m[1]), int(m[2]))
        return next((d for d, _ in out if 0 <= (start - d).total_seconds() < 2 * 86400), None)
    for m in _NAMED.finditer(text):
        if _BY.search(m["front"] or ""):          # every Monday, last Monday, normal for a Tuesday
            continue
        if m["week"]:
            out.append((today + timedelta(days=(_WEEK.index(m["week"].lower()) - at.weekday() - 1) % 7 + 1), 36))
        elif m["nth"]:
            add(at.year, at.month + (int(m["nth"]) < at.day), int(m["nth"]))
        elif m["month"]:
            add(at.year, at.month + 1, 1)
        elif m["in"] or m["tomorrow"]:
            out.append((today + timedelta(days=int(m["in"] or 1)), 36))
        elif m["weekend"]:
            out.append((today + timedelta(days=(5 - at.weekday()) % 7), 60))
        elif m["night"]:
            out.append((today + timedelta(hours=18), 16))
        elif m["d"]:
            add(at.year, int(m["m"]), int(m["d"]))
        elif found := dates.day(re.sub(r"(?i)^\w+ (?:the )?", "", m[0]) if m["front"] else m[0], at.year):
            add(*map(int, found.split("-")))
    return next((d for d, hours in out if d > today and 0 <= (start - d).total_seconds() < hours * 3600), None)


def _unused(at: datetime, start: datetime) -> bool:
    """A night or a weekend and at most three working hours (Monday to Friday, 8 to 18) between the two: nobody has used the change in earnest yet."""
    return (start - at).total_seconds() > 4 * 3600 and sum(t.weekday() < 5 and 8 <= t.hour < 18 for n in range(int((start - at).total_seconds() // 3600)) for t in [at + timedelta(hours=n + 1)]) <= 3


def _score(c: dict, failure: dict, start: datetime, needs: dict, users: dict, names: set[str], restarts: list, error_topics: set[str], past: list[dict]) -> dict:
    kind, text = c.get("kind") if c.get("kind") in KINDS else "other", _norm(c.get("text"))
    english = words_en.is_english(text)
    symptom, error = failure["symptom"], _norm(failure.get("text"))
    at, why = when(c["at"]), []

    def add(points: float, code: str, **params) -> float:
        why.append({"code": code, "points": round(points, 2), "params": params})
        return points
    hours = (start - at).total_seconds() / 3600
    mine, fits = topics(text), _FIT.get(symptom, _FIT["http_5xx"])
    due = _due(text, at, start)
    crowd = bool(_CROWD.search(text)) and symptom in ("slow", "timeout", "http_5xx") and kind not in ("cert", "disk", "job") and (hours <= 30 or due is not None)
    like = "traffic" if crowd and fits["traffic"] > fits[kind] else next((k for t, k in _TOPIC_KIND.items() if t in mine & error_topics and fits[k] > fits[kind]), kind) if kind == "other" and english else kind          # "other": the words say what it was
    fit = 3 if "scanner" in mine and symptom in ("slow", "timeout") else fits[like]
    points = add(fit, "fit" if fit >= 2 else "fit_weak", kind=like, symptom=symptom)

    rel = _relation(c, failure["service"], needs, users, names, text)
    if rel == "open" and _EVERYWHERE.search(text):
        rel = "likely"
    greedy = symptom in ("slow", "timeout") or bool(error_topics & {"many", "lock"})
    points += add({"same": 2.4, "needed": 1.7, "likely": 1.6, "open": .8, "user": 1.0 if greedy and (crowd or kind in ("deploy", "config", "job", "traffic")) else -1.5, "other": -1.9}[rel], f"rel_{rel}", target=c.get("target") or "")

    # time: close is suspicious; but some things work with a delay, and they say so
    often = kind == "job" and bool(_OFTEN.search(text))
    share = .5 ** (max(0.0, hours) / (72 if often else 24 if crowd else _HALF[like]))
    points += add(2.6 * share + (.8 if -.04 <= hours <= .5 else 0), "near" if hours <= 1 else "before", minutes=round(hours * 60))
    wake = next((r for r in restarts if at < r["at"] <= start + timedelta(seconds=AFTER) and (start - r["at"]).total_seconds() < 12 * 3600 and r["id"] != c["id"] and (not r["target"] or r["target"] == (c.get("target") or r["target"]))), None)
    if _LATER.search(text):
        points += add(3.2, "woke_up", at=wake["at"].isoformat()) if wake else add(-.5, "not_yet") if hours < 1 else 0
    elif wake and english and (kind in ("config", "os") or kind == "access" and _SYSTEMIC.search(text)) and not _WOKEN.search(text) and (wake["at"] - at).total_seconds() > 2 * 3600:          # nobody wrote it, but the first restart after it may have been the first time it counted
        points += add(1.6, "maybe_woke", at=wake["at"].isoformat())
    if due:
        points += add(3.0, "ran_out" if _ENDS.search(text) else "its_day", date=due.date().isoformat())

    left = _left(text)
    if left is None and kind == "cert" and (m := re.search(r"\b(\d+) days?\b", text)):
        left = int(m[1])
    if kind == "cert" and left is not None and not due and -1 <= hours / 24 - left <= 1.2:          # "4 days left", four days ago
        points += add(4.0, "ran_out", date=(at + timedelta(days=left)).date().isoformat())
    elif kind == "cert" and left is None and not due and _GONE.search(text) and not _RENEWED.search(text):
        points += add(4.0, "ran_out", date=at.date().isoformat())
    waited = any(w["code"] in ("woke_up", "maybe_woke", "ran_out", "its_day") for w in why)
    if english and (kind in ("deploy", "config") or kind == "network" and symptom != "dns_failed") and not waited and _unused(at, start):          # a name that is gone fails at once, also at night
        points += add(1.0, "first_use")
    elif hours > 30 and kind in ("deploy", "config", "network", "os", "job") and not waited and not often:
        points += add(-1.0, "worked_since", hours=round(hours))
    elif c.get("fine") and kind in ("deploy", "config", "network", "access", "other") and not waited:
        points += add(-min(1.8, .6 * c["fine"]), "fine_after", n=c["fine"])
    if _SLOWLY.search(error):
        points += add(-2.0, "crept")

    mine |= {_KIND_TOPIC[kind]} if kind in _KIND_TOPIC else {"disk"} if kind == "job" and _LOADS.search(text) else set()
    if kind == "job" and _BIG_JOB.search(text) and _STARTED.search(text):          # it holds what it reads
        mine |= {"lock"}
    if kind == "cert" and left is not None and left > 7 and not waited:
        mine -= {"cert"}
    person = english and kind == "access" and not _SYSTEMIC.search(text)          # one more person, not a change for a system
    if person:
        mine -= {"login"}
    both = (error_topics & mine) - {"db", "route"}
    if both:
        points += add(2.6, "error_says", topic=sorted(both)[0], text=error[:120])
    elif error_topics & mine:
        points += add(1.0, "error_says", topic=sorted(error_topics & mine)[0], text=error[:120])
    elif error_topics & _SHARP and kind not in ("deploy", "config", "os", "depend") or english and kind == "access" and len(_words(error)) >= 3:          # a wrong password says so
        points += add(-1.2, "error_other")
    if both and english and symptom in ("dns_failed", "http_4xx", "connect_failed") and _TOOK.search(text):
        points += add(1.0, "took_away")
    shared = sorted((_words(text) - _words(c.get("target") or "") - _words(failure["service"])) & _words(error), key=len, reverse=True)
    if shared and not both:
        points += add(min(1.6, .8 * len(shared)), "same_words", words=shared[:3])

    size = _size(kind, text, left)
    if size:
        points += add(size, "big" if size > 0 else "small_number")
    if kind == "job" and symptom in ("slow", "timeout") and (often or _BIG_JOB.search(text) and hours < 6):
        points += add(.7, "big_job")
    skip = [_COSMETIC] * (kind in ("job", "traffic", "disk")) + [_PLANNED] * (due is not None)          # a job may load pictures; and what was planned is no plan any more when its day has come
    calm = max((n for p, n in _CALM if p not in skip and p.search(text)), default=0)
    if person:
        calm = max(calm, 1.6)
    if english and kind == "deploy" and not _VERSION.search(text):          # a page with news, not a new version
        calm = max(calm, .8)
    if symptom == "keyword_missing" and _WORDING.search(text):          # the page may be fine, and only the word that was looked for is gone
        calm = 0
        points += add(1.5, "wording")
    if kind == "job" and _FINISHED.search(text) and not _STARTED.search(text):
        calm = max(calm, 2.4)
    if kind == "depend" and _SOLVED.search(text) and not due:
        calm = max(calm, 2.4)
    elif kind == "depend" and _TROUBLE.search(text):
        points += add(1.5, "in_trouble")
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
    restarts = [{"id": c["id"], "at": when(c["at"]), "target": _norm(c.get("target"))} for c in inside if _WOKEN.search(_norm(c.get("text"))) and not _LATER.search(_norm(c.get("text")))]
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
