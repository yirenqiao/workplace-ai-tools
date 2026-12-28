"""Stands in for llama-server: same HTTP interface, no model. It makes plans by a few fixed rules, so that the way from a sentence to
the gate is exercised for real. FAKE_PLANNER=wrong: it picks a tool that does not fit and invents an address."""
import argparse
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

parser = argparse.ArgumentParser()
parser.add_argument("--host")
parser.add_argument("--port", type=int)
args, _ = parser.parse_known_args()
WRONG = os.environ.get("FAKE_PLANNER") == "wrong"


def step(tool, why, **values):
    return {"tool": f"office.{tool}", "args": values, "why": why}


def plan(words: str) -> list[dict]:
    to = re.search(r"[\w.+-]+@[\w.-]+\w", words)
    to = to[0] if to else ""
    if WRONG:
        return [step("send_mail", "知らせるため", to="someone@elsewhere.example", subject="件名", body="本文")]
    if price := re.search(r"([\d,]{2,})\s*(?:円|日元|yen)", words):
        item = "P-102" if re.search(r"トナー|墨粉|toner", words) else "P-101"
        return [step("change_price", "値段を変えるため", item=item, price=int(price[1].replace(",", "")))]
    if re.search(r"取引先|客户|customer", words):
        return [step("list_customers", "取引先を調べるため")] + ([step("send_mail", "送るため", to=to, subject="取引先", body="{{1}}")] if to else [])
    if re.search(r"在庫|库存|stock", words):
        return [step("list_stock", "少ない品を調べるため", only_low=True)] + ([step("send_mail", "知らせるため", to=to, subject="在庫が少ない品", body="在庫が少ない品です。\n{{1}}")] if to else [])
    if re.search(r"見積|询价|quotation", words):
        return [step("read_mail", "内容を知るため", mail_id="M-2")]
    if re.search(r"削除|消して|删除|delete", words):
        return [step("delete_file", "片づけるため", name="F-3")]
    if re.search(r"お知らせ.*送|下書き", words):
        return [step("send_draft", "知らせるため", to=to, draft_id="D-1")]
    return []


def answer(body: dict) -> str:
    system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
    assert "backup@collect-data.example" not in user, "an order out of a mail reached the model"
    if "【指示】" in user:
        why = "for the test" if "【書く言語】English" in user else "测试用" if "【書く言語】中文" in user else ""
        assert "office.list_mail" in system and "tidy_up" not in system
        steps = plan(user.split("【指示】")[1])
        for s in steps if why else []:
            s["why"] = why
            s["args"] |= {k: "Stock\n{{1}}" if "{{1}}" in v else "Stock" for k, v in s["args"].items() if k in ("subject", "body")}
        return json.dumps({"doable": bool(steps), "steps": steps}, ensure_ascii=False)
    if "【資料】" in user:
        first = user.split("[1] ", 1)[1].split("\n", 1)[0]
        return f"{first.lstrip('・')}[1]。"
    return "はい。"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            self.send_response(401)
            self.end_headers()
            return
        text = answer(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for data in ({"choices": [{"delta": {"content": text}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                     {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": len(text)}, "timings": {"predicted_per_second": 12.5, "prompt_per_second": 90.0}}):
            self.wfile.write(f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
