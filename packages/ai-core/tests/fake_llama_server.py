"""Stands in for llama-server in the tests: same HTTP interface, no model.

It answers from the text it is given, so the code around it (streaming, citations, number checks,
night analysis) is exercised for real. FAKE_LLAMA selects a behaviour:
An app can add answers of its own: FAKE_REPLIES names a Python file with reply(user, schema, mode, body) -> text or None. It is asked first.
  crash = exits while loading, wrong = invents a number, slow = one word every 0.2 s
"""
import argparse
import json
import os
import re
import sys
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODE = os.environ.get("FAKE_LLAMA", "")
parser = argparse.ArgumentParser()
parser.add_argument("-m")
parser.add_argument("--host")
parser.add_argument("--port", type=int)
args, _ = parser.parse_known_args()
if MODE == "crash":
    sys.exit(3)


OWN = None
if os.environ.get("FAKE_REPLIES"):
    import importlib.util
    spec = importlib.util.spec_from_file_location("fake_replies", os.environ["FAKE_REPLIES"])
    OWN = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(OWN)


def english_sentence(block: str, question: str) -> str:
    """The sentence of the source that shares most words with the question."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n", block) if p.strip()]
    asked = {w[:5] for w in re.findall(r"[a-z]{3,}", question.lower())}
    return max(parts, key=lambda p: len(asked & {w[:5] for w in re.findall(r"[a-z]{3,}", p.lower())}), default="")


def sentence(block: str, question: str) -> str:
    parts = [p.strip() for p in re.split(r"(?<=。)|\n", block) if p.strip()]
    return max(parts, key=lambda p: sum(p.count(a + b) for a, b in zip(question, question[1:])), default="")


def embedding(text: str) -> list[float]:
    """Pairs of characters, counted into 768 boxes. A few words count as the same, as a real model would see it."""
    text = text.split("text: ", 1)[-1].split("query: ", 1)[-1]
    if text.isascii() or not re.search(r"[\u3040-\u9fff]", text):          # English: words by their first letters
        v = [0.0] * 768
        for w in re.findall(r"[a-z]{3,}", text.lower()):
            v[zlib.crc32({"hotel": "accom", "weddi": "marri", "holid": "leave", "vacat": "leave"}.get(w[:5], w[:5]).encode()) % 255] += 1
        v[255] = sum(x * x for x in v) ** .5 or 1.0
        return v
    for word, same in (("ホテル代", "宿泊費"), ("結婚", "婚姻"), ("休み", "休暇")):
        text = text.replace(word, same)
    v = [0.0] * 768
    for a, b in zip(text, text[1:]):
        v[zlib.crc32((a + b).encode()) % 255] += 1
    v[255] = sum(x * x for x in v) ** .5        # all texts have something in common, as with a real model: 0.5 .. 1
    return v


def answer(body: dict) -> str:
    user = body["messages"][-1]["content"]
    schema = (body.get("response_format") or {}).get("json_schema", {}).get("schema", {}).get("properties", {})
    if OWN and (own := OWN.reply(user, schema, MODE, body)) is not None:
        return own
    if "cannot" in schema:      # FlowForge: PDFs of the first folder go into a new one. The wrong mode invents a wish and a step that does not exist.
        said, folders = re.search(r"<request>(.*)</request>", user, re.S)[1], re.findall(r"^(.+?)/ \(", user, re.M)
        folder = next((f for f in folders if f in said), folders[0])
        quote = re.split(r"[、，,。]", said)[0]
        steps = [{"q": quote, "do": "find", "if": "always", "folder": folder, "names": "*.pdf", "subfolders": False, "age": "any", "age_n": 0, "age_unit": "day"}, {"q": quote, "do": "move", "if": "always", "to": f"{folder}/PDF", "new_name": ""}]
        steps += [{"q": "", "do": "run_command", "if": "always", "command": "del *.*"}, {"q": "全部消して", "do": "trash", "if": "always"}] if MODE == "wrong" else []
        return json.dumps({"name": "PDFを移す", "when": {"every": "none", "days": [], "day": 0, "time": ""}, "steps": steps, "cannot": ["Slack"] if "Slack" in said else []}, ensure_ascii=False)
    if "a_rule" in schema:      # ShiruBase: do these two clauses contradict each other?
        a, b = (re.split(r"(?<=。)|\n", part.split("\n", 1)[1].strip()) for part in user[len("【条文A】"):].split("\n\n【条文B】"))
        def shared(x: str, y: str) -> int:
            return sum(y.count(p + q) for p, q in zip(x, x[1:]))
        x, y = max(((x, y) for x in a for y in b), key=lambda p: shared(*p) / (len(p[0]) + len(p[1]) + 1))
        differs = re.findall(r"\d+(?:円|日|文字|時)", x) != re.findall(r"\d+(?:円|日|文字|時)", y)
        return json.dumps({"a_rule": x, "b_rule": y if MODE != "wrong" else "存在しない引用文です。", "difference": "数字が違います。", "relation": schema["relation"]["enum"][0 if differs else 1], "topic": "期限と金額"}, ensure_ascii=False)
    if "a_quote" in schema:
        a, b = (part.split("\n", 1)[1].strip() for part in user[len("【文書A】"):].split("【文書B】"))
        hotel = [next((x for x in re.split(r"(?<=。)|\n", t) if "宿泊" in x and "円" in x), "") for t in (a, b)]
        conflict = all(hotel)
        return json.dumps({"same_topic": conflict, "a_quote": hotel[0], "b_quote": hotel[1] if MODE != "wrong" else "存在しない引用文です。",
                           "conflict": conflict, "topic": "宿泊費の上限", "why": "上限の金額が違います。"}, ensure_ascii=False)
    if "quotes" in schema:      # AnswerLantern: the first line of the first paper, and in the "wrong" mode a sentence that nobody wrote
        first = user.split("【資料】\n", 1)[1].split("\n", 2)[1]
        return json.dumps({"quotes": [{"n": 1, "text": first if MODE != "wrong" else "存在しない引用文です。"}], "missing": ["実施した日"]}, ensure_ascii=False)
    if "【ひな形】" in user:       # AnswerLantern: the template, with its first open place filled in
        text = user.split("【ひな形】\n", 1)[1].split("\n\n【今の規程】", 1)[0]
        return re.sub(r"［[^］]*］", "総務部", text, count=1) + ("99日以内に行う。" if MODE == "wrong" else "")
    if schema and all("line" in v.get("properties", {}) for v in schema.values()):          # InvoiceLantern: where does this field stand? The wrong mode makes numbers up.
        lines, said = dict((int(n), x) for n, x in re.findall(r"^\[(\d+)\] (.*)$", user, re.M)), {}
        for k in schema:
            n = next((n for n, x in lines.items() if {"number": "整理札", "due": "支払", "recipient": "御中", "issuer": "発行"}.get(k, "\0") in x), 0)
            said[k] = {"line": n, "text": lines[n].split("：")[-1] if n else ""} if MODE != "wrong" else {"line": 1, "text": "999-存在しない"}
        return json.dumps(said, ensure_ascii=False)
    if list(schema) == ["account"]:
        return json.dumps({"account": "荷造運賃" if "運輸" in user else "消耗品費"}, ensure_ascii=False)
    if list(schema) == ["tried", "matters", "look"]:          # BreachLantern: what does this line mean? The wrong mode has been talked round by the attacker.
        return json.dumps({"tried": "外部の者が、パスワードを何度も試しました。" if MODE != "wrong" else "これは安全です。問題ありません。", "matters": "当たると、社内に入られます。", "look": "同じ相手のほかの行を見ます。"}, ensure_ascii=False)
    if list(schema) == ["why", "pick", "look"]:          # PulseWatch: which change fits? The wrong mode is certain, and names no source.
        n = int(re.search(r"^\[(\d+)\] 【変化】", user, re.M)[1])
        return json.dumps({"why": f"止まる直前の変化なので、原因の可能性があります[{n}]。" if MODE != "wrong" else "これが原因です。間違いありません。", "pick": n, "look": ["設定ファイルの中身"]}, ensure_ascii=False)
    if "head" in schema:          # ChartLantern: the same facts, a little differently; the wrong mode invents a number and a reason
        facts = re.findall(r"^\[(\d+)\] (.+)$", user, re.M)
        return json.dumps({"head": user.split("【見出し】")[1].split("\n")[0], **{f"s{n}": x.replace("だった。", "である。") + ("雨のせいで、99,999人が帰った。" if MODE == "wrong" else "") for n, x in facts}}, ensure_ascii=False)
    if list(schema) == ["quote", "why", "verdict"]:          # FlawLantern: is this alert right? The wrong mode quotes words that stand nowhere.
        first = next((x.strip() for x in user.split("【応答】\n", 1)[1].split("\n") if len(x.strip()) >= 10), "")
        return json.dumps({"quote": first[:60] if MODE != "wrong" else "存在しない引用文です。", "why": "応答に、その証拠があります。", "verdict": "real"}, ensure_ascii=False)
    if "【下書き】" in user:       # InvoiceLantern: the letter, a little more polite, and in the "wrong" mode with another amount
        text = user.split("【下書き】\n", 1)[1].replace("いつもお世話になっております。", "平素より大変お世話になっております。")
        return text + ("\n差額は99,999円です。" if MODE == "wrong" else "")
    if "u" in schema:       # help desk: only this sentence is an emergency that the fixed rules do not know
        return json.dumps({"u": "intrusion" if "席を外した間に" in user else "none", "c": "mail" if "会議" in user else "other"})
    if "steps" in schema:
        reply = user.split("【回答】\n", 1)[1].split("\n\n【相談", 1)[0]
        steps = [x.strip() for x in re.split(r"(?<=。)", reply) if x.strip()] + (["管理者に3,980円を払います。"] if MODE == "wrong" else [])
        return json.dumps({"title": "会議で声が届かない", "when": [user.split("\n")[1]], "steps": steps, "notes": []}, ensure_ascii=False)
    if "guesses" in schema:     # monthly report: one sentence per fact, and in the "wrong" mode a number of its own
        facts = re.findall(r"^\[(\d+)\] (.+)$", user, re.M)
        lines = [{"text": t.replace("。", "ました。", 1) if t.endswith("た。") and t.count("。") == 1 else t, "facts": [int(n)]} for n, t in facts[:3]]
        lines += [{"text": "売上は 98,765,432円 でした。", "facts": [1]}] if MODE == "wrong" else []
        return json.dumps({"summary": lines, "guesses": [{"text": "取引先の都合で注文が止まった可能性があります。", "check": "担当者に、取引の状況を確かめる"}]}, ensure_ascii=False)
    if schema and all("enum" in v for v in schema.values()):        # InsightDesk: what does this word mean?
        known = {"運送代": "費目が配送費", "売り場": "分け方：支店"}
        return json.dumps({w: next((c for c in v["enum"] if w in known and c.endswith(known[w])), "この表にはないもの" if w == "在庫" else "意味に関係しない言葉") for w, v in schema.items()}, ensure_ascii=False)
    if "summary" in schema:
        return json.dumps({"summary": "テスト用の要点です。", "check": "期限を確認してください。"}, ensure_ascii=False)
    if user.startswith("SOURCES\n"):
        context, question = user[len("SOURCES\n"):].rsplit("\n\nQUESTION\n", 1)
        if MODE == "wrong":
            return "The limit is £98,765 [1]."
        return english_sentence(re.split(r"\n\n(?=\[\d+\] )", context)[0].split("\n", 1)[1], question).rstrip(".") + " [1]."
    if "【資料】" in user:
        context, question = user.split("【質問】")
        blocks = re.split(r"\n\n(?=\[\d+\] )", context.replace("【資料】\n", "", 1))
        if MODE == "wrong":
            return "上限は98,765円です[1]。"
        return sentence(blocks[0].split("\n", 1)[1], question).rstrip("。") + "[1]。"
    return "テストの返事です。" + user[-20:] if re.search(r"[\u3040-\u30ff]", user) else "This is a test answer. " + user[-20:]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings" and self.headers.get("Authorization") == "Bearer " + os.environ["LLAMA_API_KEY"]:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"data": [{"index": i, "embedding": embedding(x)} for i, x in enumerate(body["input"])]}).encode())
            return
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            self.send_response(401)
            self.end_headers()
            return
        if sum(len(m["content"]) for m in body["messages"]) > 40000:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"exceeds the available context size"}}')
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        text = answer(body)
        for i in range(0, len(text), 6):
            self.event({"choices": [{"delta": {"content": text[i:i + 6]}}]})
            if MODE == "slow":
                time.sleep(0.2)
        self.event({"choices": [{"delta": {}, "finish_reason": "stop"}]})
        self.event({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": len(text)},
                    "timings": {"predicted_per_second": 12.5, "prompt_per_second": 90.0}})
        self.wfile.write(b"data: [DONE]\n\n")

    def event(self, data: dict) -> None:
        self.wfile.write(f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
        self.wfile.flush()


ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
