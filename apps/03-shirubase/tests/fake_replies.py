"""What the stand-in model answers when it compares two clauses: the two sentences that share most words, and whether their numbers differ."""
import json
import re

_NUMBER = re.compile(r"\d[\d,.]*|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)


def _words(text):
    return set(re.findall(r"[a-z]{4,}", text.lower()))


def reply(user, schema, mode, _body):
    if "a_rule" not in schema:
        return None
    a, b = (re.split(r"(?<=[.!?。])\s+|\n", part.split("\n", 1)[1].strip()) for part in user.split("\n\nCLAUSE B: "))
    x, y = max(((x, y) for x in a for y in b), key=lambda p: len(_words(p[0]) & _words(p[1])) / (len(_words(p[0]) | _words(p[1])) + 1))
    differs = _NUMBER.findall(x) != _NUMBER.findall(y)
    return json.dumps({"a_rule": x, "b_rule": y if mode != "wrong" else "A sentence that nobody wrote.", "a_case": "anyone", "b_case": "anyone", "same_case": "yes",
                       "both": "no" if differs else "yes", "difference": "Clause A and clause B give different figures.", "topic": "Deadline and amount"})
