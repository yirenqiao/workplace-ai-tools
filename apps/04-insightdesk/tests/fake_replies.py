"""What the stand-in model says to InsightDesk: the meaning of a word, and the text of the monthly report. It takes everything from the prompt."""
import json
import re

MEANS = {"courier": "Expense type is Delivery", "outlet": "Split by: Branch"}


def reply(user, schema, mode, body):
    if "guesses" in schema and user.startswith("FACTS"):         # one sentence per fact, and in the "wrong" mode a number of its own
        facts = re.findall(r"^\[(\d+)\] (.+)$", user, re.M)
        lines = [{"text": text, "facts": [int(n)]} for n, text in facts[:3]] + ([{"text": "Sales were £98,765,432.", "facts": [1]}] if mode == "wrong" else [])
        return json.dumps({"summary": lines, "guesses": [{"text": "A large customer may have moved to another supplier.", "check": "Ask the sales person about the last meeting."}]})
    if schema and user.startswith("TABLE"):
        said = {}
        for w, v in schema.items():
            choices = v["properties"]["choice"]["enum"]          # the last two are "says nothing" and "not in this table"
            said[w] = {"is": "a test", "choice": next((c for c in choices for key, end in MEANS.items() if key in w and c.endswith(end)), choices[-1] if any(x in w for x in (*MEANS, "stock")) else choices[-2])}
        return json.dumps(said)
    return None
