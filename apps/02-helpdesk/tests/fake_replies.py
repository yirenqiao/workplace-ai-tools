"""What the stand-in model says to HelpDesk AI (see packages/ai-core/tests/fake_llama_server.py)."""
import json
import re

WORDS = {"家からVPN": "VPN connect home internet", "在家连不上": "VPN connect home internet", "聞こえ": "microphone teams calls"}


def shared(question: str, text: str) -> int:
    return len({w[:5] for w in re.findall(r"[a-z]{4,}", question.lower())} & {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower())})


def reply(user: str, schema: dict, mode: str, body: dict) -> str | None:
    if "u" in schema:       # only this message is an emergency that the fixed rules do not know
        return json.dumps({"u": "intrusion" if "chair was still warm" in user else "none", "c": "mail" if "calls" in user else "other"})
    if "steps" in schema:
        first, answer = re.match(r"QUESTION 1\n(.*?)\nANSWER\n(.*?)(?=\n\nQUESTION |\Z)", user, re.S).groups()
        steps = [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", answer) if x.strip()] + (["Pay the administrator £39.80."] if mode == "wrong" else [])
        return json.dumps({"title": "Nobody can hear your microphone", "when": [first.split("\n")[0]], "steps": steps, "notes": []})
    if body["messages"][0]["content"].startswith("You turn a question into search words"):
        return next((words for part, words in WORDS.items() if part in user), user)
    if user.startswith("SOURCES\n") and mode != "wrong":          # a real model says so when no source fits
        sources, question = user[len("SOURCES\n"):].rsplit("\n\nQUESTION\n", 1)
        return None if not question.isascii() or shared(question.split("\n(")[0], sources) else "Not found"
    return None
