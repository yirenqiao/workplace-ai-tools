"""What the stand-in model says to ChartLantern in English: the same facts, a little differently. The wrong mode invents a number and a reason."""
import json
import re


def reply(user, schema, mode, body):
    if not user.startswith("HEADING: "):
        return None
    facts = re.findall(r"^\[(\d+)\] (.+)$", user, re.M)
    return json.dumps({"head": user.split("HEADING: ")[1].split("\n")[0], **{f"s{n}": x.replace("totalled", "came to a total of").replace("That was", "This was") + (" The rain drove 99,999 people away." if mode == "wrong" else "") for n, x in facts}})
