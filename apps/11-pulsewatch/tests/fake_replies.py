"""What the stand-in model says to PulseWatch in English. The wrong mode is certain, and names no source."""
import json
import re


def reply(user: str, schema: dict, mode: str, body: dict) -> str | None:
    if list(schema) == ["why", "pick", "look"] and user.startswith("FACTS\n"):
        n = int(re.search(r"^\[(\d+)\] CHANGE", user, re.M)[1])
        return json.dumps({"why": f"It came shortly before the stop and may have been the cause [{n}]." if mode != "wrong" else "This was definitely the cause.", "pick": n, "look": ["the settings file"]})
    if user.startswith("DRAFT\n"):
        text = user.removeprefix("DRAFT\n").replace("is not over yet", "is still going on")
        return text + ("\nAbout 9,999 customers were hit." if mode == "wrong" else "")
    return None
