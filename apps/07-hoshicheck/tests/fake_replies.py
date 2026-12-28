"""What the stand-in model says to this program: it copies from the text that it is given. FAKE_LLAMA=wrong invents a sentence and a number."""
import json
import re


def _sentences(block: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", block) if len(s.strip()) > 12]


def reply(user: str, schema: dict, mode: str, body: dict) -> str | None:
    if "quotes" in schema and user.startswith("SOURCES"):
        sources, question = user.split("\n\nQUESTION\n", 1)
        sources = sources.split("\n\nCOUNTED IN THE LISTS\n")[0]
        blocks = [b.split("\n", 1) for b in re.split(r"\n\n(?=\[\d+\])", sources.removeprefix("SOURCES\n"))]
        asked = {w[:5] for w in re.findall(r"[a-z]{4,}", question.split("\n\nCopy", 1)[0].lower())}
        best = max(((len(asked & {w[:5] for w in re.findall(r"[a-z]{4,}", s.lower())}), int(re.search(r"\d+", b[0])[0]), s) for b in blocks if len(b) > 1 for s in _sentences(b[1])), key=lambda x: x[0], default=None)
        if mode == "wrong":
            return json.dumps({"quotes": [{"n": 1, "text": "All 99 employees passed the examination of the security agency."}], "missing": [], "answer": "yes"})
        return json.dumps({"quotes": [{"n": best[1], "text": best[2]}] if best and best[0] else [], "missing": ["who checks it"], "answer": "partly" if best and best[0] else "nothing"})
    if user.startswith("QUESTION\n") and "\n\nNOTES\n" in user:
        notes = [re.sub(r"^- \(\w+\) ", "", x) for x in user.split("\n\nNOTES\n")[1].split("\n") if x.startswith("- (r")]
        return "We can confirm this. " + " ".join(notes[:2]) + (" It was checked 99 times on every computer." if mode == "wrong" else "")
    if user.startswith("TEMPLATE\n"):
        text = user.removeprefix("TEMPLATE\n").split("\n\nOUR RULES\n")[0]
        return re.sub(r"\[role\]", "the IT Manager", text) + (" This applies to 99 devices." if mode == "wrong" else "")
    return None
