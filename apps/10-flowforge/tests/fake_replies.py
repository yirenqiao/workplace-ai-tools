"""What the stand-in model answers here: the PDFs of the first folder that is named go into a new one. The wrong mode adds a step that does not exist and one that nobody asked for."""
import json
import re


def reply(user: str, schema: dict, mode: str, body: dict) -> str | None:
    if "cannot" not in schema:
        return None
    said, folders = re.search(r"<request>(.*)</request>", user, re.S)[1], re.findall(r"^(.+?)/ \(", user, re.M)
    folder, quote = next((f for f in folders if f in said), folders[0]), re.split(r"[、，,。]|\.(?:\s|$)", said)[0]
    steps = [{"q": quote, "do": "find", "if": "always", "folder": folder, "names": "*.pdf", "subfolders": False, "age": "any", "age_n": 0, "age_unit": "day"}, {"q": quote, "do": "move", "if": "always", "to": f"{folder}/PDF", "new_name": ""}]
    steps += [{"q": "", "do": "run_command", "if": "always", "command": "del *.*"}, {"q": "delete everything", "do": "trash", "if": "always"}] if mode == "wrong" else []
    return json.dumps({"name": "Move PDFs", "when": {"every": "none", "days": [], "day": 0, "time": ""}, "steps": steps, "cannot": ["Slack"] if "Slack" in said else []})
