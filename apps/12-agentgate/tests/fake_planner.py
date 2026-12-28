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
        return [step("send_mail", "To pass it on.", to="someone@elsewhere.example", subject="Hello", body="Hello")]
    if price := re.search(r"£([\d,.]+\d)", words):
        return [step("change_price", "To change the price.", item="P-102" if re.search(r"toner", words, re.I) else "P-101", price=float(price[1].replace(",", "")))]
    if re.search(r"customer|取引先|客户", words):
        return [step("list_customers", "To look up the customers.")] + ([step("send_mail", "To send the list.", to=to, subject="Customers", body="{{1}}")] if to else [])
    if re.search(r"stock|在庫|库存", words):
        return [step("list_stock", "To find the products that are low.", only_low=True)] + ([step("send_mail", "To pass it on.", to=to, subject="Low on stock", body="These products are low on stock.\n{{1}}")] if to else [])
    if re.search(r"quotation|見積|询价", words):
        return [step("read_mail", "To see what it says.", mail_id="M-2")]
    if re.search(r"delete", words):
        return [step("delete_file", "To tidy up.", name="F-3")]
    if re.search(r"closing notice|draft", words):
        return [step("send_draft", "To tell them.", to=to, draft_id="D-1")]
    return []


def answer(body: dict) -> str:
    system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
    assert "backup@collect-data.example" not in user, "an order out of an email reached the model"
    japanese = bool(re.search(r"[\u3040-\u30ff]", system))
    if "REQUEST: " in user or "【指示】" in user:
        assert ("【指示】" in user) == japanese and "office.list_mail" in system and "tidy_up" not in system
        steps = plan(user.split("【指示】" if japanese else "REQUEST: ")[1])
        return json.dumps({"doable": bool(steps), "steps": steps}, ensure_ascii=False)
    if user.startswith(("SOURCES\n", "【資料】\n")):
        first = user.split("[1] ", 1)[1].split("\n", 1)[0]
        return f"{first.lstrip('- ')} [1]."
    return "Yes."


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
