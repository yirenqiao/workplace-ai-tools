"""One incident, one list of facts, four papers: for the engineer, for the boss, for the customers, and a draft for the form of the government.

All four are written from the same facts, so times and numbers cannot differ. What must not go to a reader is stopped by a check.
The papers are in Japanese, whatever the language of the screen is. Rules and form: as published on 24 December 2026.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

from ai_core import verify
from ai_core.wordfile import Word

from .read import is_inside

HERE = Path(__file__).resolve().parent
KINDS = ("tech", "boss", "customer", "form")
FORM_PAGE = "https://www.ppc.go.jp/personalinfo/legal/leakAction"
LINKS = {"ipa": "https://www.ipa.go.jp/security/support/soudan.html", "jpcert": "https://www.jpcert.or.jp/form/", "police": "https://www.npa.go.jp/bureau/cyber/soudan.html", "ppc": FORM_PAGE, "jnsa": "https://www.jnsa.org/emergency_response/"}


@lru_cache(maxsize=1)
def _ja() -> dict:
    return json.loads((HERE / "locales" / "ja.json").read_text(encoding="utf-8"))


def ja(key: str, **p) -> str:
    text = _ja()[key]
    for k, v in p.items():
        text = text.replace("{" + k + "}", str(v))
    return text


# ---------------------------------------------------------------- small helpers
_SECRET = re.compile(r"(?i)((?:^|\s)-p)(?!\s|ath)(\S+)|((?:password|passwd|pwd|pass|secret|token|api_?key)\s*[=:]\s*)(\S+)|(/user:\S+\s+)(\S+)|(\bnet1?(?:\.exe)?\s+user\s+\S+\s+)(?!/)(\S+)|(://[^:/\s]+:)([^@/\s]+)(?=@)")


def hide(cmd: str) -> str:
    """A command as it may be shown: passwords inside it are covered."""
    return _SECRET.sub(lambda m: next(a for a in (m[1], m[3], m[5], m[7], m[9]) if a) + "****", cmd)


def when(iso: str, short: bool = False) -> str:
    t = dt.datetime.fromisoformat(iso)
    return f"{t.month}月{t.day}日 {t:%H:%M}" if short else f"{t.year}年{t.month}月{t.day}日 {t:%H:%M}"


def _day(d: dt.date) -> str:
    return f"{d.year}年{d.month}月{d.day}日（{'月火水木金土日'[d.weekday()]}）"


def size(n) -> str:
    n = float(n or 0)
    for unit in ("バイト", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:,.0f}{unit}" if unit == "バイト" or n >= 100 else f"{n:,.1f}{unit}"
        n /= 1000
    return ""


def sentence(s: dict) -> str:
    """A step of the story in Japanese."""
    p = {k: v for k, v in s["params"].items()}
    if "cmd" in p:
        p["cmd"] = hide(p["cmd"])[:200]
    if "cats" in p:
        p["cats"] = "、".join(ja(f"cat.{c}") for c in p["cats"]) or ja("cat.none")
    if "cat" in p:
        p["cat"] = ja(f"cat.{p['cat']}")
    if "bytes" in p:
        p["bytes"] = size(p["bytes"])
    if "size" in p:
        p["size"] = size(p["size"]) if int(p["size"]) >= 0 else "不明"
    code = s["code"]
    if code == "cmd":
        return ja("step.cmd", deed=ja(f"deed.{p['deed']}"), cmd=p["cmd"])
    for k in ("user", "host", "ip", "name", "group", "as", "path", "to", "port", "text"):
        p.setdefault(k, "（不明）")
    return ja(f"step.{code}", **p | {"n": f"{p['n']:,}" if isinstance(p.get("n"), int) else p.get("n", ""), "count": f"{s['count']:,}"})


# what an engineer calls by its name, for people who are no engineers
WAY = {"password": "当てられたパスワード", "stolen_account": "社員のアカウント", "webshell": "ホームページのプログラムの弱いところ", "web_attack": "ホームページのプログラムの弱いところ", "exposed_file": "ホームページに置いたままのファイル", "inside": "社内の機器"}
TYPE = {"password": "不正アクセス（パスワードの推測による不正ログイン）", "stolen_account": "不正アクセス（正規のアカウントの不正利用）", "webshell": "不正アクセス（ウェブアプリケーションの脆弱性の悪用、不正なプログラムの設置）", "web_attack": "不正アクセス（ウェブアプリケーションへの攻撃）", "exposed_file": "不正アクセス（公開状態のファイルの取得）", "inside": "不正アクセスの疑い（社内の機器での不審な操作）"}
_PLAIN = {"erase_logs": "記録（ログ）を消そうとした", "erase_backups": "バックアップを消そうとした", "stop_guard": "ウイルス対策などの守りを止めようとした", "new_user": "新しい利用者を作った", "new_admin": "管理者の権限を付けた", "password_set": "パスワードを変えた", "stay": "あとでまた入れる仕掛けを残した", "dump_passwords": "パスワードの情報を読もうとした", "read_db": "データベースの中身を読んだ",
          "send_out": "データを外へ送ろうとした", "pack": "ファイルを1つにまとめた", "reverse_shell": "外から操作できる通り道を作った", "fetch_tool": "外から別の道具を取り込んだ", "hidden_command": "中身を隠した命令を動かした", "remote_run": "ほかの機器を遠くから操作した", "crack": "パスワードを解読しようとした", "read_settings": "設定ファイルを読んだ", "scan_inside": "社内のほかの機器を探した", "list_users": "利用者の一覧を見た"}


def deeds(i: dict) -> list[str]:
    """What the intruder did, in plain words and in order, each thing once."""
    out = []
    for s in i["steps"]:
        t = ""
        if s["code"] == "cmd" and s["weight"] >= 4:
            t = _PLAIN.get(s["params"]["deed"], "")
        elif s["code"] == "user_added":
            t = _PLAIN["new_user"]
        elif s["code"] == "group_added" and s["weight"] >= 8:
            t = _PLAIN["new_admin"]
        elif s["code"] in ("service_installed", "task_created", "cron_edit"):
            t = _PLAIN["stay"]
        elif s["code"] == "log_cleared":
            t = "記録（ログ）を消した"
        elif s["code"] == "defender_off":
            t = "ウイルス対策を止めた"
        elif s["code"] == "malware":
            t = "ウイルス対策が、不正なプログラムを見つけた"
        elif s["code"] == "share":
            t = "共有フォルダーのファイルを開いた"
        elif s["code"] == "download":
            t = "ファイルを持っていった"
        elif s["code"] == "config_changed":
            t = "ネットワーク機器の設定を変えた"
        elif s["code"] in ("password_reset", "password_changed"):
            t = _PLAIN["password_set"]
        elif s["code"] == "traffic" and s["weight"] >= 6:
            t = f"外へ大きなデータを送った（{size(s['params'].get('bytes'))}）"
        if t and t not in out:
            out.append(t)
    return out


_PERSON = re.compile(r"(?i)名簿|顧客|得意先|会員|社員|従業員|個人|マイナンバー|番号台帳|給与|給料|履歴書|住所|連絡先|年賀|患者|カルテ|生徒|児童|契約者|customer|client|member|employee|staff|payroll|salary|personal|user_?list|address_?book")


def hints(i: dict) -> list[str]:
    """Names of files and tables in the intruder's steps that sound like data about people. A hint for the person who has to find out, no finding."""
    out = []
    for s in i["steps"]:
        p = s["params"]
        for text in [*p.get("files", []), p.get("file", ""), p.get("path", "") if s["code"] == "download" else "", *(re.split(r"[\s\"';,]+", p.get("cmd", "")) if s["code"] == "cmd" else [])]:
            name = re.split(r"[\\/]", str(text))[-1].strip()
            if name and _PERSON.search(name) and len(name) < 80 and name not in out:
                out.append(name)
        if s["code"] == "cmd" and s["params"]["deed"] == "read_db" and "DB" not in out:
            out.append("DB")
    return out[:8]


# ---------------------------------------------------------------- deadlines
def deadlines(facts: dict) -> dict | None:
    """Article 26 of the law on personal information: a first report in about 3 to 5 days, the full one within 60 days (unlawful access).

    The day on which any department learned of it counts as day one. When the last day falls on a weekend or between 29 December and 3 January,
    the next working day counts (guideline 3-5-3-4, read on 24 December 2026). Public holidays are not known here; the page says so.
    """
    if facts.get("personal") not in ("yes", "unsure") or not facts.get("noticed"):
        return None
    d = dt.datetime.fromisoformat(facts["noticed"]).date()
    last = d + dt.timedelta(days=59)
    while last.weekday() >= 5 or (last.month, last.day) >= (12, 29) or (last.month, last.day) <= (1, 3):
        last += dt.timedelta(days=1)
    return {"from": d.isoformat(), "first3": (d + dt.timedelta(days=2)).isoformat(), "first5": (d + dt.timedelta(days=4)).isoformat(), "full": last.isoformat()}


# ---------------------------------------------------------------- what to do now
def todo(i: dict, facts: dict) -> list[dict]:
    """Advice in the order of urgency. Sources: IPA's guide for small companies and the notes on the common form."""
    if i["got"] not in ("yes", "maybe"):
        return [{"code": c} for c in (["block_ip", "strong_login"] if i["kind"].endswith("guess") else ["update_site", "block_ip"])]
    out = [{"code": "keep_logs"}, {"code": "no_reboot"}, {"code": "disconnect", "p": {"hosts": "、".join(i["hosts"][:3])}}]
    if i["accounts"]:
        out.append({"code": "lock_account", "p": {"users": "、".join(i["accounts"][:5])}})
    if i["kind"] in ("webshell", "web_attack"):
        out.append({"code": "stop_site"})
    if i["kind"] == "exposed_file":
        out += [{"code": "take_down"}, {"code": "change_secrets"}]
    if any(s["code"] == "cmd" and s["params"]["deed"] in ("read_settings", "dump_passwords", "read_db", "crack") for s in i["steps"]):
        out.append({"code": "change_secrets"})
    if i["who"]:
        out.append({"code": "block_ip"})
    out += [{"code": "tell_boss"}, {"code": "ask_expert"}, {"code": "check_backup"}]
    if facts.get("personal") in ("yes", "unsure"):
        out.append({"code": "tell_ppc"})
    out += [{"code": "tell_police"}, {"code": "tell_ipa"}]
    if facts.get("personal") in ("yes", "unsure"):
        out.append({"code": "tell_customer"})
    seen: set = set()
    return [x for x in out if not (x["code"] in seen or seen.add(x["code"]))]


# ---------------------------------------------------------------- the papers
def _open(i: dict, facts: dict) -> list[str]:
    """What nobody knows yet. Said openly in every paper."""
    out = []
    if facts.get("personal") in (None, "", "unsure"):
        out.append("お客様や社員の個人情報が見られた、または持ち出されたかどうか")
    if i["got"] == "maybe":
        out.append("本当に侵入されたのか、社員や業者の操作だったのか")
    if i["kind"] == "stolen_account":
        out.append("アカウントとパスワードが、どこから漏れたのか")
    if i["kind"] in ("webshell", "web_attack") and not facts.get("cause"):
        out.append("ホームページのどのプログラムの、どの弱いところが使われたのか")
    if i["kind"] == "webshell":
        out.append("送られてきたデータの中身（アクセスログには残らないため）")
    out.append("ログが残っていない機器や期間に、何があったのか")
    return out


def _acts(case: dict) -> list[str]:
    return [f"{when(a['at'], True)}　{ja('act.' + a['code']) if 'act.' + a['code'] in _ja() else ''}{'　' if a['note'] and a['code'] != 'other' else ''}{a['note']}".strip() for a in case["acts"]]


def _sure(i: dict) -> str:
    if i["kind"] == "exposed_file":
        return "ホームページに置いたままのファイルを" + ("持っていかれました" if i["got"] == "yes" else "持っていかれた疑いがあります")
    return f"{WAY.get(i['kind'], '社内の機器')}から" + ("入られました" if i["got"] == "yes" else "入られた疑いがあります")


def boss(i: dict, case: dict, company: dict) -> str:
    f = case["facts"]
    if i["got"] not in ("yes", "maybe"):
        return "\n".join(["■ ひとことで", f"{when(i['start'], True)}から{when(i['end'], True)}まで、外部から攻撃がありましたが、入られた形跡は見つかっていません。", "", "■ 数字", f"・相手の数：{i['addresses']:,}　・記録の行数：{i['lines']:,}", "",
                          "■ していること", *[f"・{x}" for x in _acts(case) or ["記録を続けて見ています。"]], "", "■ お願いしたいこと", "・今のところ、ありません。"])
    did = deeds(i)
    ask = ["問題の機器をネットワークから切り離すこと（その間、使えなくなる業務があります）", "外部の専門会社に調査を頼むこと（費用がかかります）"]
    if f.get("personal") != "no":
        ask.append("個人情報保護委員会への速報と、お客様・取引先への連絡をいつ、だれが行うか")
    ask.append("警察への相談")
    end = deadlines(f)
    out = ["■ ひとことで", f"{when((i['entry'] or i['steps'][0])['time'])}ごろ、外部の者に、{_sure(i)}。", "",
           "■ 起きたこと", f"・気づいた日時：{when(f['noticed']) if f.get('noticed') else '（未記入）'}", *[f"・{x}" for x in did[:8]], *([] if did else ["・そのあとに何をしたかは、記録からは分かっていません。"]), "",
           "■ 影響", f"・個人情報：{PERSONAL.get(f.get('personal') or '', '確認中です。')}{('　' + str(f['data'])) if f.get('data') else ''}", *([f"・開かれたもの：{'、'.join('データベース' if h == 'DB' else h for h in hints(i))}（個人情報が入っていないか、確かめてください）"] if hints(i) and f.get("personal") in (None, "", "unsure") else []), *([f"・影響を受ける人の数：{f['people']}"] if f.get("people") else []), f"・業務：{f.get('business') or '確認中です。'}", "",
           "■ まだ分からないこと", *[f"・{x}" for x in _open(i, f)], "", "■ これまでにしたこと", *[f"・{x}" for x in _acts(case) or ["（まだ記録がありません）"]], "", "■ 決めていただきたいこと", *[f"{n}. {x}" for n, x in enumerate(ask, 1)]]
    if end:
        out += ["", "■ 期限（個人情報保護法）", f"・速報：発覚からおおむね3～5日以内　→　{_day(dt.date.fromisoformat(end['first3']))}から{_day(dt.date.fromisoformat(end['first5']))}", f"・確報：発覚から60日以内　→　{_day(dt.date.fromisoformat(end['full']))}"]
    out += ["", "■ 次の報告", f"・{f.get('next') or '（日時を決めてください）'}"]
    return "\n".join(out)


PERSONAL = {"yes": "お客様や社員の情報が含まれています。", "unsure": "含まれている可能性があり、確認しています。", "no": "含まれていないことを確認しました。"}


def customer(i: dict, case: dict, company: dict) -> str:
    f = case["facts"]
    name = company.get("name") or "（会社名）"
    t = dt.datetime.fromisoformat((i["entry"] or i["steps"][0])["time"])
    noticed = dt.datetime.fromisoformat(f["noticed"]) if f.get("noticed") else None
    data = f.get("data") or ""
    lines = [f"{dt.date.today().year}年　　月　　日", "お客様各位", name, "", "不正アクセスに関するお知らせとお詫び（第一報）", "",
             f"このたび、{'当社のホームページに、公開すべきでないファイルが置かれたままになっており、外部の第三者に取得され' if i['kind'] == 'exposed_file' else '当社が管理するシステムに、外部の第三者による不正なアクセスがあ'}{('た' if i['kind'] == 'exposed_file' else 'った') if i['got'] == 'yes' else ('た可能性がある' if i['kind'] == 'exposed_file' else 'った可能性がある')}ことが分かりました。お客様に、ご心配とご迷惑をおかけしますことを、深くお詫び申し上げます。", "現在、調査を続けています。今の時点で分かっていることを、お知らせします。", "",
             "■ 経緯", f"・{t.month}月{t.day}日　不正なアクセスが行われた{'' if i['got'] == 'yes' else '可能性がある'}日", *([f"・{noticed.month}月{noticed.day}日　当社が異常に気づき、調査を始めた日"] if noticed else ["・　月　　日　当社が異常に気づき、調査を始めた日"]), "",
             "■ お客様の情報について"]
    if f.get("personal") == "yes":
        lines.append(f"・次の情報が、外部から見られる状態にあった{'' if i['got'] == 'yes' else '可能性があり'}ます。　{data or '（情報の種類）'}".replace("状態にあったます", "状態にありました"))
        if f.get("people"):
            lines.append(f"・対象となるお客様の数：{f['people']}")
    elif f.get("personal") == "no":
        lines.append("・調査の結果、お客様の情報は含まれていないことを確認しました。")
    else:
        lines.append("・お客様の情報が含まれているかどうかを、確認しています。分かり次第、お知らせします。")
    lines += ["", "■ 当社の対応", "・不正なアクセスに使われた経路を止める作業と、記録の保全を行っています。" if case["acts"] else "・（行った対応を書いてください）", *(["・外部の専門会社に、調査を依頼しました。"] if any(a["code"] == "ask_expert" for a in case["acts"]) else []), *(["・個人情報保護委員会に、報告しました。"] if any(a["code"] == "tell_ppc" for a in case["acts"]) else []), *(["・警察に、相談しました。"] if any(a["code"] == "tell_police" for a in case["acts"]) else []), ""]
    please = ["・当社や関係者をかたる、不審な電話やメールにご注意ください。当社が、電話やメールでパスワードやカード番号をお聞きすることはありません。"]
    if "パスワード" in data:
        please.insert(0, "・当社と同じパスワードを、ほかのサービスでもお使いの場合は、変更をお願いいたします。")
    if "カード" in data:
        please.insert(0, "・カードの利用明細に、覚えのない請求がないかをご確認ください。覚えのない請求があるときは、カード会社へご連絡ください。")
    lines += ["■ お客様へのお願い", *please, "", "■ 今後について", f"・調査で分かったことは、{f['next'] + 'をめどに、' if f.get('next') else ''}あらためてお知らせします。", "", "■ お問い合わせ先", f"{name}　{company.get('department') or '（担当部署）'}", f"電話　{company.get('phone') or '（電話番号）'}", f"メール　{company.get('mail') or '（メールアドレス）'}"]
    return "\n".join(lines)


def tech(i: dict, case: dict, company: dict, logs: list[dict]) -> list[dict]:
    names = {x["id"]: x["name"] for x in logs}
    f = case["facts"]
    out: list[dict] = [{"h": "概要"}, {"head": [], "rows": [["判定", {"yes": "ファイルの取得あり（ログで確認）" if i["kind"] == "exposed_file" else "侵入あり（ログで確認）", "maybe": "侵入の疑い", "watch": "侵入は未確認。気になる反応あり", "no": "侵入の形跡なし"}[i["got"]]], ["種類", TYPE.get(i["kind"]) or ja(f"kind.{i['kind']}")], ["最初の行", when(i["start"])], ["入口", f"{when(i['entry']['time'])}　{sentence(i['entry'])}" if i["entry"] else "—"], ["最後の行", when(i["end"])],
             ["発覚", when(f["noticed"]) if f.get("noticed") else "（未記入）"], ["機器", "、".join(i["hosts"]) or "—"], ["アカウント", "、".join(i["accounts"]) or "—"], ["関係する行数", f"{i['lines']:,}"]]}]
    out += [{"h": "そう判断した根拠"}, {"ul": [reason(c, p) for c, p in i["reasons"]]}]
    rows = [[when(s["time"], True) + dt.datetime.fromisoformat(s["time"]).strftime(":%S"), sentence(s) + (f"　×{s['count']:,}" if s["count"] > 1 and s["code"] not in ("tries", "looked_for_holes", "browsed") else ""), f"{names.get(s['log'], '?')}　{s['line']:,}行目"] for s in i["steps"][:250]]
    out += [{"h": "時系列"}, {"head": ["時刻", "できごと", "根拠"], "rows": rows, "widths": [3.0, 9.6, 4.4]}]
    if len(i["steps"]) > 250:
        out.append({"p": f"このほかに{len(i['steps']) - 250:,}件あります（CSVに全件があります）。"})
    marks = [["IPアドレス", "\n".join(i["who"][:40]) + (f"\nほか{len(i['who']) - 40}件" if len(i["who"]) > 40 else "")]] if i["who"] else []
    if i["agents"]:
        marks.append(["名乗っていた閲覧ソフト", "\n".join(a[:150] for a in i["agents"])])
    paths = list(dict.fromkeys(s["params"]["path"] for s in i["steps"] if s["params"].get("path") and s["weight"] >= 4))
    if paths:
        marks.append(["使われた場所", "\n".join(paths[:20])])
    if marks:
        out += [{"h": "目印（インディケータ情報）"}, {"head": [], "rows": marks}]
    out += [{"h": "まだ分からないこと"}, {"ul": _open(i, f)}, {"h": "すぐにすること"}, {"ul": [ja(f"act.{x['code']}") + "：" + ja(f"act.{x['code']}_why") for x in todo(i, f)[:9]]}, {"h": "したこと"}, {"ul": _acts(case) or ["（まだ記録がありません）"]},
            {"h": "調べたログ（原本の指紋）"}, {"head": ["ファイル", "期間", "SHA-256"], "rows": [[x["name"], f"{when(x['info']['first'], True)}～{when(x['info']['last'], True)}" if x["info"].get("first") else "", x["sha"]] for x in logs], "widths": [4.6, 4.6, 7.8]}]
    holes = [f"{x['name']}：{when(a, True)}～{when(b, True)}" for x in logs for a, b in x["info"].get("gaps", [])]
    if holes:
        out += [{"h": "ログが途切れているところ"}, {"ul": holes}]
    return out


def reason(code: str, p: dict) -> str:
    q = dict(p)
    if "cat" in q:
        q["cat"] = ja(f"cat.{q['cat']}")
    for k in ("size", "usual"):
        if k in q and code in ("file_fetched", "other_answer"):
            q[k] = size(q[k])
    return ja(f"proof.{code}", **q)


def form(i: dict, case: dict, company: dict, logs: list[dict]) -> list[dict]:
    """The items of 「その他サイバー攻撃等事案共通様式」 (annex 3 of the agreement between the ministries, usable since 1 October 2026), in its order."""
    f = case["facts"]
    blank = "（未記入）"
    entry = i["entry"] or i["steps"][0]
    story = "\n".join(f"{when(s['time'], True)}　{sentence(s)}" for s in i["steps"] if s["weight"] >= 5)[:3500]
    acts = "\n".join(_acts(case))
    public = {"done": "実施済", "planned": "実施予定", "thinking": "検討中", "none": "予定無し"}.get(f.get("public") or "", "検討中")
    expert = {"done": "実施済又は実施中", "planned": "実施予定", "thinking": "検討中", "none": "予定なし"}.get(f.get("expert") or "", "実施済又は実施中" if any(a["code"] == "ask_expert" for a in case["acts"]) else "検討中")
    paths = list(dict.fromkeys(s["params"]["path"] for s in i["steps"] if s["params"].get("path") and s["weight"] >= 6))
    rows = [["前文", "報告日時", "提出する日時を書く"], ["前文", "報告の版・別", "第1報　速報（新規）"],
            ["１", "報告者の氏名又は名称", company.get("name") or blank], ["１", "法人番号", company.get("corporate") or blank], ["１", "報告者の住所又は居所", company.get("address") or blank], ["１", "事務連絡者の氏名・所属部署", "　".join(x for x in (company.get("department"), company.get("person")) if x) or blank], ["１", "電話番号・E-mail", "　".join(x for x in (company.get("phone"), company.get("mail")) if x) or blank],
            ["２（１）", "発生日時", when(entry["time"])], ["２（１）", "発覚日時", when(f["noticed"]) if f.get("noticed") else blank], ["２（３）", "個人データの漏えい等", "別紙１も書く" if f.get("personal") in ("yes", "unsure") else "該当なし" if f.get("personal") == "no" else blank],
            ["２（４）", "事実経過（時系列）", (story + ("\n" + acts if acts else "")) or blank], ["３", "影響のあるシステム", f.get("systems") or "、".join(i["hosts"]) or blank],
            ["４（１）", "攻撃の手口・侵入経路・攻撃の時系列", f"{''.join(dict.fromkeys(reason(c, p) for c, p in i['reasons']))}\n時系列は、別ファイル（技術者向け報告）のとおり。"], ["４（２）", "サイバー攻撃等の類型", TYPE.get(i["kind"], "その他")],
            ["４（３）", "特徴（インディケータ情報）", "\n".join([*("IPアドレス：" + x for x in i["who"][:15] if not is_inside(x)), *("ファイル：" + x for x in paths[:5]), *("閲覧ソフトの名乗り：" + x[:120] for x in i["agents"][:3])]) or blank], ["４（４）", "悪用された脆弱性", f.get("cause") or "調査中"],
            ["５（１）", "公表の実施状況", public], ["５（２）", "今後の予定", "対応完了" if case["state"] == "closed" else "対応策を継続中"], ["５（３）", "外部機関による調査の実施状況", expert], ["６", "その他（特記事項等）", "調べたログの一覧と SHA-256 は、技術者向け報告に記載。"]]
    out: list[dict] = [{"p": "この表は、公式の様式に書き写すための下書きです。提出には、個人情報保護委員会などが公開している様式を使ってください。"}, {"head": ["様式の番号", "項目", "書く内容"], "rows": rows, "widths": [2.2, 4.6, 10.2]}]
    if f.get("personal") in ("yes", "unsure"):
        no = ["第3号（不正の目的）", *(["第2号（財産的被害）"] if f.get("card") or "カード" in str(f.get("data", "")) else []), *(["第4号（千人超）"] if str(f.get("number") or "").isdigit() and int(f["number"]) > 1000 else [])]
        out += [{"h": "別紙１（個人データの漏えい等報告）"}, {"head": ["様式の番号", "項目", "書く内容"], "widths": [2.2, 4.6, 10.2], "rows": [
            ["別紙１（１）", "速報又は確報の別", "速報"], ["別紙１（２）", "発生事案", "漏えい" if f["personal"] == "yes" and i["got"] == "yes" else "漏えいのおそれ"], ["別紙１（２）", "規則第７条各号該当性", "、".join(no)], ["別紙１（３）", "個人データの項目", f.get("data") or blank], ["別紙１（４）", "本人の数", f.get("people") or "確認中"],
            ["別紙１（５）", "発生原因", f"不正アクセス　攻撃箇所：{f.get('systems') or '、'.join(i['hosts']) or blank}　攻撃手法：{TYPE.get(i['kind'], 'その他')}"], ["別紙１（６）", "二次被害又はそのおそれ", "不明"], ["別紙１（７）", "本人への対応", "対応済（対応中）" if any(a["code"] == "tell_customer" for a in case["acts"]) else "対応予定"], ["別紙１（８）", "再発防止のための措置", acts or blank]]}]
    return out


def write(kind: str, i: dict, case: dict, company: dict, logs: list[dict]) -> str | list[dict]:
    if kind in ("boss", "customer"):
        return case["reports"].get(kind) or {"boss": boss, "customer": customer}[kind](i, case, company)
    return {"tech": tech, "form": form}[kind](i, case, company, logs)


# ---------------------------------------------------------------- what must not stand in a paper
_VERSION = re.compile(r"(?i)\b(?:apache|nginx|php|wordpress|openssh|fortios|iis|windows server|tomcat|mysql)\s*/?\s*v?\d[\d.]*|\bCVE-\d{4}-\d+")
_JARGON = {"SQLインジェクション": "入力欄を悪用した攻撃", "webshell": "遠隔操作のプログラム", "Webシェル": "遠隔操作のプログラム", "ブルートフォース": "パスワードの総当たり", "総当たり攻撃": "パスワードを次々に試す攻撃", "権限昇格": "管理者の力を手に入れること", "ペイロード": "送りこまれたデータ", "リバースシェル": "外から操作する通り道", "C2": "攻撃者のサーバー", "IoC": "攻撃の目印", "ラテラルムーブメント": "社内のほかの機器への移動", "フォレンジック": "専門家による記録の調査", "RDP": "リモートデスクトップ", "SSH": "遠隔操作の入口", "インシデント": "事故", "マルウェア": "不正なプログラム", "エクスプロイト": "弱いところを突く攻撃", "トラバーサル": "見せてはいけないファイルを読む攻撃"}
_SAFE = re.compile(r"(?:漏えい|漏洩|流出|影響|被害|悪用|問題)(?:は|の(?:事実|恐れ|おそれ)は)?(?:一切|全く|まったく)?(?:ありません|ございません|ない(?:こと)?を確認|確認されておりません|確認されていません)|(?:安全|安心)(?:です|して(?:お使い|ご利用))")
_BLAME = re.compile(r"ハッカー|犯人|中国|ロシア|北朝鮮|国家(?:の|が)?関与|元社員|内部犯|(?:ベンダー|業者|委託先|開発会社|社員|担当者)の(?:ミス|責任|せい|不注意)")


def check(kind: str, text: str, i: dict, case: dict, company: dict) -> list[dict]:
    """Reads a paper before it leaves: secrets of the company, claims that nobody has checked, words that the reader does not know, other numbers than the facts."""
    out, f = [], case["facts"]

    def say(code: str, word: str, **p) -> None:
        if not any(x["code"] == code and x["word"] == word for x in out):
            out.append({"code": code, "word": word, **p})
    if kind == "customer":
        for m in re.finditer(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])|(?<![\w:])(?:[0-9a-fA-F]{1,4}:){3,}[0-9a-fA-F:]+", text):
            say("address", m[0])
        for h in i["hosts"]:
            if len(h) >= 3 and re.search(rf"(?i)(?<![\w-]){re.escape(h)}(?![\w-])", text):
                say("host", h)
        for a in i["accounts"]:
            if len(a) >= 3 and re.search(rf"(?i)(?<![\w.@-]){re.escape(a)}(?![\w@-])", text):
                say("account", a)
        for m in re.finditer(r"(?<![\w:/.])/(?:[\w.-]+/)+[\w.-]*|[A-Za-z]:\\[\w\\.-]+|\b[\w-]+\.(?:php|aspx?|jsp|log|conf|sql|exe|ps1|bak)\b", text):
            say("path", m[0])
        for m in _VERSION.finditer(text):
            say("version", m[0])
        for m in _BLAME.finditer(text):
            say("blame", m[0])
    if kind in ("customer", "boss") and f.get("personal") != "no":
        for m in _SAFE.finditer(text):
            say("unproven", m[0])
    if kind in ("customer", "boss"):
        for word, plain_ in _JARGON.items():
            if re.search(rf"(?i)(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text):
                say("jargon", word, better=plain_)
        base = {"boss": boss, "customer": customer}[kind](i, {**case, "reports": {}}, company)
        known = [base, json.dumps(f, ensure_ascii=False), json.dumps(company, ensure_ascii=False), *_acts(case), f"{i['lines']} {i['addresses']}", boss(i, {**case, "reports": {}}, company)]
        for n in verify.check_numbers(re.sub(r"\d{1,3}(?:\.\d{1,3}){3}", " ", text), known):          # addresses have an alarm of their own
            say("number", n["number"] if isinstance(n, dict) and "number" in n else str(n))
    if kind == "customer" and re.search(r"（(?:会社名|担当部署|電話番号|メールアドレス|情報の種類|行った対応を書いてください)）|年　　月　　日", text):
        say("open", re.search(r"（[^）]{2,20}）|年　　月　　日", text)[0])
    return out


# ---------------------------------------------------------------- Word
TITLE = {"tech": "不正アクセス 初動報告（技術者向け）", "boss": "不正アクセスの報告（社内用）", "customer": "不正アクセスに関するお知らせ（案）", "form": "共通様式の下書き（その他サイバー攻撃等事案）"}


def word(kind: str, body: str | list[dict], company: dict) -> bytes:
    w = Word("Yu Gothic", TITLE[kind], company.get("name") or "LogSentinel AI")
    w.heading(TITLE[kind], 0)
    if kind != "customer":
        w.paragraph(f"{company.get('name') or ''}　作成日：{_day(dt.date.today())}")
    if isinstance(body, str):
        for line in body.split("\n"):
            if line.startswith("■"):
                w.heading(line.lstrip("■ "), 2)
            else:
                w.paragraph(line)
    else:
        for b in body:
            if "h" in b:
                w.heading(b["h"], 2)
            elif "p" in b:
                w.paragraph(b["p"])
            elif "ul" in b:
                for x in b["ul"]:
                    w.paragraph("・" + x)
            else:
                w.table(b["head"], [[str(c) for c in r] for r in b["rows"]], b.get("widths") or [4.4, 12.6])
    w.paragraph("")
    if kind != "customer":
        w.paragraph("LogSentinel AI がログから作った下書きです。事実の確認と、外部への連絡の判断は、人が行ってください。")
    return w.save()
