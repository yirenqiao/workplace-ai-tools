"""Answers from StrataDB: off by default, and never a reason for an app to fail."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ai_core import answer, memory
from ai_core.core import Core

HITS = [{"doc_id": 1, "doc": "旅費規程", "heading": "宿泊費", "text": "宿泊費は1泊12,000円まで。", "level": "internal"}, {"doc_id": 1, "doc": "旅費規程", "heading": "日当", "text": "日当は2,500円。", "level": "internal"}]
Q = "宿泊費はいくらまでですか"


class Strata:
    """Stands in for StrataDB."""

    def __init__(self):
        self.seen, self.reply, self.status, outer = [], {"hit": False}, 200, self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                outer.seen.append((self.path, self.headers.get("X-Memory-Key"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                data = json.dumps(outer.reply if self.path.endswith("lookup") else {"id": "x"}).encode() if outer.status == 200 else b"<html>"
                self.send_response(outer.status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def connect(self, home, app="localmind", url=""):
        (home / "memory.json").write_text(json.dumps({"url": url or f"http://127.0.0.1:{self.server.server_port}", "keys": {app: "secret"}}), encoding="utf-8")


@pytest.fixture
def strata():
    s = Strata()
    yield s
    s.server.shutdown(), s.server.server_close()


@pytest.fixture
def core(home, monkeypatch):
    c = Core("localmind")
    c.asked = 0

    def run(messages, feature, **kw):
        c.asked += 1
        yield {"type": "route", "destination": "external", "model": "m-1", "level": "internal", "reasons": [], "why": "allowed"}
        yield {"type": "delta", "text": "1泊12,000円までです[1]。"}
        yield {"type": "usage", "prompt_tokens": 100, "completion_tokens": 9}
    monkeypatch.setattr(c.gateway, "run", run)
    return c


def ask(core, hits=HITS, **kw):
    return list(answer.stream(core.gateway, hits, Q, "chat", **kw))


def old(**more):
    ids = [p["id"] for p in memory._passages(HITS)]
    return {"hit": True, "id": "e1", "log": "l1", "text": "上限は12,000円です[1]。", "question": "宿泊費の上限は？", "asked_at": "2026-12-01T09:00:00", "model": "m-1", "level": "internal", "sources": [ids[0]], "cited": [1]} | more


def test_nothing_happens_until_somebody_connects_the_app(core, strata, home):
    assert [e["type"] for e in ask(core)] == ["sources", "route", "delta", "usage", "checked"]
    strata.connect(home, app="shirubase")
    assert core.asked == 1 and ask(core)[-1]["type"] == "checked" and not strata.seen


def test_a_new_answer_is_handed_over_without_the_texts(core, strata, home):
    strata.connect(home)
    ask(core)
    for _ in range(100):
        if len(strata.seen) == 2:
            break
        time.sleep(.05)
    (path1, key, _), (path2, _, body) = strata.seen
    assert (path1, path2, key) == ("/memory/lookup", "/memory/remember", "secret")
    assert (body["model"], body["place"], body["tokens_in"], body["tokens_out"], body["cited"]) == ("m-1", "external", 100, 9, [1])
    assert "日当は2,500円" not in json.dumps(strata.seen, ensure_ascii=False)


def test_an_old_answer_needs_no_ai_and_its_numbers_fit(core, strata, home):
    strata.connect(home)
    strata.reply = old()
    events = ask(core, HITS[::-1])          # the same texts in another order: source 1 is number 2 now
    assert core.asked == 0 and [e["type"] for e in events] == ["sources", "route", "memory", "delta", "checked"]
    assert events[1]["destination"] == "memory" and events[2]["question"] == "宿泊費の上限は？" and events[3]["text"] == "上限は12,000円です[2]。" and events[4]["ok"]
    assert core.store.audit_rows()[0]["destination"] == "memory"


def test_an_old_answer_that_does_not_fit_the_texts_is_not_used(core, strata, home):
    strata.connect(home)
    for wrong in (old(text="上限は99,000円です[1]。"), old(sources=["0" * 32]), old(text="上限は12,000円です[7]。"), {"hit": True}, ["nonsense"]):
        strata.reply, core.asked = wrong, 0
        assert not any(e["type"] == "memory" for e in ask(core)) and core.asked == 1


def test_a_conversation_is_never_looked_up(core, strata, home):
    strata.connect(home)
    ask(core, history=[{"role": "user", "content": "前の話"}, {"role": "assistant", "content": "はい"}])
    assert not strata.seen


def test_trouble_with_stratadb_changes_nothing(core, strata, home):
    strata.connect(home)
    strata.status = 500
    assert ask(core)[-1]["type"] == "checked"
    strata.connect(home, url="http://127.0.0.1:9")          # not running
    assert ask(core)[-1]["type"] == "checked"
    strata.connect(home, url="http://example.com")          # never outside
    assert memory._call("localmind", "/memory/lookup", {}) is None
    (home / "memory.json").write_text("{broken", encoding="utf-8")
    assert ask(core)[-1]["type"] == "checked" and core.asked == 3


def test_hints_for_the_model_are_no_part_of_the_question():
    assert memory._own_words("在宅勤務は週に何日ですか\n（[1] が、質問にいちばん近い条文です。[1] に答えがあるかを、先に確かめてください。）") == "在宅勤務は週に何日ですか"
    assert memory._own_words("宿泊費（2025年12月時点）は？") == "宿泊費（2025年12月時点）は？"
    assert memory._own_words("How many days?\n([1] is the clause nearest to the question. Check first whether [1] has the answer.)") == "How many days?"
