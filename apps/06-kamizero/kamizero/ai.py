"""What the language model may do here: point at a line for a field that the rules did not find, choose an account title from a list,
and smooth the wording of a letter. It reads no amounts into the books: every value it points at has to stand in the paper, and it is
always shown to a person first."""
from __future__ import annotations

import json
import re

from ai_core import verify
from ai_core.errors import AIError

from .check import MUST, WANTED
from .tray import HEAD, Tray, alike, read_value

ASK = {"issuer": "この紙を出した会社や店の名前（宛名の会社ではない）", "reg_no": "登録番号（Tと13桁）", "number": "請求書番号や伝票番号", "date": "発行日や取引の日付", "due": "支払期限", "recipient": "宛名の会社", "total": "支払う合計の金額"}
ACCOUNT_OF = {"仕入高": "売る商品、製品の材料や部品", "消耗品費": "工具、手袋、洗剤、電球など、使って減る物", "事務用品費": "文房具、コピー用紙、封筒", "荷造運賃": "荷物の運送、配送、チャーター便、宅配便、梱包", "旅費交通費": "社員の電車、タクシー、出張の宿泊",
              "通信費": "電話、インターネット、切手", "水道光熱費": "電気、ガス、水道", "修繕費": "建物や機械の修理、保守、交換工事", "外注費": "加工、設計、デザイン、制作の依頼", "支払手数料": "銀行、税理士、紹介などの手数料", "広告宣伝費": "広告、チラシ、看板、サイトの宣伝",
              "会議費": "会議の弁当、お茶、会場", "接待交際費": "取引先との食事、贈り物", "福利厚生費": "社員の健康診断、懇親会、制服、休憩室の飲み物", "新聞図書費": "本、新聞、雑誌", "地代家賃": "事務所、倉庫、駐車場の賃料", "保険料": "火災や自動車の保険",
              "リース料": "コピー機や機械を借りる料金", "車両費": "ガソリン、車検、車の修理", "租税公課": "印紙、税金", "雑費": "ほかのどれにも入らないもの"}
ACCOUNTS = tuple(ACCOUNT_OF)
_FIND = """あなたは帳票を読む係です。【紙の文字】から、たずねられた項目の値が書かれている行を探します。
1. 値は、行の中の文字をそのまま写す。直したり、計算したりしない。
2. 書かれていなければ line を 0 にする。推測しない。
3. 宛名の会社と、紙を出した会社を取り違えない。"""
_MAIL = """あなたは経理の担当者です。【下書き】のメールを、失礼のない自然な文に整えます。
数字、日付、会社名、番号は、下書きのまま写す。新しい事実や数字を足さない。本文だけを書く。"""


def compare(reply: str, draft: str) -> dict:
    """Are the figures, days and numbers of the draft still there, and no others?"""
    text = re.sub(r"^```\w*\n|\n```$", "", reply.strip())
    text = re.sub(r"(?<=[\d%]) (?=[ぁ-んァ-ヶ一-龠])|(?<=[ぁ-んァ-ヶ一-龠]) (?=[\d%])", "", text)          # 「1,998 円」: some models like spaces
    new = verify.check_numbers(text, [draft])
    missing = [n for n in dict.fromkeys(re.findall(r"T\d{13}|\d[\d,]{2,}円|\d{4}年\d{1,2}月\d{1,2}日", draft)) if n not in text]
    return {"text": text, "new_numbers": new, "missing": missing, "ok": not new and not missing}


class Ask:
    def __init__(self, core, tray: Tray):
        self.core, self.tray = core, tray

    def find(self, pid: int, confirmed: bool = False) -> dict:
        """{"found": {field: {"value", "page", "box", "text"}}, "dropped": n, "model", "place"}"""
        r = self.tray.row(pid)
        rec = self.tray.record(r)
        if rec is None:
            raise AIError("paper_not_read")
        have = {k: (rec["fields"].get(k) or {}) for k in HEAD}
        # only what is missing. What was read but is doubtful is for a person: there the model was wrong more often than the rules
        wanted = [k for k in HEAD if k in ASK and have[k].get("value") is None and have[k].get("by") != "person" and (k == "number" or k in WANTED.get(rec["type"]["value"], MUST))]
        taken = {have[a].get("value") for a in ("issuer", "recipient", "date", "due", "reg_no")} - {None} | set(self.tray.own())
        if not wanted:
            return {"found": {}, "dropped": 0, "asked": []}
        ps = [p for p in rec["pieces"] if p["text"].strip()][:160]
        text = "\n".join(f"[{n}] {p['text']}" for n, p in enumerate(ps, 1))
        schema = {"type": "object", "properties": {k: {"type": "object", "properties": {"line": {"type": "integer"}, "text": {"type": "string"}}, "required": ["line", "text"]} for k in wanted}, "required": wanted}
        ask = "\n".join(f"- {k}：{ASK[k]}" for k in wanted)
        reply, info = self.core.gateway.text([{"role": "system", "content": _FIND}, {"role": "user", "content": f"【紙の文字】\n{text}\n\n【探す項目】\n{ask}"}], "find_field", floor="confidential", confirmed=confirmed, max_tokens=500, schema=schema, temperature=0)
        try:
            data = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
        except ValueError as exc:
            raise AIError("model_error", status="JSON") from exc
        found, dropped = {}, 0
        for k in wanted:
            a = data.get(k) or {}
            n, said = a.get("line"), str(a.get("text") or "").strip()
            if not isinstance(n, int) or n == 0 or not said:
                continue
            source = ps[n - 1] if 1 <= n <= len(ps) and verify.quote_exists(said, ps[n - 1]["text"]) else next((p for p in ps if verify.quote_exists(said, p["text"])), None)
            value = read_value(k, said) if source else None
            if value is None or value in taken and k != "total" or k == "issuer" and any(alike(value, o) > .8 for o in taken if isinstance(o, str)):          # not in the paper, not what was asked for, or already another field
                dropped += 1
                continue
            found[k] = {"value": value, "page": source["page"], "box": source["box"], "text": source["text"]}
        return {"found": found, "dropped": dropped, "asked": wanted, "model": info.get("model", ""), "place": info.get("destination", "")}

    def account(self, pid: int, confirmed: bool = False) -> dict:
        """The account title: the one that was used for this vendor before, otherwise a choice from the list."""
        r = self.tray.row(pid)
        rec = self.tray.record(r)
        if rec is None:
            raise AIError("paper_not_read")
        known = next((v for v in self.tray.vendors() if v["vkey"] == r["vkey"] and v["account"]), None)
        if known:
            return {"account": known["account"], "by": "vendor"}
        names = "、".join(str((i["cells"].get("name") or {}).get("value") or "") for i in rec["items"][:12])
        issuer = (rec["fields"].get("issuer") or {}).get("value") or ""
        schema = {"type": "object", "properties": {"account": {"type": "string", "enum": list(ACCOUNTS)}}, "required": ["account"]}
        reply, info = self.core.gateway.text([{"role": "system", "content": "会社が買ったものに合う勘定科目を、一覧の説明を読んで1つ選びます。"}, {"role": "user", "content": "【一覧】\n" + "\n".join(f"{a}：{b}" for a, b in ACCOUNT_OF.items()) + f"\n\n【買ったもの】\n取引先：{issuer}\n品名：{names or '（明細なし）'}"}], "pick_account", floor="confidential", confirmed=confirmed, max_tokens=40, schema=schema, temperature=0)
        picked = next((a for a in ACCOUNTS if a in reply), None)
        if picked is None:
            raise AIError("model_error", status="JSON")
        return {"account": picked, "by": "ai", "model": info.get("model", "")}

    def mail(self, pid: int, draft: str, confirmed: bool = False) -> dict:
        reply, info = self.core.gateway.text([{"role": "system", "content": _MAIL}, {"role": "user", "content": f"【下書き】\n{draft}"}], "write_mail", floor="confidential", confirmed=confirmed, max_tokens=700, temperature=.2)
        return compare(reply, draft) | {"model": info.get("model", "")}


# ---------------------------------------------------------------- the letter, without a model
def _yen(n) -> str:
    return f"{int(n):,}円"


def _day(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{y}年{int(m)}月{int(d)}日"


def letter(rec: dict, own: str) -> dict | None:
    """A letter to the vendor about what is wrong with the paper. Only what the vendor has to correct, in Japanese, all figures from the program."""
    f = {k: (c or {}).get("value") for k, c in rec["fields"].items()}
    kind, points = rec["type"]["value"], []
    for x in rec["findings"]:
        p = x["params"]
        if x["code"] == "tax_wrong":
            points.append(f"{p['rate']}%対象の金額{_yen(p['base'])}に対する消費税額が、{_yen(p['tax'])}と記載されています。計算では{_yen(p['right'])}（1円未満切り捨ての場合）になります。")
        elif x["code"] == "line_rounding":
            points.append(f"{p['rate']}%対象の消費税額が{_yen(p['tax'])}と記載されています。明細ごとに端数を処理した合計のようです。適格請求書では、1枚につき税率ごとに1回だけ端数を処理するため、{_yen(p['right'])}（1円未満切り捨ての場合）になると思われます。")
        elif x["code"] == "total_wrong":
            points.append(f"合計が{_yen(p['total'])}と記載されていますが、内訳を足すと{_yen(p['right'])}になります。")
        elif x["code"] == "items_wrong":
            points.append(f"明細の合計は{_yen(p['sum'])}ですが、税抜や税込の合計（{_yen(p['right'])}）と合いません。")
        elif x["code"] == "reg_wrong":
            points.append(f"登録番号が{p['number']}と記載されていますが、番号の検査用数字が合いません。")
        elif x["code"] == "reg_missing":
            points.append("登録番号の記載が見当たりません。登録がおありの場合は、番号をお知らせください。")
        elif x["code"] == "due_before":
            points.append(f"支払期限（{_day(p['due'])}）が、発行日（{_day(p['date'])}）より前の日付になっています。")
        elif x["code"] == "bank_changed":
            points.append("お振込先の口座が、前回までと違っています。変更されたのでしょうか。")
    if not points or kind not in ("請求書", "領収書", "納品書"):
        return None
    number = f"（番号：{f['number']}）" if f.get("number") else ""
    day = f"{_day(f['date'])}付の" if f.get("date") else ""
    body = f"{f.get('issuer') or '（会社名）'}\nご担当者様\n\nいつもお世話になっております。{own or '（自社名）'}の経理担当です。\n\nお送りいただいた{day}{kind}{number}について、次の点をご確認いただけますでしょうか。\n\n" + "\n".join(f"{n}. {t}" for n, t in enumerate(points, 1)) + "\n\n誤りがある場合は、お手数ですが、修正したものを再度お送りください。\nこちらの読み違いでしたら、ご容赦ください。\n\nよろしくお願いいたします。"
    caution = any(x["code"] == "bank_changed" for x in rec["findings"])
    return {"subject": f"{kind}の内容のご確認{number}", "body": body, "phone_first": caution}
