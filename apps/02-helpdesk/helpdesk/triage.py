"""Category and a second look for emergencies. Rules first; the local model may only add to them."""
from __future__ import annotations

import json
import re
import unicodedata

from ai_core.errors import AIError

from . import urgent
from .desk import CATEGORIES

_RULES = {
    "network": r"VPN|Wi-?Fi|無線|LAN|ネット(?!ショップ)|回線|ルーター|テザリング|共有(?:フォルダ|ドライブ)|つなが|繋が|通信|网络|连不上|共享文件夹|network|internet|shared folder",
    "account": r"パスワード|サインイン|ログイン|アカウント|ロックされ|認証|権限|入社|異動|退職|二段階|ワンタイム|密码|账号|登录|权限|password|sign[ -]?in|log[ -]?in|account|permission",
    "mail": r"メール|Outlook|署名|予定表|カレンダー|Teams|Zoom|会議で|オンライン会議|Web会議|チャット|マイク|添付|迷惑|邮件|会议|日历|e-?mail|calendar|meeting|microphone",
    "device": r"複合機|プリンタ|印刷|モニター|ディスプレイ|画面が|キーボード|マウス|充電|バッテリ|電源|起動しない|スマホ|スマートフォン|携帯|ヘッドセット|ケーブル|HDMI|USB|カメラ|スピーカー|熱|異音|打印|显示器|键盘|print|monitor|keyboard|battery|cable",
    "software": r"ソフト|アプリ|インストール|更新|アップデート|Windows|Excel|エクセル|Word|ワード|PowerPoint|PDF|ライセンス|フリーズ|固ま|エラー|マクロ|软件|安装|更新|install|update|licen[cs]e|software|excel|crash",
}
_COMPILED = {k: re.compile(v, re.I) for k, v in _RULES.items()}
_SYSTEM = (
    "あなたは社内の問い合わせ窓口の受付係です。相談を読み、JSONだけを出力します。\n"
    "u：次のどれかが実際に起きているなら、その記号を選びます。迷ったら none ではなく、近いものを選びます。\n"
    "lost＝会社の物、鍵、社員証、書類がない・忘れてきた・盗まれた\n"
    "phishing＝怪しいメール、SMS、サイトが来た。そこで何かを押した・入力した\n"
    "malware＝警告画面が出る、勝手に動く、ファイルが急に開けない、知らないUSBやファイルを開いた\n"
    "leak＝違う相手に送った、見せてはいけない人に見えている、貼る場所を間違えた\n"
    "intrusion＝自分がしていないログイン、承認の通知、設定の変更がある\n"
    "outage＝自分だけでなく、部署や階の人たちも使えない\n"
    "none＝使い方の質問、申請や手続き、1人だけの不具合、備品の相談\n"
    "c：network＝VPN・Wi-Fi・ネット・共有フォルダー、account＝サインイン・パスワード・権限・入社や異動、device＝パソコンや複合機などの機械、"
    "software＝アプリ・更新・Excelの使い方、mail＝メール・予定表・チャット・オンライン会議、other＝会議室・空調・備品など、ITではないもの")
# Own examples, short. They show the model that everyday wording counts, too.
_EXAMPLES = [("名刺入れごとカードキーが無くて、たぶん喫茶店です", "lost", "other"), ("パスワードの変え方を教えてください", "none", "account"),
             ("銀行からメールが来て番号を打ったけど、差出人が英語でした", "phishing", "mail"), ("印刷が薄いです", "none", "device"),
             ("A社の請求書をB社の担当の方に付けてしまって", "leak", "mail"), ("私は寝ていたのに、昨夜だれかが入った記録があります", "intrusion", "account"),
             ("となりの席も、その向こうも、メールが動きません", "outage", "mail"), ("防犯の研修はいつですか", "none", "other"),
             ("更新の案内が毎日出て、うっとうしいです", "none", "software"), ("私の席だけWi-Fiが遅いです", "none", "network")]
_SCHEMA = {"type": "object", "properties": {"u": {"type": "string", "enum": [*urgent.KINDS, "none"]}, "c": {"type": "string", "enum": list(CATEGORIES)}},
           "required": ["u", "c"], "additionalProperties": False}


def by_rules(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text)
    counts = {k: len({m.lower() for m in p.findall(norm)}) for k, p in _COMPILED.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] else "other"


def _messages(text: str) -> list[dict]:
    out = [{"role": "system", "content": _SYSTEM}]
    for example, u, c in _EXAMPLES:
        out += [{"role": "user", "content": f"相談：{example}"}, {"role": "assistant", "content": json.dumps({"u": u, "c": c})}]
    return [*out, {"role": "user", "content": f"相談：{text[:1500]}"}]


def warm_up(runtime) -> None:
    """Lets the model read the fixed part once, so that the first inquiry does not have to wait for it."""
    try:
        for _ in runtime.stream(_messages("テスト"), 1, 0, _SCHEMA):
            pass
    except AIError:
        pass


def by_model(gateway, text: str) -> dict | None:
    """Always the model on this PC, whatever the settings say. None when there is none."""
    if not gateway.local_ready():
        return None
    try:
        raw, _ = gateway.text(_messages(text), "triage", local_only=True, max_tokens=30, temperature=0, schema=_SCHEMA)
        data = json.loads(raw)
    except (AIError, ValueError):
        return None
    if data.get("c") not in CATEGORIES:
        return None
    kind = data.get("u")
    return {"category": data["c"], "urgent": kind if kind in urgent.KINDS else ""}
