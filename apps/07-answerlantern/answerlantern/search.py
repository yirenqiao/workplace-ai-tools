"""Finds the passages of the papers that belong to a question: by its words, and by its meaning when a small language model for that is there.

No topic is needed. A question in words that no rule knows still leads to the papers.
"""
from __future__ import annotations

from ai_core.embed import similarity
from ai_core.errors import AIError
from ai_core.textindex import TextIndex, tokenize

from .judge import Material, pairs
from .reading import Unit, norm

LENGTH = 420
# words that people use for the same thing in questionnaires, policies and chats; one family a line
_FAMILIES = [frozenset(tokenize(line)) for line in """leaver leave leaving quit resign former ex-employee departure terminated last-day
visitor guest caller reception badge escort accompany
phishing scam fraud fake dodgy false spoof suspicious
training course teach instruct awareness lesson talk session learn trained
backup copy copies restore recover snapshot
password passphrase login PIN
mfa two-factor two-step second-factor 2fa authenticator code token multi-factor
encrypted encryption BitLocker FileVault encrypt
dispose disposal shred destroy wipe erase scrap recycle tip thrown wiped
virus antivirus malware Defender endpoint ransomware
update patch fix firmware
firewall router FortiGate inbound port
policy rule guideline handbook procedure instruction standard
incident breach attack hacked leak emergency compromised
insurance insured cover premium broker
responsible accountable charge appointed owner runs
supplier vendor subcontractor provider contractor outsourced
privacy GDPR commissioner ICO personal
background DBS police criminal reference vetting screening
confidential secrecy non-disclosure NDA
remote home VPN tunnel hotel travelling
phone mobile smartphone tablet handset
laptop computer PC notebook desktop
server cupboard comms rack
log event audit alert monitor
account login user sign-in
admin administrator privileged rights
delete retention kept erase
country hosted region stored
certificate certified ISO accreditation
test exercise practise drill rehearsal tried
key fob badge lock
camera CCTV recorder footage
wifi wireless guest SSID
usb stick removable external
starter joiner induction onboarding
turnover revenue sales fees income
employee staff people headcount worker
address street premises
supported unsupported expired outdated end-of-life""".splitlines()]


def _family(text: str) -> str:
    """The other words of every family that the text touches: "quits" also looks for "leaver" and "former"."""
    said = set(tokenize(text))
    return " ".join(sorted({w for f in _FAMILIES if f & said for w in f} - said))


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

    def find(self, question: str, title: str = "", quotes: list[str] | None = None, k: int = 8, embedder=None, wide: bool = True) -> list[tuple[Unit, str, float]]:
        """The best passages. ``title``: the topic, which adds weight. ``quotes``: what the rules found is read again in its surroundings. ``wide``: also by other words for the same thing."""
        score: dict[int, float] = {}
        both = f"{question} {title}".strip()
        for query, share in ((question, .6), (both, .4), (_family(norm(both)) if wide else "", .3)):
            hits = self.index.search(norm(query), 40) if query else []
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
