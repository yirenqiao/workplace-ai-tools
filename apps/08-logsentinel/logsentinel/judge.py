"""From events to incidents. The question is not "was there an attack?" – there is one every night – but "did one get through?"

Every answer here follows from fixed rules, so the same logs always give the same result, and each statement carries the file and the line
it rests on. No language model takes part.
"""
from __future__ import annotations

import bisect
import hashlib
import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import deeds, web
from .read import Event, is_inside

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
ORDER = {"yes": 0, "maybe": 1, "watch": 2, "no": 3}
_LOGIN_PATH = re.compile(r"(?i)log[-_]?in|sign[-_]?in|logon|wp-login|xmlrpc\.php|(?<![a-z])auth(?:enticate)?(?![a-z])|(?<![a-z])sessions?(?![a-z])|/owa/auth|(?<![a-z])admin/?$")
_RESET = re.compile(r"(?i)(?:reset|forgot(?:ten)?|recover|lost)[-_]?(?:my[-_]?)?(?:pass(?:word|wd)?|pwd)?(?:\.\w+)?/?$")
_SCRIPT = re.compile(r"(?i)\.(?:php\d?|phtml|phar|jspx?|aspx?|ashx|asmx|cgi|pl|py|cfm)$")
_UPLOAD = re.compile(r"(?i)/(?:uploads?|upfiles?|user_?files|attachments?|images?|img|avatars?|tmp|temp|gallery|photos?)/")
_TESTISH = re.compile(r"(?i)^(?:test|guest|demo|admin|administrator|root|user\d*|temp|tmp|backup|scan(?:ner)?|support|oracle|postgres|mysql|ftp|pi|ubuntu|vpn(?:user|test)?|training|trainee|intern|kiosk|scans?|printer|copier|reception|office|shared|kensyu|sample)\d*$")
_WEB_USER = re.compile(r"(?i)^(?:www-data|apache|nginx|httpd|www|http|daemon|nobody|iusr|defaultapppool)$")
_PACKED = re.compile(r"(?i)\.(?:zip|7z|rar|tar|tgz|gz|bz2|xz|sql|bak|dump|dmp|mdb|sqlite3?|db|csv|xlsx?|pst|old|orig)$")
_SERVER_PROGRAM = re.compile(r"(?i)(?:^|\\|/)(?:w3wp|httpd|apache2?|nginx|php-cgi|php|tomcat\d*|java|sqlservr|mysqld)(?:\.exe)?$")
_SHELL = re.compile(r"(?i)(?:^|[\\/\s\"'])(?:cmd|powershell|pwsh|cscript|wscript|mshta|rundll32|certutil|bitsadmin)(?:\.exe)?(?=[\s\"']|$)|(?:^|/)(?:ba|da|z)?sh(?:\s|$)")
_OWN_GUARD = re.compile(r"(?i)\\ProgramData\\Microsoft\\Windows Defender\\")
_ODD_PLACE = re.compile(r"(?i)\\(?:temp|tmp|public|appdata|perflogs|programdata|recycler)\\|/(?:tmp|dev/shm|var/tmp)/|%(?:temp|comspec|public|appdata)%|powershell|cmd(?:\.exe)?\"?\s+/c|\\\\127\.0\.0\.1|-enc\b|https?://")


@dataclass
class Step:
    """One line of the story."""
    time: datetime
    code: str
    file: int
    line: int
    params: dict = field(default_factory=dict)
    weight: int = 0
    count: int = 1
    end: datetime | None = None
    more: list[int] = field(default_factory=list)          # further lines of the same kind


@dataclass
class Incident:
    key: str
    got: str
    kind: str
    who: list[str]
    accounts: list[str]
    start: datetime
    end: datetime
    steps: list[Step]
    reasons: list[tuple[str, dict]]
    unknown: list[tuple[str, dict]] = field(default_factory=list)
    entry: Step | None = None
    lines: int = 0
    addresses: int = 0
    hosts: list[str] = field(default_factory=list)
    kinds: dict = field(default_factory=dict)
    agents: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- what is usual on this web site
class Site:
    def __init__(self):
        self.sizes: dict[str, Counter] = defaultdict(Counter)          # path -> (status, size) of requests without anything suspicious
        self.visitors: dict[str, set] = defaultdict(set)
        self.first: dict[str, datetime] = {}
        self.count: Counter = Counter()
        self.alike: dict[int, set] = defaultdict(set)          # size -> paths that were answered with 200 and this size

    def add(self, path: str, e: Event, clean: bool) -> None:
        d = e.data
        self.count[path] += 1
        if len(self.visitors[path]) < 50:
            self.visitors[path].add(e.ip)
        if path not in self.first or e.time < self.first[path]:
            self.first[path] = e.time
        if clean:
            self.sizes[path][d["status"], d["size"]] += 1
        if d["status"] == 200 and d["size"] > 0 and len(self.alike[d["size"]]) < 40:
            self.alike[d["size"]].add(path)

    def same_for_all(self, size: int) -> bool:
        """This size is what the site answers for all sorts of addresses: a "not found" page that says 200, or the page of a single-page program."""
        if size <= 0:
            return False
        near = set()
        for s in range(size - 3, size + 4):
            near |= self.alike.get(s, set())
        return len(near) >= 6 or size in {s for (st, s), n in self.sizes.get("/", Counter()).items() if st == 200}

    def usual(self, path: str) -> list[int]:
        return [s for (st, s), n in self.sizes.get(path, Counter()).items() if st == 200 and s > 0]


def _near(a: int, b: int, share: float = .03, least: int = 24) -> bool:
    return abs(a - b) <= max(least, share * max(a, b))


# ---------------------------------------------------------------- the analysis
class Analysis:
    def __init__(self, names: list[str], events: list[Event], known: set[str] = frozenset(), zone=None):
        self.names, self.known, self.zone = names, known, zone
        events.sort(key=lambda e: (e.time, e.file))          # within a second: as the file has it
        self.events = [e for e in _once(events) if e.ip not in known]
        self.left_out = sum(e.ip in known for e in events) if known else 0
        self.sites: dict[str, Site] = defaultdict(Site)
        self.hits: dict[str, list] = defaultdict(list)          # ip -> [(event, rule, evidence)]
        self.by_ip: dict[str, list[Event]] = defaultdict(list)
        self.for_ai: dict[str, list[Event]] = defaultdict(list)          # text for an AI in a login name or a file name
        self.requests = Counter()
        self.entries: list[Incident] = []
        self._off = None
        self.calm: list[dict] = []          # looked at and found harmless
        self.server_users: dict[str, set[str]] = defaultdict(set)
        self.by_server: set[int] = set()          # commands that a web server or database started
        self.taken: set[int] = set()          # events that already belong to the story of an intruder
        self.incidents: list[Incident] = []
        names_of = {e.data["sid"]: e.data.get("name") or e.user for e in self.events if e.data.get("sid")}
        for e in self.events if names_of else ():          # Windows often writes only the number of a member
            if e.what == "group_added" and e.data.get("name") in names_of:
                e.data["name"] = names_of[e.data["name"]]
        self.machines: dict[str, set[str]] = defaultdict(set)          # name -> its addresses inside: Windows notes both when another machine logs in
        self.resets: dict[str, list[Event]] = defaultdict(list)
        for e in self.events:
            if e.what == "login_ok" and e.kind == "windows" and e.data.get("from") and is_inside(e.ip):
                self.machines[e.data["from"].lower()].add(e.ip)
            elif e.what == "password_reset":
                self.resets[e.data.get("name", "").lower()].append(e)
        self._times = [e.time for e in self.events]
        self._tunnels()
        self._run()

    def _tunnels(self) -> None:
        """Who had which address of the VPN pool, and when. Such an address is no place: the next day it belongs to somebody else."""
        self.pool: dict[str, list[list]] = defaultdict(list)          # address -> [from, to, the login behind it]
        logins: dict[tuple, Event] = {}
        for e in self.events:
            if e.kind != "vpn":
                continue
            who = (e.ip, e.user.lower())
            if e.what == "login_ok":
                logins[who] = e
            if (t := e.data.get("tunnelip")) and e.what in ("login_ok", "tunnel"):
                if self.pool[t] and self.pool[t][-1][2] is logins.get(who):
                    continue
                if self.pool[t]:
                    self.pool[t][-1][1] = min(self.pool[t][-1][1], e.time)
                self.pool[t].append([e.time, e.time + 7 * DAY, logins.get(who, e)])
            elif e.what == "logout":
                for s in (s for spans in self.pool.values() for s in spans[-1:] if (s[2].ip, s[2].user.lower()) == who and s[1] > e.time):
                    s[1] = e.time
        self._relays: dict[str, bool] = {}
        self._names = None
        # which machine has which address inside? The firewall saw a visit to an address, and at that time this machine noted a login from the visitor
        came = defaultdict(list)
        for e in self.events:
            if e.kind == "windows" and e.what == "login_ok" and is_inside(e.ip):
                came[e.ip].append(e)
        for x in self.events:
            if x.what == "traffic" and x.data.get("dstport") in ("3389", "445") and x.data.get("duration", "").isdigit() and is_inside(x.data.get("dstip", "")):
                begin = x.time - timedelta(seconds=int(x.data["duration"]))
                hosts = {e.host.lower() for e in came.get(x.data.get("srcip", ""), ()) if abs(e.time - begin) < timedelta(minutes=2)}
                if len(hosts) == 1:
                    self.machines[hosts.pop()].add(x.data["dstip"])

    def _behind(self, e: Event) -> Event | None:
        """The VPN login behind a login that came from an address of the pool."""
        late = timedelta(minutes=10)          # clocks of two machines rarely agree
        return next((s[2] for s in reversed(self.pool.get(e.ip, ())) if s[0] - late <= e.time <= s[1] + late), None) if e.kind != "vpn" else None

    def _place(self, e: Event) -> str:
        return v.ip if (v := self._behind(e)) else e.ip

    def _sessions(self, e: Event) -> list[tuple[str, datetime, datetime]]:
        """The addresses that the gate gave to this visitor, and for how long."""
        return [(t, s[0], s[1]) for t, spans in self.pool.items() for s in spans if (s[2].ip, s[2].user) == (e.ip, e.user) and abs(s[0] - e.time) < HOUR / 6]

    def _other_name(self, e: Event, user: str) -> str:
        """In through the gate as one person, on to a machine as another: whom does this person never use otherwise?"""
        if self._names is None:
            self._names = defaultdict(set)
            for x in self.events:
                if x.kind == "windows" and x.what == "login_ok" and x.user and (v := self._behind(x)):
                    self._names[v.user.lower(), x.user.lower()].add(id(v))
        found = [(x.time, x.user) for t, a, b in self._sessions(e) for x in self.by_ip[t] if x.kind == "windows" and x.what == "login_ok" and a <= x.time <= b and x.user.lower() != user and len(self._names[user, x.user.lower()]) == 1]
        return min(found)[1] if found else ""

    def _days(self, logins: list[Event], place: str) -> int:
        return len({s.time.date() for s in logins if self._place(s) == place})

    def _relay(self, ip: str) -> bool:
        """Many people behind one address: a gateway inside, or an office whose people mistype and get in in the end. Whoever guesses fails with most names."""
        if ip in self.pool:          # one after the other, not together
            return False
        if ip not in self._relays:
            days = defaultdict(set)
            for x in self.by_ip[ip]:
                if x.what == "login_ok" and x.user:
                    days[x.user.lower()].add(x.time.date())
            good, bad = set(days), {x.user.lower() for x in self.by_ip[ip] if x.what == "login_fail" and x.user}
            self._relays[ip] = len(good) >= 3 and (is_inside(ip) or len(bad - good) <= .4 * len(bad)) or sum(len(d) >= 2 for d in days.values()) >= 2 and bad <= good
        return self._relays[ip]

    def _visited(self, e: Event) -> list[tuple[str, datetime, datetime]]:
        """Machines on which a VPN visitor sat, as the firewall saw it: (name, from, to)."""
        mine = {t for t, _, _ in self._sessions(e)}
        return [(name, x.time - timedelta(seconds=int(x.data["duration"])), x.time) for x in self._between(e.time, e.time + DAY) if x.what == "traffic" and x.data.get("srcip") in mine and x.data.get("dstport") in ("3389", "22") and x.data.get("duration", "").isdigit()
                for name, own in self.machines.items() if x.data.get("dstip") in own] if mine else []

    def site(self, e: Event) -> Site:
        return self.sites[e.host or re.sub(r"(?:[.-]\d+|[.-]\d{8}|\.gz)+$", "", self.names[e.file])]

    def _run(self) -> None:
        for e in self.events:
            if e.ip:
                self.by_ip[e.ip].append(e)
            if e.kind != "web":
                if e.what in ("login_fail", "probe", "too_many", "share", "utm", "process", "sudo", "script") and web.talks_to_ai(f"{e.user} {e.data.get('file', '')} {e.data.get('cmd', '')}".strip()):
                    self.for_ai[e.ip].append(e)
                continue
            self.requests[e.ip] += 1
            d = e.data
            found = web.match(d["target"], d["ua"], d["ref"])
            path = web.path_of(d["target"])
            self.site(e).add(path, e, not found)
            for rule, text in found:
                self.hits[e.ip].append((e, rule, text))
        for ip in list(self.hits):          # the login page of one's own WordPress is no probe when it is there and answers
            kept = [h for h in self.hits[ip] if not (h[1].id == "PROBE-002" and h[0].data["status"] < 400)]
            if kept:
                self.hits[ip] = kept
            else:
                del self.hits[ip]
        self.flags: dict[int, list] = defaultdict(list)          # event -> what was found in it
        for found in self.hits.values():
            for e, rule, text in found:
                self.flags[id(e)].append((rule, text))
        self._logins()
        self._server_commands()
        self._web()
        self._inside()
        self._noise()
        self._merge()
        self.incidents = sorted([*self.entries, *self.incidents], key=lambda i: (ORDER[i.got], -max((s.weight for s in i.steps), default=0), -i.end.timestamp()))

    # -- helpers ------------------------------------------------------------------------------------------------
    def _between(self, start: datetime, end: datetime):
        return self.events[bisect.bisect_left(self._times, start):bisect.bisect_right(self._times, end)]

    def _odd(self, e: Event) -> bool:
        return e.kind == "web" and (id(e) in self.flags or e.data["status"] in (403, 404) or bool(deeds.commands(e.data["target"])))

    def _chain(self, ip: str, start: datetime) -> list[Event]:
        """The suspicious requests of an address that lead up to a moment, without a long break in between."""
        odd = [x for x in self.by_ip[ip] if x.time < start and self._odd(x)]
        out: list[Event] = []
        for x in reversed(odd):
            if (out[-1].time if out else start) - x.time > 3 * HOUR:
                break
            out.append(x)
        return out[::-1]

    def shared(self, ip: str, start: datetime) -> bool:
        """Do ordinary people use this address too, like the way out of an office? Then only what is strange belongs to the intruder."""
        before = [x for x in self.by_ip[ip] if x.time < start - 3 * HOUR and not self._odd(x) and x.what in ("request", "login_ok")]
        return len(before) >= 50 or len({x.user for x in before if x.what == "login_ok"}) >= 3

    def _daily(self, e: Event) -> bool:
        """The same login at the same time on other days: a job that runs every night."""
        clock = lambda t: t.hour * 60 + t.minute          # noqa: E731
        return any(s.ip == e.ip and s.host == e.host and s.time.date() != e.time.date() and abs(clock(s.time) - clock(e.time)) <= 30 for s in self.usual_places.get(e.user.lower(), []))

    def _hour(self, t: datetime) -> int:
        return (t.astimezone(self.zone) if self.zone else t).hour

    # -- logins on Linux, Windows, VPN ------------------------------------------------------------------------------
    def _logins(self) -> None:
        ok, bad = defaultdict(list), defaultdict(list)
        for e in self.events:
            if e.what == "login_ok" and e.user:
                ok[e.user.lower()].append(e)
            elif e.what in ("login_fail", "too_many"):
                bad[e.ip].append(e)
        self.bad = bad
        self.usual_places = ok
        fails_of_user = defaultdict(list)
        for ip, es in bad.items():
            for e in es:
                if e.user:
                    fails_of_user[e.user.lower()].append(e)
        for user, logins in ok.items():
            seen: list[Event] = []
            strange: list[tuple[Event, list]] = []          # new places that alone are no alarm
            for e in logins:
                score, why, tries = self._weigh(e, user, seen, bad.get(e.ip, []), fails_of_user.get(user, []), logins)
                if score >= 2.5 and not any(s.ip == e.ip and i.entry and i.entry.time <= e.time <= i.end + DAY for i in self.entries for s in (e,) if e.ip in i.who and i.got != "watch"):
                    if (root := self._behind(e)) and root.ip:          # the story begins at the gate, not at the first machine inside
                        e = root
                    story = self._follow(e)
                    score += self._after_score(story)
                    if max((s.weight for s in story), default=0) >= 6:
                        why.append(("then_acted", {}))
                    # people travel: a hotel, perhaps some wrong passwords, and nothing serious afterwards. In the evening that is life; deep in the night, or from two places at once, somebody should ask
                    guest = {w[0] for w in why} <= {"new_place", "odd_hour", "guessed", "two_places"} and self._by_hand(e, user)
                    if score >= 4 and guest and (0 <= self._hour(e.time) < 5 or "two_places" in {w[0] for w in why} or tries >= 5 and len(seen) < 2):
                        self._entry(e, "watch", why, story)
                        continue
                    if score >= 4 and not guest:
                        hard = any(w[0] in ("guessed", "same_as_web", "many_tried") for w in why)
                        self._entry(e, "yes" if score >= (5.5 if hard else 6.5) else "maybe", why, story)
                        continue
                codes = {w[0] for w in why}
                if "new_place" in codes and not is_inside(e.ip) and self._days(logins, e.ip) < 3:
                    strange.append((e, why))
                if tries >= 3 and any(s.ip == e.ip or _same_net(s.ip, e.ip) for s in logins if s is not e):
                    self._harmless("mistyped", e, n=tries)
                elif score >= 2.5 and "new_place" in codes:
                    self._harmless("new_place", e, ip=e.ip)
                elif "odd_hour" in codes and any(s.ip == e.ip for s in seen) and (self._hour(e.time) >= 22 or self._hour(e.time) < 5):
                    self._harmless("late", e, hour=self._hour(e.time))
                seen.append(e)
            for i in [i for i in self.entries if i.kind == "stolen_account" and i.entry and str(i.entry.params.get("user", "")).lower() == user]:          # this account is in other hands: its earlier visits from strange places are looked at again
                for e, why in strange:
                    if timedelta() < i.entry.time - e.time < 4 * DAY and e.ip not in i.who:
                        story = [s for s in self._follow(e, days=1) if s.time < i.entry.time]
                        while_here = i.entry.time - e.time < DAY and any(is_inside(self._place(s)) and abs(s.time - e.time) < 3 * HOUR for s in logins)          # the owner sat in the office at that time
                        if max((s.weight for s in story), default=0) >= (3 if while_here else 6):
                            self._entry(e, i.got, [*why, ("then_acted", {})], story)

    def _by_hand(self, e: Event, user: str) -> bool:
        """Wrong passwords for one's own name at the pace of a person who types."""
        before = [f for f in self.bad.get(e.ip, []) if timedelta() <= e.time - f.time < DAY and (f.user.lower() == user or not self._relay(e.ip))]
        gaps = sorted((b.time - a.time).total_seconds() for a, b in zip(before, before[1:]))
        return len(before) < 15 and all(f.user.lower() in ("", user) for f in before) and (not gaps or gaps[len(gaps) // 2] >= 8)

    def _harmless(self, code: str, e: Event, **p) -> None:
        if len(self.calm) < 200 and not any(c["code"] == code and c["params"]["user"] == e.user and e.time - c["time"] < DAY / 2 for c in self.calm):
            self.calm.append({"code": code, "time": e.time, "file": e.file, "line": e.line, "params": {"user": e.user, **p}})

    def _weigh(self, e: Event, user: str, seen: list[Event], fails: list[Event], fails_user: list[Event], logins: list[Event]) -> tuple[float, list, int]:
        score, why = 0., []
        usual = [s for s in seen if s.time < e.time - HOUR]
        here, relay, first = self._place(e), self._relay(e.ip), not usual
        if len(usual) < 2 and here and not is_inside(here) and not 5 <= self._hour(e.time) < 22 and self._days(logins, here) < 2:          # the log may begin with the break-in: then the days after it show what is usual
            usual += [s for s in logins if s.time > e.time + 3 * HOUR and self._place(s) != here]
        before = [f for f in fails if e.time - DAY <= f.time <= e.time and (not relay or f.user.lower() == user and e.time - f.time < HOUR)]
        tries, users = sum(f.data.get("times", 1) for f in before), {f.user.lower() for f in before if f.user}
        if before and len(users) <= 1 and any(before[-1].time <= r.time <= e.time and r.user.lower() != user for r in self.resets[user]):
            before, tries = [], 0          # forgotten: a colleague gave out a new password
        if is_inside(e.ip) and len(users) == 1 and len(before) >= 3 and {x.user.lower() for x in self.by_ip[e.ip] if x.user} == {user}:
            gaps = sorted((b.time - a.time).total_seconds() for a, b in zip(before, before[1:]))
            if gaps[len(gaps) // 2] >= 300:
                before, tries = [], 0          # a copier or a tablet that still has the old password asks again and again
        own = len(users) <= 1 and any(self._place(s) == here for s in usual)          # somebody who mistypes at the usual place
        if (tries >= 8 or tries >= 5 and len(users) >= 3) and not (own and tries < 40):
            score += 5
            why.append(("guessed", {"n": tries, "users": len(users)}))
        spread = {f.ip for f in fails_user if e.time - 2 * DAY <= f.time <= e.time and f.ip != e.ip}
        if len(spread) >= 5 and not any(s.ip == e.ip for s in seen) and not is_inside(e.ip):
            score += 2.5 if tries else 1
            why.append(("many_tried", {"n": len(spread)}))
        near = [h for h in self.hits.get(e.ip, []) if abs(h[0].time - e.time) < DAY and (h[1].severity in ("high", "critical") or h[1].category in ("scanner", "probe") and h[1].id != "PROBE-002")]
        if near and not self.shared(e.ip, near[0][0].time):
            score += 4 if len(near) >= 3 or any(h[1].severity in ("high", "critical") for h in near) else 2
            why.append(("same_as_web", {"n": len(near)}))
        outside = not is_inside(here) and bool(here)
        if e.ip and len(usual) >= 2 and not (relay and is_inside(e.ip)) and not any(self._place(s) == here or _same_net(s.ip, e.ip) and here == e.ip for s in usual):
            score += 1 if not outside and not any(is_inside(s.ip) for s in usual) or len(usual) < 5 else 2
            why.append(("new_place", {"n": len({s.ip for s in usual})}))
        hours = {self._hour(s.time) for s in usual}
        h = self._hour(e.time)
        night = h >= 22 or h < 5
        if len(usual) >= 3 and all(min((h - x) % 24, (x - h) % 24) > 2 for x in hours) or first and night and outside:
            score += 1.5 if night else .5
            why.append(("odd_hour", {"hour": h}))
        elif night:
            score += .5
        if outside and _TESTISH.match(user):
            score += 1
            why.append(("test_account", {"user": e.user}))
        if outside and e.kind == "vpn" and (other := self._other_name(e, user)):
            score += 1.5
            why.append(("other_account", {"user": e.user, "as": other}))
        others = [s for s in logins if s.ip and self._place(s) != here and abs(s.time - e.time) < HOUR and not is_inside(s.ip)]
        if outside and others:
            score += 1
            why.append(("two_places", {"ip": others[0].ip}))
        if 1 <= tries < 8 and outside and not any(s.ip == e.ip for s in seen):
            score += .5
        return score, why, tries

    @staticmethod
    def _after_score(story: list[Step]) -> float:
        top = max((s.weight for s in story), default=0)
        return 3. if top >= 8 else 1.5 if top >= 6 else 1. if top >= 5 else 0.

    # -- what an intruder did afterwards ----------------------------------------------------------------------------
    def _follow(self, e: Event, ips: set[str] | None = None, users: set[tuple] | None = None, days: int = 7, servers: set[str] = frozenset()) -> list[Step]:
        """Follows an intruder through all files: by address, by the address that the VPN gave, by the number of the session, by accounts that were made."""
        start, late = e.time, timedelta(minutes=10)          # clocks of two machines rarely agree
        ips = {ip: (start, start + days * DAY) for ip in (ips or {e.ip}) if ip}
        homes = {s.ip for s in self.usual_places.get(e.user.lower(), []) if s.time < start} if e.kind != "web" and e.user else None
        mixed = {ip for ip in ips if self.shared(ip, start) or is_inside(ip) and self._relay(ip)}
        rooms = self._visited(e) if e.kind == "vpn" else []
        named: dict[str, datetime] = {}          # who the web server says it is: the machine behind the gateway sees only the gateway's address
        sessions = {(e.host, e.data["session"])} if e.data.get("session") else set()
        reach = 3 * HOUR
        active: dict[tuple, datetime] = {}          # (host, user) on Linux -> until when what this user does counts as the intruder's
        if e.kind == "login" and e.user:
            active[e.host, e.user] = start + reach
        for u in users or ():
            active[u] = start + days * DAY
        daily = Counter((x.host, x.user, x.data.get("cmd")) for x in self.events if x.time < start and x.what in ("sudo", "cron", "process") and (x.host, x.user) in (users or ()))
        pids = {(e.host, e.data.get("pid"))} if e.kind == "login" else set()
        made: set[str] = set()
        packed: set[str] = set()          # files that the intruder's commands name
        planted: set[str] = set()          # programs behind the tasks and services the intruder left
        belongs: set[int] = set()
        out: list[Step] = []
        if e.data.get("tunnelip"):
            ips[e.data["tunnelip"]] = (start - late, start + DAY)
        for x in [x for x in self._between(start - late, start + days * DAY) if x is not e]:          # the addresses that the gateway gives later on
            if x.data.get("tunnelip") and x.ip in ips and x.what in ("login_ok", "tunnel") and x.time >= start:
                ips.setdefault(x.data["tunnelip"], (x.time - late, x.time + DAY))
        servers_seen = {e.host} if e.kind == "windows" else set()
        shell_at, off, root_at, acting, last = [], timedelta(), None, {e.user.lower()} if e.kind != "web" and e.user else set(), start
        for x in self._between(start - late, start + days * DAY):
            if x is e:
                continue
            mine = from_there = False
            if x.time < start and not (x.ip in ips and ips[x.ip][0] <= x.time):
                continue
            if x.ip and x.ip in ips and ips[x.ip][0] <= x.time <= ips[x.ip][1]:
                mine = x.ip not in mixed or id(x) in self.flags or x.kind == "web" and bool(deeds.commands(x.data["target"]))
            elif x.data.get("session") and (x.host, x.data["session"]) in sessions:
                mine = True
            elif x.kind == "login" and (x.host, x.user) in active and x.time <= active[x.host, x.user] and x.what not in ("login_ok", "login_fail", "cron", "probe"):
                mine = daily[x.host, x.user, x.data.get("cmd")] < 2          # what the web server did every hour before is its work
                if mine:
                    active[x.host, x.user] = max(active[x.host, x.user], x.time + reach)
            elif x.user and x.user.lower() in made:
                mine = True
            elif homes is not None and x.what == "login_ok" and x.ip and x.user.lower() == e.user.lower() and x.ip not in homes and (not homes or not is_inside(x.ip)):
                mine = True          # the same account again, from a place where its owner never was
            elif x.kind == "windows" and x.user.lower() in acting and x.ip and is_inside(x.ip) and x.ip not in (homes or ()) and x.time - last < 2 * HOUR and x.what in ("login_ok", "share"):
                mine = True          # on from the first machine to the next, under the same name
            elif x.kind == "windows" and x.host in servers and (id(x) in self.by_server or x.what in ("process", "user_added", "group_added", "task_created", "service_installed", "password_reset") and x.user.lower() in self.server_users[x.host] and shell_at and timedelta() <= x.time - shell_at[-1] <= timedelta(seconds=5)):
                mine = True
                if id(x) in self.by_server:
                    shell_at.append(x.time)
            elif x.kind == "login" and x.what in ("user_added", "group_added", "password_changed", "user_changed") and any(h == x.host and x.time <= t for (h, _), t in active.items()) and out and (any(s.code in ("sudo", "su", "cmd") for s in out[-12:]) and x.time - out[-1].time < timedelta(seconds=90) or root_at and x.time - root_at < timedelta(minutes=30)):
                mine = True
            elif x.kind == "windows" and not x.user and x.host in servers_seen and x.what in ("service_installed", "log_cleared", "defender_off", "malware") and x.time - last < HOUR / 2:
                mine = True          # Windows names nobody here; the intruder is at work on this machine
            elif x.kind == "windows" and x.what == "login_ok" and is_inside(x.ip) and (x.ip in mixed and x.user.lower() in acting and x.time - last < 2 * HOUR or timedelta() <= x.time - named.get(x.user.lower(), x.time - DAY) < HOUR):
                mine = from_there = True          # the same person through a gateway that everybody uses
            elif x.kind == "windows" and any(h == x.host.lower() and a <= x.time <= b for h, a, b in rooms) and x.what in ("log_cleared", "defender_off", "user_added", "group_added", "service_installed", "task_created", "password_reset"):
                mine = True
            elif x.kind == "windows" and x.what in ("login_ok", "login_fail") and x.ip and not self._daily(x) and (any(x.ip in self.machines.get(h.lower(), ()) and x.time <= t for (h, _), t in active.items()) or any(x.ip in self.machines.get(h, ()) and a <= x.time <= b for h, a, b in rooms)):
                mine = from_there = True          # from the Linux machine on which the intruder is at work, on to a Windows machine
            elif x.kind == "web" and x.data["status"] in (200, 206) and (name := web.path_of(x.data["target"]).split("/")[-1].lower()) in packed:
                mine = True          # what was packed is fetched, perhaps from another address
            elif x.what == "process" and planted and any(c in (x.data.get("cmd", "") + " " + x.data.get("file", "")).lower() for c in planted):
                mine = True
            elif x.what == "traffic" and not x.data.get("denied") and _sent(x) > 200_000_000:          # much data left while the intruder was on that machine
                near = [s for s in out if s.weight >= 3 and abs((s.end or s.time) - x.time) < 2 * HOUR]
                name = x.data.get("srcname", "").split(".")[0].lower() or next((h for h, own in self.machines.items() if x.data.get("srcip") in own), "")
                mine = any(name and name == str(s.params.get("host", "")).lower() for s in near) or not name and bool(near)
            if not mine:
                continue
            belongs.add(id(x))
            last = max(last, x.time)
            if x.kind == "web" and x.user:
                named[x.user.split("\\")[-1].lower()] = x.time
            if x.kind == "windows":
                servers_seen.add(x.host)
            if x.what in ("login_ok", "user_added") and x.kind == "windows":
                acting.add((x.data.get("name") if x.what == "user_added" else x.user or "").lower())
            if x.time < start:
                off = max(off, start - x.time)
            if x.what == "login_ok":
                if x.data.get("session"):
                    sessions.add((x.host, x.data["session"]))
                if x.kind == "login":
                    active[x.host, x.user] = x.time + reach
                    pids.add((x.host, x.data.get("pid")))
                if x.ip and x.ip not in ips and not from_there:          # the machine itself goes on with its own work beside the intruder's
                    ips[x.ip] = (x.time, x.time + DAY)
            if x.data.get("tunnelip") and x.what in ("login_ok", "tunnel"):
                ips[x.data["tunnelip"]] = (x.time, x.time + DAY)
            if x.kind == "login" and x.what == "su" and x.data.get("as"):
                active[x.host, x.data["as"]] = x.time + reach
            if x.kind == "login" and x.what == "session_close" and (x.host, x.data.get("pid")) in pids and (x.host, x.user) in active:
                active[x.host, x.user] = x.time + timedelta(minutes=1)
            if x.kind == "vpn" and x.what == "logout" and x.data.get("tunnelip") in ips:
                ips[x.data["tunnelip"]] = (ips[x.data["tunnelip"]][0], x.time)
            if x.what in ("user_added", "user_enabled", "password_reset") and x.data.get("name"):          # new, or taken over
                made.add(x.data["name"].lower())
            if x.kind == "web" and x.ip not in ips:
                ips[x.ip] = (x.time, x.time + DAY)
            if x.what in ("task_created", "service_installed") and (program := re.search(r"[\w-]{3,}\.(?:exe|cmd|bat|ps1|vbs|dll)\b", x.data.get("cmd", ""), re.I)) and program[0].lower() not in ("cmd.exe", "powershell.exe", "wscript.exe", "cscript.exe", "rundll32.exe", "mshta.exe"):
                planted.add(program[0].lower())
            step = self.step(x)
            if not step and x.what == "process" and planted and mine:
                step = Step(x.time, "cmd", x.file, x.line, {"deed": "run_script", "cmd": x.data.get("cmd", ""), "user": x.user, "host": x.host, "how": x.what}, 4)
            if step:
                if step.code == "cmd":
                    packed |= {f.lower() for f in re.findall(r"[\w-]{3,}\.(?:zip|7z|rar|tar|tgz|gz|bz2|sql|bak|csv|dmp)\b", step.params["cmd"])}
                out.append(step)
                if x.kind == "login" and (step.code == "su" and x.data.get("as") == "root" or step.params.get("deed") == "become_root" and not step.params.get("failed") or step.code in ("user_added", "group_added") and root_at):
                    root_at = x.time          # a root shell is open; what follows on this machine without a name is most likely done in it
        self._off = off if off > timedelta(seconds=20) else None
        self._ips, self._belongs = list(ips), belongs          # the caller decides whether this is an intruder
        self._made = sorted(made)
        return _fold(out)

    def step(self, x: Event) -> Step | None:
        """An event as a line of the story."""
        d, code, p, w = x.data, x.what, {}, 0
        if x.kind == "web":
            cmds = deeds.commands(d["target"])
            path = web.path_of(d["target"])
            if cmds:
                deed = deeds.meaning(cmds[0])
                return Step(x.time, "cmd", x.file, x.line, {"deed": deed, "cmd": cmds[0], "path": path, "status": d["status"]}, deeds.WEIGHT.get(deed, 2) if d["status"] < 400 else 1)
            found = self.flags.get(id(x))
            if found:
                r = max(found, key=lambda f: ("low", "medium", "high", "critical").index(f[0].severity))
                return Step(x.time, "attack", x.file, x.line, {"rule": r[0].id, "cat": r[0].category, "text": r[1][:160], "status": d["status"], "path": path, "size": d["size"]}, 2)
            if _PACKED.search(path) and d["status"] in (200, 206) and d["method"] == "GET" and not 0 <= d["size"] <= 1000 and not self.site(x).same_for_all(d["size"]):
                return Step(x.time, "download", x.file, x.line, {"path": path, "status": d["status"], "size": d["size"]}, 7)
            if d["method"] in ("POST", "PUT", "DELETE") and d["status"] < 400:
                return Step(x.time, "web_login" if _LOGIN_PATH.search(path) else "web_post", x.file, x.line, {"path": path, "status": d["status"], "size": d["size"]}, 1)
            return Step(x.time, "request", x.file, x.line, {"method": d["method"], "path": path, "status": d["status"], "size": d["size"]}, 0)
        user = x.user
        if code in ("login_ok", "login_fail", "logout", "session_close", "session_open"):
            p, w = {"user": user, "ip": x.ip, "host": x.host, "type": d.get("type", ""), "tunnel": d.get("tunnelip", "")}, 3 if code == "login_ok" else 0
            if code in ("session_open", "session_close"):
                if x.kind == "login":
                    return None
                code = "login_ok" if code == "session_open" else "logout"          # remote desktop, back to a session that was already there
            if code == "logout" and x.kind == "vpn" and _sent(x) > 50_000_000:
                code, p["bytes"], w = "logout_bytes", _sent(x), 6 if _sent(x) > 500_000_000 else 3
        elif code in ("sudo", "process", "script", "cron", "sudo_fail"):
            cmd = d.get("cmd", "")
            if not cmd:
                return None
            hidden = deeds.decode_powershell(cmd)
            deed = deeds.meaning(hidden or cmd)
            if code == "process" and deed in ("other", "run_script", "processes", "list_files") and not _ODD_PLACE.search(cmd):
                return None
            code, p, w = "cmd", {"deed": deed, "cmd": hidden or cmd, "user": user, "host": x.host, "as": d.get("as", ""), "how": code, "failed": code == "sudo_fail"}, deeds.WEIGHT.get(deed, 2)
        elif code in ("user_added", "group_added", "password_reset", "password_changed", "user_enabled", "user_deleted", "user_disabled", "user_changed"):
            admin = code == "group_added" and re.search(r"(?i)admin|sudo|wheel|root|管理者", d.get("group", ""))
            strong = code == "group_added" and re.search(r"(?i)remote desktop|backup operators", d.get("group", ""))
            p = {"user": user, "name": d.get("name", ""), "group": d.get("group", ""), "host": x.host}
            w = 8 if code == "user_added" or admin else 6 if strong or code in ("password_reset", "password_changed", "user_enabled") else 4 if code == "group_added" else 3
            if code == "group_added" and not admin:
                p["plain"] = 1
        elif code in ("service_installed", "task_created", "cron_edit"):
            p, w = {"user": user, "name": d.get("name", ""), "cmd": d.get("cmd", ""), "host": x.host}, 8 if code != "cron_edit" else 6
        elif code in ("log_cleared", "defender_off", "malware", "audit_changed"):
            p, w = {"user": user, "host": x.host, "name": d.get("name", "")}, 9 if code != "malware" else 8
        elif code == "share":
            p, w = {"user": user, "name": re.sub(r"^\\\\\*\\", "", d.get("share") or d.get("name", "")), "file": d.get("file", ""), "host": x.host}, 4
            if re.search(r"(?i)(?:^|\\)(?:ipc|print)\$$", p["name"]) or p["file"] == "\\":
                w = 1
            elif re.search(r"(?i)^(?:[a-z]|admin)\$$", p["name"]):          # a whole drive, over the share for administrators
                w = 5
        elif code == "su":
            p, w = {"user": user, "as": d.get("as", ""), "host": x.host}, 5
        elif code == "config_changed":
            p, w = {"user": user, "name": d.get("name", ""), "host": x.host}, 7
        elif code == "traffic":
            big = _sent(x)
            p, w = {"to": d.get("dstip", ""), "port": d.get("dstport", ""), "host": d.get("srcname") or d.get("srcip", ""), "bytes": big, "denied": d.get("denied", "")}, 8 if big > 200_000_000 and not d.get("denied") else 1
        elif code == "utm":
            p, w = {"text": (d.get("attack") or d.get("msg", ""))[:160]}, 2
        elif code == "login_as":
            p, w = {"user": user, "as": d.get("as", ""), "host": x.host}, 4
        elif code in ("su_fail", "too_many", "lockout"):
            p, w = {"user": user, "host": x.host, "ip": x.ip}, 1
        else:
            return None
        return Step(x.time, code, x.file, x.line, {k: v for k, v in p.items() if v not in ("", None, False)}, w, more=[d["also"]] if "also" in d else [])

    def _entry(self, e: Event, got: str, why: list, story: list[Step]) -> None:
        self.taken.add(id(e))
        self._follow(e)          # sets the addresses
        self.taken |= self._belongs
        ips = self._ips
        first = self.step(e)
        lead = []
        for f in self.bad.get(e.ip, []):
            if e.time - 2 * DAY <= f.time <= e.time:
                self.taken.add(id(f))
                lead.append(f)
        story = _calm(story)
        steps = ([Step(lead[0].time, "tries", lead[0].file, lead[0].line, {"n": sum(f.data.get("times", 1) for f in lead), "users": len({f.user for f in lead}), "ip": e.ip}, 2, len(lead), lead[-1].time)] if lead else []) + [first, *story]
        first.weight = max(first.weight, 7)
        kind = "password" if any(w[0] in ("guessed", "many_tried") for w in why) else "stolen_account"
        self.entries.append(self._incident(got, kind, ips, [e.user, *self._made], steps, why, first, len(lead) + 1 + sum(s.count for s in story)))

    def _incident(self, got, kind, ips, accounts, steps, why, entry, lines) -> Incident:
        steps.sort(key=lambda s: s.time)
        unknown = [("clock", {"min": max(1, round(self._off.total_seconds() / 60))})] if self._off else []
        self._off = None
        ips = list(dict.fromkeys(ip for ip in ips if ip))
        key = hashlib.sha1(f"{kind}|{ips[0] if ips else ''}|{steps[0].time.isoformat()}".encode()).hexdigest()[:12]
        agents = Counter(x.data["ua"] for ip in ips[:20] for x in self.by_ip.get(ip, [])[:3000] if x.kind == "web")
        return Incident(key, got, kind, ips, list(dict.fromkeys(a for a in accounts if a)), steps[0].time, max(s.end or s.time for s in steps), steps, why, unknown, entry, lines, len(ips),
                        sorted({s.params["host"] for s in steps if s.params.get("host")}), {}, [a for a, _ in agents.most_common(5) if a != "-"], [])

    # -- web ------------------------------------------------------------------------------------------------------------
    def _web(self) -> None:
        self.odd_scripts: dict[str, list[Event]] = {}
        self.weak: dict[str, list] = defaultdict(list)          # ip -> reasons that deserve a look although nothing got through
        shells: dict[str, list[Event]] = defaultdict(list)
        suspects = set(self.hits)
        for e in self.events:
            if e.kind == "web" and e.data["status"] < 400 and _SCRIPT.search(web.path_of(e.data["target"])):
                path, site = web.path_of(e.data["target"]), self.site(e)
                cmds = deeds.commands(e.data["target"])
                rare = len(site.visitors[path]) <= 3 and site.count[path] <= 500
                if rare and (cmds and e.data["status"] == 200 and not site.same_for_all(e.data["size"]) or _UPLOAD.search(path) and not site.same_for_all(e.data["size"]) and e.data["status"] == 200 and e.data["size"] != 0):
                    shells[path].append(e)
        for path, es in shells.items():
            cmds = [c for e in es for c in deeds.commands(e.data["target"])]
            shown = [e for e in es if "?" not in e.data["target"] and e.data["method"] == "GET" and re.match(r"https?://[^/]+/.", e.data["ref"] or "") and web.path_of(e.data["ref"]) != path]
            if not cmds and len(shown) == len(es):          # a page of the site shows it like a picture: these visitors are no intruders, but the file does not belong there
                self.odd_scripts[path] = es
                continue
            ips = list(dict.fromkeys(e.ip for e in es if e not in shown or cmds))
            why = [("remote_control", {"path": path, "n": len(cmds)})] if cmds else [("script_in_uploads", {"path": path, "n": len(es)})]
            up = self._upload_before(es[0], ips)
            if up:
                why.append(("uploaded", {"path": web.path_of(up.data["target"])}))
            self._web_entry("webshell", "yes" if cmds or len(es) >= 3 and up else "maybe", es[0], ips, why, up)
            suspects.update(ips)
        for path, es in self.odd_scripts.items():
            stem = re.sub(r"(?:-\d+x\d+)?\.\w+$", "", path)
            if not any(stem in str(s.params.get("path", "")) for i in self.entries for s in i.steps):
                self.entries.append(self._incident("watch", "webshell", [], [], [self.step(es[0])], [("script_in_uploads", {"path": path, "n": len(es)})], None, len(es)))
        for ip in sorted(suspects):
            self._web_actor(ip)
        self._web_logins()

    def _upload_before(self, e: Event, ips: list[str]) -> Event | None:
        for ip in ips:
            for x in reversed([x for x in self.by_ip[ip] if x.kind == "web" and e.time - DAY <= x.time <= e.time and x is not e]):
                if x.data["method"] in ("POST", "PUT") and x.data["status"] < 400 and web.path_of(x.data["target"]) != web.path_of(e.data["target"]):
                    return x
        return None

    def _web_actor(self, ip: str) -> None:
        """Did one of the attacks of this address work? The size of the answer, compared with what the page usually sends, tells more than the status."""
        got: list[tuple[str, Event, tuple]] = []
        by_path: dict[str, list] = defaultdict(list)
        for e, r, text in self.hits[ip]:
            by_path[web.path_of(e.data["target"])].append((e, r, text))
        for e, r, text in self.hits[ip]:
            d, path, site = e.data, web.path_of(e.data["target"]), self.site(e)
            if r.id in ("PROBE-001", "FILE-001") and d["method"] == "GET" and "?" not in d["target"] and d["status"] in (200, 206) and d["size"] != 0 and not site.same_for_all(d["size"]):
                normal = [v for v in site.visitors[path] if v != ip and not self.hits.get(v)]
                if len(normal) < 3:
                    got.append(("yes" if d["size"] > 0 else "maybe", e, ("file_fetched", {"path": path, "size": d["size"]})))
            elif r.category in ("traversal", "rce", "sqli", "ssrf") and r.id not in ("RCE-002", "SCAN-002") and d["status"] in (200, 206) and d["size"] > 0 and r.field != "ua":
                usual, others = site.usual(path), [x.data["size"] for x, _, _ in by_path[path] if x is not e and x.data["status"] == 200]
                if site.same_for_all(d["size"]) or any(_near(d["size"], u) for u in usual):
                    continue
                if len(others) >= 2 and sum(_near(d["size"], o) for o in others) >= .7 * len(others):
                    continue          # every attempt gets the same answer: an error page
                if usual and r.category == "sqli" and d["size"] < 1.3 * max(usual):
                    continue
                cmds = deeds.commands(d["target"])
                got.append(("maybe" if usual or others or cmds else "watch", e, ("other_answer", {"cat": r.category, "path": path, "size": d["size"], "usual": max(usual) if usual else 0})))
        misses = sum(1 for e in self.by_ip[ip] if e.kind == "web" and e.data["status"] in (403, 404))
        for e in self.by_ip[ip] if misses >= 3 and len(self.hits[ip]) >= 2 else ():          # after some guessing, a name that fits
            d = e.data
            if e.kind == "web" and d["status"] in (200, 206) and d["method"] == "GET" and not 0 <= d["size"] <= 1000 and _PACKED.search(path := web.path_of(d["target"])) and not self.site(e).same_for_all(d["size"]) and not any(g[1] is e for g in got):
                if len([v for v in self.site(e).visitors[path] if v != ip and not self.hits.get(v)]) < 3:
                    got.append(("yes", e, ("file_fetched", {"path": path, "size": d["size"]})))
        errors = [e for e, r, _ in self.hits[ip] if r.category in ("sqli", "rce", "traversal", "ssrf") and e.data["status"] >= 500]
        if errors:
            self.weak[ip].append(("server_error", {"n": len(errors), "path": web.path_of(errors[0].data["target"])}, errors[0]))
        blind = [e for e, r, _ in self.hits[ip] if r.id in ("RCE-002", "SCAN-002")]
        if blind:
            self.weak[ip].append(("log4shell", {"n": len(blind)}, blind[0]))
        strong = [g for g in got if g[0] in ("yes", "maybe")]
        if strong:
            level = "yes" if any(g[0] == "yes" for g in strong) else "maybe"
            first = next(g for g in strong if g[0] == level)
            why = []
            for g in strong:
                if g[2] not in why:
                    why.append(g[2])
            self._web_entry("exposed_file" if first[2][0] == "file_fetched" else "web_attack", level, first[1], [ip], why[:12], None, [g[1] for g in strong])
        elif got:
            self.weak[ip].append((got[0][2][0], got[0][2][1], got[0][1]))

    def _server_commands(self) -> None:
        """A web server or a database that starts a command line obeys somebody. The visitor whose requests came in the same seconds is the one."""
        shapes: dict[str, Counter] = defaultdict(Counter)
        found = [e for e in self.events if e.what == "process" and _SERVER_PROGRAM.search(e.data.get("parent", ""))]
        for e in found:
            shapes[e.host][_shape(e)] += 1
        # some sites start a program of their own for every picture; what is asked for only a few times, or is a known deed, is something else
        odd = [e for e in found if _SHELL.search(e.data.get("file", "") + " " + e.data.get("cmd", "")) and not _OWN_GUARD.search(e.data.get("cmd", "")) and (shapes[e.host][_shape(e)] <= 3 or deeds.meaning(e.data.get("cmd", "")) not in ("other", "run_script") and shapes[e.host][_shape(e)] < 30)]
        for e in odd:
            self.server_users[e.host].add(e.user.lower())
        for host in dict.fromkeys(e.host for e in odd):
            mine = [e for e in odd if e.host == host]
            self.by_server |= {id(e) for e in mine}
            match: dict[tuple, list[tuple[Event, Event]]] = defaultdict(list)          # by visitor and page: a loud scanner is there at every second too, but never twice on the same page
            for c in mine:
                near: dict[tuple, Event] = {}
                for w in self._between(c.time - timedelta(seconds=3), c.time + timedelta(minutes=10)):          # some servers write the line when the answer is sent
                    if w.kind == "web" and w.time - timedelta(seconds=w.data.get("took", 0) + 2) <= c.time and w.data["status"] < 400:
                        near.setdefault((w.ip, web.path_of(w.data["target"])), w)
                for who, w in near.items():
                    match[who].append((c, w))
            best = max(match, key=lambda who: (len(match[who]), -self.requests[who[0]]), default=None)
            sure = best and len(match[best]) >= max(2, .5 * len(mine)) and len(match[best]) >= 2 * max((len(v) for who, v in match.items() if who[0] != best[0]), default=0)
            why = [("server_commands", {"n": len(mine), "host": host})]
            if sure:
                why.append(("same_seconds", {"n": len(match[best]), "ip": best[0]}))
                self._web_entry("webshell", "yes", match[best][0][1], [best[0]], why, None, [match[best][0][1]], {host})
            else:
                first = mine[0]
                story = self._follow(first, set(), None, servers={host})
                self.taken |= self._belongs
                step = self.step(first) or Step(first.time, "cmd", first.file, first.line, {"deed": "other", "cmd": first.data.get("cmd", ""), "user": first.user, "host": host}, 7)
                step.weight = max(step.weight, 7)
                self.taken.add(id(first))
                self.entries.append(self._incident("yes" if len(mine) >= 3 else "maybe", "webshell", [], self._made, [step, *story], why, step, len(story) + 1))

    def _web_entry(self, kind: str, got: str, e: Event, ips: list[str], why: list, up: Event | None, proofs: list[Event] = (), servers: set[str] = frozenset()) -> None:
        ips = list(dict.fromkeys(ips))
        users = {(h, u) for h, u in {(x.host, x.user) for x in self.events if x.kind == "login" and x.what in ("su", "sudo", "cmd") and _WEB_USER.match(x.user)}} if kind == "webshell" else set()
        start = up or e
        story = _calm(self._follow(start, set(ips), users, servers=servers))
        self.taken |= self._belongs
        ips = list(dict.fromkeys([*ips, *self._ips]))
        before = sorted((x for ip in ips for x in self._chain(ip, start.time)), key=lambda x: (x.time, x.file, x.line))
        for x in before:
            self.taken.add(id(x))
        self.taken.add(id(start))
        lead, looks = [], before
        if any(self.shared(ip, looks[0].time if looks else start.time) for ip in ips):
            why.append(("shared_address", {}))
        if looks:
            cats = Counter(r.category for x in looks for r, _ in self.flags.get(id(x), []))
            lead.append(Step(looks[0].time, "looked_for_holes", looks[0].file, looks[0].line, {"n": len(before), "cats": [c for c, _ in cats.most_common(4)]}, 2, len(before), looks[-1].time))
        if up:
            lead.append(Step(up.time, "upload", up.file, up.line, {"method": up.data["method"], "path": web.path_of(up.data["target"]), "status": up.data["status"]}, 6))
        else:
            lead.append(self.step(start))
        marked = {(x.file, x.line) for x in proofs}
        for s in [*lead, *story]:
            if (s.file, s.line) in marked and s.code != "browsed":
                s.weight = max(s.weight, 7)
                s.params["proof"] = 1
                if kind == "exposed_file" and s.code == "attack":          # it is no longer a search: the file was handed out
                    s.code = "download"
        entry = next((s for s in [*lead, *story] if s.file == e.file and s.line == e.line), lead[-1]) if not up or e.time - up.time > timedelta(minutes=10) else lead[-1]
        entry.weight = max(entry.weight, 7)
        if servers and entry.code in ("request", "web_post", "web_login"):
            entry.code = "order"
        accounts = [s.params["user"] for s in story if s.code in ("login_ok", "su") and s.params.get("user")]
        self.entries.append(self._incident(got, kind, ips, [*accounts, *self._made], [*lead, *story], why, entry, len(before) + len(story) + 1))

    def _web_logins(self) -> None:
        """Guessing at a web login. What the page answers most of the time is the refusal, whatever its status says; another answer afterwards is the success."""
        groups: dict[tuple, list[Event]] = defaultdict(list)
        for e in self.events:
            if e.kind == "web" and e.data["method"] == "POST" and _LOGIN_PATH.search(web.path_of(e.data["target"])):
                groups[e.ip, web.path_of(e.data["target"])].append(e)
        self.web_guess: dict[str, list[Event]] = {}
        about = lambda x: (x.data["status"], round(x.data["size"], -2) if x.data["size"] > 0 else 0)          # noqa: E731
        few: dict[str, Counter] = defaultdict(Counter)
        for (_ip, path), es in groups.items():
            if len(es) < 6:
                few[path][about(es[-1])] += 1          # how it ends for ordinary people: they are in
        nets: dict[tuple, dict[str, list[Event]]] = defaultdict(dict)          # a few tries from each of many neighbours: together they are a guesser too
        for (ip, path), es in groups.items():
            if ip.count(".") == 3 and not is_inside(ip) and all(x.data["status"] not in (302, 303) for x in es) and Counter(map(about, es)).most_common(1)[0][1] >= .9 * len(es):
                nets[ip.rsplit(".", 1)[0], path][ip] = es
        for who in nets.values():
            if len(who) >= 4 and sum(map(len, who.values())) >= 30:
                self.web_guess |= who
        for (ip, path), es in groups.items():
            burst, at = max(((sum(1 for x in es[i:i + 400] if x.time - es[i].time <= HOUR), -i) for i in range(0, len(es), 5)), default=(0, 0))
            if burst < 10:
                continue
            begin = es[-at].time
            normal = sum(1 for x in self.by_ip[ip] if begin <= x.time <= begin + HOUR and x.kind == "web" and not self._odd(x) and web.path_of(x.data["target"]) != path)
            if normal >= 2 * burst or len(es) < 30 and any(x.kind == "web" and x.data["status"] < 400 and _RESET.search(web.path_of(x.data["target"])) and es[0].time <= x.time <= es[-1].time for x in self.by_ip[ip]):
                continue          # people who log in go on to read something: many of them behind one address, no machine that guesses. And who asks for a new password has forgotten the old one
            mostly = Counter(about(x) for x in es).most_common(1)[0][0]
            if sum(few[path].values()) >= 5 and few[path].most_common(1)[0][0] == mostly and mostly[0] in (302, 303):
                continue          # an office behind one address: most of these logins succeed
            self.web_guess[ip] = es
            usual, n = Counter((x.data["status"], round(x.data["size"], -1) if x.data["size"] > 0 else 0) for x in es).most_common(1)[0]
            if n < .5 * len(es) and len(es) < 30:
                continue
            for i, x in enumerate(es):
                d = x.data
                different = d["status"] < 400 and (d["status"] // 100 != usual[0] // 100 or usual[0] >= 400 or d["status"] == usual[0] and usual[1] and d["size"] > 0 and not _near(d["size"], usual[1], .1, 40))
                if different and i >= 5:
                    if not any(ip in k.who for k in self.entries):
                        self._web_entry("password", "yes" if d["status"] in (302, 303) or usual[0] >= 400 else "maybe", x, [ip], [("web_guessed", {"n": i, "path": path, "usual": usual[0], "now": d["status"]})], None, [x])
                    break

    # -- strange things on a machine that belong to no known intruder -------------------------------------------------------
    def _inside(self) -> None:
        loose = [e for e in self.events if id(e) not in self.taken and e.what in ("log_cleared", "defender_off", "malware", "user_added", "group_added", "service_installed", "task_created", "sudo", "su", "process", "script", "cron_edit", "audit_changed")]
        groups: list[list[Step]] = []
        for e in loose:
            s = self.step(e)
            if not s:
                continue
            strange = e.what in ("log_cleared", "defender_off", "malware") or s.code == "cmd" and s.weight >= 8 and s.params["deed"] not in ("new_user", "new_admin", "password_set") or _WEB_USER.match(e.user or "") and s.code in ("su", "cmd") and s.weight >= 4 or e.what in ("service_installed", "task_created") and _ODD_PLACE.search(s.params.get("cmd", "")) and not _OWN_GUARD.search(s.params.get("cmd", ""))
            if e.what in ("user_added", "group_added") and s.weight >= 8:
                h = self._hour(e.time)
                strange = h >= 21 or h < 6
            if not strange:
                continue
            if groups and s.time - groups[-1][-1].time < 6 * HOUR:
                groups[-1].append(s)
            else:
                groups.append([s])
            self.taken.add(id(e))
        for g in groups:
            top = max(s.weight for s in g)
            # new accounts, tasks and services are the daily work of whoever looks after the machines, also late in the evening; hiding traces is not
            many = len({s.code + s.params.get("deed", "") for s in g if s.weight >= 8 and s.code not in ("user_added", "group_added", "service_installed", "task_created")})
            work = all(s.time.weekday() < 5 and 8 <= self._hour(s.time) < 18 for s in g)
            got = "maybe" if many >= 2 or not work and any(s.code in ("log_cleared", "defender_off") for s in g) else "watch"
            self.entries.append(self._incident(got, "inside", [], [s.params.get("user", "") for s in g] + [s.params.get("name", "") for s in g if s.code == "user_added"], _fold(g), [("strange_deeds", {"n": len(g)})], max(g, key=lambda s: s.weight), len(g)))
            del top

    # -- everything that did not get through, by kind ----------------------------------------------------------------------
    def _noise(self) -> None:
        groups: dict[str, dict[str, list[Event]]] = defaultdict(lambda: defaultdict(list))
        done = {ip for i in self.entries for ip in i.who if i.got in ("yes", "maybe")}
        for ip, found in self.hits.items():
            if ip in done:
                self.for_ai[ip] += [e for e in {id(e): e for e, r, _ in found if r.category == "ai"}.values()]
                continue
            cats = Counter(r.category for _, r, _ in found)
            if not (len(found) >= 3 or set(cats) & {"sqli", "rce", "traversal", "ssrf", "ai"} or any(r.severity in ("high", "critical") for _, r, _ in found) or cats):
                continue
            cat = "ai_text" if "ai" in cats else "web_attack" if set(cats) & {"sqli", "rce", "traversal", "ssrf", "xss"} else "probe"
            groups[cat][ip] = list({id(e): e for e, _, _ in found}.values())
        for ip, es in ((ip, es) for ip, es in self.for_ai.items() if es):          # an alarm of its own, also beside an incident with the same address
            groups["ai_text"][ip] = [*groups["ai_text"].get(ip, []), *es]
        for ip, es in self.by_ip.items():
            if ip in done:
                continue
            miss = [e for e in es if e.kind == "web" and e.data["status"] in (404, 403)]
            if ip not in self.hits and len(miss) >= 15 and _burst(miss, 120, 15):
                groups["probe"][ip] = miss
            if ip in getattr(self, "web_guess", {}):
                groups["web_guess"][ip] = self.web_guess[ip]
            seen = [e for e in es if e.what == "utm"]
            if seen:
                groups["firewall"][ip] = seen
        for ip, es in self.bad.items():
            if ip in done or not ip:
                continue
            for kind in {e.kind for e in es}:
                self._guesses(ip, [e for e in es if e.kind == kind], groups)
        for kind, who in groups.items():
            self._group(kind, who)

    def _guesses(self, ip: str, es: list[Event], groups: dict) -> None:
        n, users = sum(e.data.get("times", 1) for e in es), {e.user for e in es if e.user}
        fine = [e for e in self.by_ip[ip] if e.what == "login_ok"]
        if n >= 10 and not (fine and n < 5 * len(fine)) or len(users) >= 4 or n >= 3 and not fine and not is_inside(ip) and _TESTISH.match(next(iter(users), "")):
            groups[{"login": "ssh_guess", "windows": "windows_guess", "vpn": "vpn_guess"}[es[0].kind]][ip] = es

    def _group(self, kind: str, who: dict[str, list[Event]]) -> None:
        ranked = sorted(who, key=lambda ip: -len(who[ip]))
        all_ = sorted((e for es in who.values() for e in es), key=lambda e: e.time)
        steps = [Step(who[ip][0].time, "tries" if kind.endswith("guess") else "looked_for_holes", who[ip][0].file, who[ip][0].line,
                      {"ip": ip, "n": sum(e.data.get("times", 1) for e in who[ip]), **({"users": len({e.user for e in who[ip]})} if kind.endswith("guess") else {"cats": [c for c, _ in Counter(r.category for _, r, _ in self.hits.get(ip, [])).most_common(3)] or (["ai"] if kind == "ai_text" else [])})}, 1, len(who[ip]), who[ip][-1].time) for ip in ranked[:12]]
        weak = [w for ip in ranked for w in self.weak.get(ip, [])] if not kind.endswith("guess") else []
        why, got = [("nothing_through", {})], "no"
        if kind == "firewall" and (let := [e for e in all_ if not e.data.get("denied")]):
            got, why = "watch", [("firewall_let", {"n": len(let)})]
        real = [w for w in weak if w[0] in ("server_error", "other_answer")]
        if real:
            got, why = "watch", [(w[0], w[1]) for w in real[:5]]
            steps += [s for s in (self.step(w[2]) for w in real[:5]) if s]
        inc = self._incident(got, kind, ranked, [], steps, why, None, len(all_))
        inc.start, inc.end, inc.addresses = all_[0].time, all_[-1].time, sum(map(bool, ranked))
        inc.who = [ip for ip in ranked if ip][:200]
        if any(w[0] == "log4shell" for w in weak):
            inc.unknown.append(("log4shell", {"n": sum(w[1]["n"] for w in weak if w[0] == "log4shell")}))
        inc.kinds = dict(Counter(r.category for ip in ranked for _, r, _ in self.hits.get(ip, [])))
        if kind.endswith("guess"):
            inc.accounts = [u for u, _ in Counter(e.user for e in all_ if e.user).most_common(10)]
        self.incidents.append(inc)

    # -- one intruder, one incident ---------------------------------------------------------------------------------------------
    def _merge(self) -> None:
        """The same address, account or made account in two entries: one story."""
        out: list[Incident] = []
        for i in sorted(self.entries, key=lambda i: i.start):
            for o in out:
                named = _named(i) & set(o.who) or _named(o) & set(i.who)          # one intruder's commands name the address of the other
                same = named or set(i.who) & set(o.who) or i.accounts[:1] and i.accounts[0] in o.accounts and i.kind != "inside" and abs(i.start - o.start) < 3 * DAY and i.got != "watch"
                if same or i.kind == "inside" and o.got in ("yes", "maybe") and set(i.hosts) & set(o.hosts) and (o.start <= i.start <= o.end + 6 * HOUR or o.start <= i.start <= o.end + 3 * DAY and set(i.accounts) & (set(o.accounts) | {u for h in o.hosts for u in self.server_users[h]})):
                    seen = {(s.file, s.line, s.time, s.code) for s in o.steps}
                    o.steps = sorted([*o.steps, *(s for s in i.steps if (s.file, s.line, s.time, s.code) not in seen)], key=lambda s: s.time)
                    o.who, o.accounts, o.hosts = (list(dict.fromkeys([*a, *b])) for a, b in ((o.who, i.who), (o.accounts, i.accounts), (o.hosts, i.hosts)))
                    o.reasons += [w for w in i.reasons if w not in o.reasons]
                    if i.entry and o.entry and i.entry.time < o.entry.time and i.got == "yes" and i.kind != "inside":
                        o.entry = i.entry
                    o.kind = min(o.kind, i.kind, key=("webshell", "password", "stolen_account", "web_attack", "exposed_file", "inside").index)          # the gravest names the story
                    o.unknown += [u for u in i.unknown if u[0] not in {x[0] for x in o.unknown}]
                    o.got = min(o.got, i.got, key=ORDER.get)
                    o.end, o.lines, o.addresses = max(o.end, i.end), o.lines + i.lines, len(o.who)
                    break
            else:
                out.append(i)
        self.entries = out


def _named(i: Incident) -> set[str]:
    return {ip for s in i.steps if s.code == "cmd" for ip in re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])", s.params.get("cmd", ""))}


def _calm(steps: list[Step]) -> list[Step]:
    """Ordinary page views of an intruder say little one by one: they are counted, not listed."""
    out, seen = [], None
    for s in steps:
        if s.code == "request" and not s.params.get("proof"):
            if seen is None:
                seen = Step(s.time, "browsed", s.file, s.line, {"n": 0, "bytes": 0}, 0, 0, s.time)
                out.append(seen)
            seen.params["n"] += s.count
            seen.params["bytes"] += s.params.get("bytes", max(0, s.params.get("size", 0)))
            seen.count, seen.end = seen.params["n"], s.end or s.time
        else:
            out.append(s)
    return out


def _once(events: list[Event]) -> list[Event]:
    """sshd writes up to three lines for one wrong password. One of them counts."""
    full, seen, out = {(e.file, e.data.get("pid")) for e in events if e.what == "login_fail" and e.kind == "login" and e.data.get("how")}, set(), []
    for e in events:
        if e.what == "login_fail" and e.kind == "login" and not e.data.get("how") and e.data.get("pid"):
            key = (e.file, e.data["pid"])
            if key in full or key in seen:
                continue
            seen.add(key)
        out.append(e)
    return out


def _shape(e: Event) -> str:
    """The programs in a command, without their arguments: "conv.exe -r 300 a.png" -> conv.exe, "conv.exe -r 1&whoami" -> conv.exe+whoami."""
    cmd = re.sub(r'(?i)^"?[^"]*?cmd(?:\.exe)?"?\s+/[cdsq]\s+', "", e.data.get("cmd", "") or e.data.get("file", ""))
    return "+".join(re.split(r"[\\/]", (p.strip().lstrip('"').split() or [""])[0].rstrip('"'))[-1].lower() for p in re.split(r"&&?|\|\|?|;", cmd))


def _sent(x: Event) -> int:
    return max((int(x.data[k]) for k in ("sentbyte", "rcvdbyte") if str(x.data.get(k, "")).isdigit()), default=0)


def _same_net(a: str, b: str) -> bool:
    return a.count(".") == 3 and b.count(".") == 3 and a.rsplit(".", 1)[0] == b.rsplit(".", 1)[0] and is_inside(a) == is_inside(b) and is_inside(a)


def _burst(es: list[Event], seconds: int, least: int) -> bool:
    q: deque = deque()
    for e in es:
        q.append(e)
        while (e.time - q[0].time).total_seconds() > seconds:
            q.popleft()
        if len({web.path_of(x.data["target"]) for x in q}) >= least:
            return True
    return False


def _fold(steps: list[Step]) -> list[Step]:
    """Many lines of the same kind in a row become one."""
    out: list[Step] = []
    for s in steps:
        last = out[-1] if out else None
        if last and s.code == last.code == "cmd" and s.time - last.time <= timedelta(seconds=2) and len(s.params["cmd"]) > 3 and re.search(r"(?i)cmd(?:\.exe)?\"?\s+/c|\bsh\s+-c", last.params["cmd"]) and s.params["cmd"] in last.params["cmd"]:
            last.params, last.weight = s.params, max(last.weight, s.weight)          # "cmd /c X" and X are one deed
            last.more.append(s.line)
            continue
        if last and s.code == last.code != "tries" and s.code in ("su", "group_added", "user_added", "login_ok") and s.time - last.time <= timedelta(seconds=2) and s.params == last.params:
            last.more.append(s.line)          # two lines for one deed
            continue
        alike = last and s.code == last.code and s.time - (last.end or last.time) < 30 * timedelta(minutes=1) and (
            s.code == "request" and not s.params.get("proof") or s.code == "web_post" and s.params["path"] == last.params["path"] or s.code == "su_fail" or s.code == "login_fail" and s.params.get("ip") == last.params.get("ip") or s.code == "attack" and s.params["cat"] == last.params["cat"] or s.code in ("traffic", "utm") and s.weight == last.weight and s.weight < 6
            or s.code == "share" and s.params.get("name") == last.params.get("name") or s.code in ("logout", "login_ok") and s.params == last.params)
        if alike:
            last.count += 1
            last.end = s.time
            if s.file == last.file and len(last.more) < 200:
                last.more.append(s.line)
            last.weight = max(last.weight, s.weight)
            if s.code == "share" and s.params.get("file") and len(last.params.setdefault("files", [last.params.get("file", "")])) < 40:
                last.params["files"].append(s.params["file"])
            if s.code == "request":
                last.params["bytes"] = last.params.get("bytes", max(0, last.params.get("size", 0))) + max(0, s.params.get("size", 0))
        else:
            out.append(s)
    return out
