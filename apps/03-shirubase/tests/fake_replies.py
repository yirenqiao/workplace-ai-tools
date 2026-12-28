"""What the stand-in model answers when it compares two clauses: the two sentences that share most words, and whether their numbers differ."""
import json
import re

_NUMBER = re.compile(r"\d[\d,.]*|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)


def _words(text):
    return set(re.findall(r"[a-z]{4,}", text.lower()))


def reply(user, schema, mode, _body):
    if "a_rule" not in schema or not re.match(r"CLAUSE A: |【条文A】", user):
        return None
    a, b = (re.split(r"(?<=[.!?。])\s+|\n", part.split("\n", 1)[1].strip()) for part in re.split(r"\n\n(?=CLAUSE B: |【条文B】)", user))
    x, y = max(((x, y) for x in a for y in b), key=lambda p: len(_words(p[0]) & _words(p[1])) / (len(_words(p[0]) | _words(p[1])) + 1))
    differs = _NUMBER.findall(x) != _NUMBER.findall(y)
    return json.dumps({"a_rule": x, "b_rule": y if mode != "wrong" else "A sentence that nobody wrote.", "difference": "Clause A and clause B give different figures.",
                       "relation": schema["relation"]["enum"][0 if differs else 1], "topic": "Deadline and amount"})
