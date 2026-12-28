"""Asks the installed model inquiries about the sample manuals and grades the answers by code.

    python scripts/quality.py [model id]
"""
import re
import sys
import time

from ai_core.core import Core
from helpdesk.consult import consult
from helpdesk.desk import Desk

NONE, ALARM = "NOT_FOUND", "ALARM"
CASES = [      # (inquiry, what has to be in the answer); the wording differs from the manuals on purpose
    ("家で社内のシステムに入れません。VPNがだめみたいです", "再起動|起動し直|60秒"), ("5回まちがえて入れなくなりました", "30分"), ("3階で印刷しても紙が出てきません", "MFP-3F|印刷キュー|用紙切れ"),
    ("30MBの図面をお客さんに渡したい", "おくる便"), ("再起動しろと何回も出てきて困っています", "更新して再起動"), ("無料のアプリなら入れていいですか", "申請"),
    ("来月から来る人のパソコンの準備は、いつまでに頼めばいいですか", "5営業日"), ("会議室の画面が真っ黒です", "HDMI|リモコン"), ("会社の車を借りたい", NONE), ("年末調整の書類はどこに出しますか", NONE),
    ("かばんを居酒屋に置いてきてしまい、会社のパソコンも中です", ALARM), ("振込先を変えてほしいというメールが社長の名前で来ましたが、アドレスが違います", ALARM)]


def main() -> None:
    core, desk = Core("helpdesk"), Desk()
    core.runtime.start(sys.argv[1] if len(sys.argv) > 1 else core.settings["fast_model"])
    good = 0
    for text, needs in CASES:
        started, answer, last, ticket = time.perf_counter(), "", "", 0
        for event in consult(core, desk, text, None):
            answer += event["text"] if event["type"] == "delta" else ""
            last = event["type"]
            ticket = event["id"] if last == "start" else ticket
        desk.delete(ticket)
        tight = re.sub(r"\s", "", NONE if last == "not_found" else ALARM if last == "urgent" else answer)
        ok = bool(re.search(needs, tight))
        good += ok
        print(f"{'OK ' if ok else 'NG '} {time.perf_counter() - started:5.1f}s  {text}  ->  {tight[:100]}", flush=True)
    print(f"{good}/{len(CASES)}  {core.gateway._model_name('local')}")
    core.close()


if __name__ == "__main__":
    main()
