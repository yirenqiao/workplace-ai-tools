"""What the stand-in model says in the tests of FlawLantern. The mode "wrong" quotes words that stand nowhere, and invents a number and a promise."""
import json


def reply(user: str, schema: dict, mode: str, body: dict) -> str | None:
    if list(schema) == ["quote", "why", "verdict"] and "SERVER RESPONSE\n" in user:
        first = next((x.strip() for x in user.split("SERVER RESPONSE\n", 1)[1].split("\n") if len(x.strip()) >= 10), "")
        return json.dumps({"quote": first[:60] if mode != "wrong" else "words that nobody wrote", "why": "The evidence is in the response.", "verdict": "real"})
    if user.startswith("DRAFT\n"):
        return user[6:].replace("Every recorded response was read again", "We read every recorded response again") + ("\nThis will cost £99,999, and then your site is safe." if mode == "wrong" else "")
    return None
