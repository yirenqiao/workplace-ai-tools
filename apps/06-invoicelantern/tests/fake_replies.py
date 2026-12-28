"""What the stand-in model answers to the prompts of this app. The "wrong" mode makes things up."""
import json
import re


def reply(user, schema, mode, body):
    if schema and all("line" in v.get("properties", {}) for v in schema.values()):          # where does this field stand?
        lines, said = dict((int(n), x) for n, x in re.findall(r"^\[(\d+)\] (.*)$", user, re.M)), {}
        for k in schema:
            n = next((n for n, x in lines.items() if {"number": "Slip:", "recipient": "Brackenmoor"}.get(k, "\0") in x), 0)
            said[k] = {"line": n, "text": lines[n].split(": ")[-1] if n else ""} if mode != "wrong" else {"line": 1, "text": "999-INVENTED"}
        return json.dumps(said)
    if list(schema) == ["account"]:
        return json.dumps({"account": "Freight and delivery" if "Logistics" in user else "Marketing and design"})
    if user.startswith("DRAFT\n"):
        return user[len("DRAFT\n"):].replace("Thank you for", "Many thanks for") + ("\nThe difference is £99,999.00." if mode == "wrong" else "")
    return None
