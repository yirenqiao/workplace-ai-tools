"""What the stand-in model says to the prompts of LocalMind. Asked before packages/ai-core/tests/fake_llama_server.py answers itself."""
import json
import re

SEARCH_WORDS = {"ロンドン": "hotel limit London night", "伦敦": "hotel limit London night"}


def reply(user, schema, mode, body):
    system = body["messages"][0]["content"]
    if system.startswith("You turn a question into search words"):
        return next((words for name, words in SEARCH_WORDS.items() if name in user), "canteen menu")
    if "findings" in schema:          # do these two passages contradict each other? Only two different limits for a hotel do.
        parts = re.split(r"\n\n(?=PASSAGE B: |【文書B】)", user)
        hotel = [next((s for s in re.split(r"(?<=[.])\s", p) if re.search(r"hotel\b.*£\d+ a night", s)), "") for p in (x.split("\n", 1)[1] for x in parts)]
        if not all(hotel):
            return json.dumps({"findings": []})
        differs = len(set(re.findall(r"£\d+", " ".join(hotel)))) > 1
        relation = schema["findings"]["items"]["properties"]["relation"]["enum"][0 if differs else 1]
        return json.dumps({"findings": [{"a_quote": hotel[0], "b_quote": hotel[1] if mode != "wrong" else "A sentence that stands nowhere.", "why": "The amounts differ.", "relation": relation, "topic": "Limit for a hotel"}] * 2})
    if "summary" in schema:
        return json.dumps({"summary": "The main points for the test.", "check": "Please check the deadline."})
    return None
