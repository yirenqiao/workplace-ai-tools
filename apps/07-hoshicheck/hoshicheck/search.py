"""Finds the passages of the papers that belong to a question: by its words, and by its meaning when a small language model for that is there.

No topic is needed. A question in words that no rule knows still leads to the papers.
"""
from __future__ import annotations

from ai_core.embed import similarity
from ai_core.errors import AIError
from ai_core.textindex import TextIndex

from .judge import Material, pairs
from .reading import Unit, norm

LENGTH = 420


class Passages:
    def __init__(self, m: Material):
        self.rows: list[tuple[Unit, str]] = []
        for u in m.units:
            part: list[str] = []
            for line in () if u.draft else [pairs(u, r) for r in u.rows] or u.text.split("\n"):
                if part and sum(map(len, part)) + len(line) > LENGTH:
                    self.rows.append((u, "\n".join(part)))
                    part = []
                part.append(line[:LENGTH])
            if part:
                self.rows.append((u, "\n".join(part)))
        self.index = TextIndex([norm(t) for _, t in self.rows], [norm(f"{u.head} {u.label} {u.name}") for u, _ in self.rows])
        self.vectors: list | None = None

    def learn(self, embedder) -> None:
        """Reads every passage once with the model for meanings. Without it the words have to do."""
        if self.vectors is None and self.rows and embedder.available():
            try:
                self.vectors = embedder.documents([(f"{u.head} {u.label}", t) for u, t in self.rows])
            except AIError:
                self.vectors = []

    def find(self, question: str, title: str = "", quotes: list[str] | None = None, k: int = 8, embedder=None) -> list[tuple[Unit, str, float]]:
        """The best passages. ``title``: the topic, which adds weight. ``quotes``: what the rules found is read again in its surroundings."""
        score: dict[int, float] = {}
        for query, share in ((question, .6), (f"{question} {title}", .4)):
            hits = self.index.search(norm(query), 40)
            for h in hits:
                score[h["index"]] = score.get(h["index"], 0) + share * h["score"] / (hits[0]["score"] or 1)
        if self.vectors and embedder is not None:
            q = embedder.query(question)
            near = [similarity(q, v) for v in self.vectors]
            top = max(near)
            score = {i: .4 * score.get(i, 0) + max(0.0, 1 - (top - n) / .25) for i, n in enumerate(near)}
        for i, (_, text) in enumerate(self.rows):
            if any(q[:40] in text.replace("\n", " ") for q in quotes or () if q):
                score[i] = score.get(i, 0) + .4
        return [(*self.rows[i], s) for i, s in sorted(score.items(), key=lambda x: (-x[1], x[0]))[:k] if s > 0]
