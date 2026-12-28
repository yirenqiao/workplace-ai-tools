"""The practice shop: a small web shop that has ten holes on purpose. Runs as a process of its own, on this PC only.

What keeps it harmless
* It listens on 127.0.0.1 only, and answers nothing to anybody who does not hold the key of this start. No browser, no web page and no other
  program can use the holes, not even by accident.
* Its data is made up and lives in memory. The "files" are a table in this module: no path in a request ever reaches the real disk.
* Its database accepts reading only (an authorizer refuses everything else), and gives up on a query that takes too long.
* It ends together with the program that started it.

Every hole is a pair of functions, ``…_weak`` and ``…_fixed``. Repairing means: started again with the other one of the pair.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import ipaddress
import json
import os
import posixpath
import secrets
import sqlite3
import sys
import threading
import time
import traceback
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit

HOLES = ("sqli", "traversal", "leftover", "password", "access", "xss", "redirect", "error", "headers", "cookie")
NAME = "Wexcliffe Harbour Stores"
# Addresses that belong to nobody stand in for visitors from outside: customers from a net for documents (RFC 5737), attackers from the net for
# tests (RFC 2544). The samples of LogSentinel AI use the nets for documents too; an attacker of today must not be taken for one of those.
NOBODY = tuple(ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.18.0.0/15"))
FIRST_PASSWORD = "harbour2026"          # gitleaks:allow - the weak password that the lesson is about
ITEMS = [("Canvas tote bag", 18.0, 14), ("Oak coasters, set of 4", 9.5, 40), ("Stoneware mug", 12.0, 23), ("Linen napkin", 5.5, 65), ("Brass paperweight", 22.0, 8), ("Harbour postcards, pack of 5", 4.0, 120),
         ("Small glass bowl", 11.5, 31), ("Leather key ring", 8.5, 52), ("Cork trivet", 7.0, 27), ("Tea towel (waves)", 9.0, 44), ("Tea towel (lighthouse)", 9.0, 39), ("Hand brush", 6.5, 18)]
FAMILY, GIVEN = ("Sample", "Example", "Placeholder", "Testing", "Practice"), ("Alice", "Ben", "Chloe", "Daniel", "Ella", "Finlay", "Grace", "Harry")
ROOT = "/srv/shop/files/public"


def customers(marker: str) -> list[tuple]:
    """Nobody: names that say so, a mail domain and telephone numbers that are kept free for made-up people. The second one carries the marker that proves a hole."""
    out = [(n + 1, f"{g} {f}", f"user{n + 1:02d}@example.com", f"01632 960{n + 1:03d}") for n, (f, g) in enumerate((f, g) for g in GIVEN for f in FAMILY)]
    out[1] = (2, out[1][1], f"{marker}@example.com", out[1][3])
    return out


def database(marker: str) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.executescript("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, price REAL, stock INTEGER); CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, mail TEXT, tel TEXT);"
                     "CREATE TABLE orders (no INTEGER PRIMARY KEY, customer INTEGER, item TEXT, amount REAL, send_to TEXT);")
    db.executemany("INSERT INTO items (name, price, stock) VALUES (?,?,?)", ITEMS)
    people = customers(marker)
    db.executemany("INSERT INTO customers VALUES (?,?,?,?)", people)
    db.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", [(1000 + c[0], c[0], ITEMS[c[0] % len(ITEMS)][0], ITEMS[c[0] % len(ITEMS)][1], f"{c[1]}, {c[2]}") for c in people])
    db.commit()
    reading = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    db.set_authorizer(lambda what, *_: sqlite3.SQLITE_OK if what in reading else sqlite3.SQLITE_DENY)          # no writing, no other file, no extension
    return db


def disk(marker: str) -> dict[str, str]:
    """All files of the shop. Only this table is ever looked at."""
    return {f"{ROOT}/catalogue.txt": f"{NAME}: catalogue\n" + "\n".join(f"{n}  £{p:.2f}" for n, p, _ in ITEMS), f"{ROOT}/guide.txt": "Delivery and returns\nOrders arrive within 3 to 5 working days.\nDelivery is £3.95 anywhere in the UK.",
            f"{ROOT}/size.txt": "Size guide\nTote bag: 36 cm wide, 38 cm high, 12 cm deep", "/srv/shop/settings/shop.ini": f"[database]\nhost = db.example.internal\nuser = shop\npassword = {marker}\n\n[mail]\nserver = mail.example.internal\n" + "# Live settings. Do not pass on.\n" * 20,
            "/etc/passwd": "root:x:0:0:root:/root:/bin/bash\nshop:x:1000:1000:shop:/srv/shop:/usr/sbin/nologin\n"}


def dump(marker: str) -> str:
    return f"-- {NAME}: backup\nCREATE TABLE customers (id, name, mail, tel);\n" + "\n".join("INSERT INTO customers VALUES ({}, '{}', '{}', '{}');".format(*c) for c in customers(marker)) + "\n"


# ---------------------------------------------------------------- the pairs
def sqli_weak(db, word):
    return db.execute(f"SELECT name, price, stock FROM items WHERE name LIKE '%{word}%'").fetchall()


def sqli_fixed(db, word):
    return db.execute("SELECT name, price, stock FROM items WHERE name LIKE ?", (f"%{word}%",)).fetchall()


def traversal_weak(files, name):
    return files.get(posixpath.normpath(posixpath.join(ROOT, name)))


def traversal_fixed(files, name):
    if name not in ("catalogue.txt", "guide.txt", "size.txt"):
        return None
    return files.get(posixpath.join(ROOT, name))


def leftover_weak(path, left):
    return left.get(path)


def leftover_fixed(path, left):
    return None


def password_weak(shop, user, word):
    return shop.accounts.get(user) == word


def password_fixed(shop, user, word):
    if shop.failed[user] >= 5:
        raise TooMany
    good = shop.new_accounts.get(user) == word
    shop.failed[user] = 0 if good else shop.failed[user] + 1
    return good


def access_weak(db, no, customer):
    return db.execute("SELECT no, item, amount, send_to FROM orders WHERE no = ?", (no,)).fetchone()


def access_fixed(db, no, customer):
    return db.execute("SELECT no, item, amount, send_to FROM orders WHERE no = ? AND customer = ?", (no, customer)).fetchone()


def xss_weak(word):
    return f"<p>Sorry, we found no answers for “{word}”.</p>"


def xss_fixed(word):
    return f"<p>Sorry, we found no answers for “{html.escape(word)}”.</p>"


def redirect_weak(to):
    return to


def redirect_fixed(to):
    if not to.startswith("/") or to.startswith(("//", "/\\")):
        return "/"
    return to


def error_weak(exc):
    return 500, "<pre>" + html.escape("".join(traceback.format_exception(exc))) + f"\nPython/{sys.version.split()[0]} sqlite/{sqlite3.sqlite_version}</pre>"


def error_fixed(exc):
    return 400, "<p>Sorry, we could not find that item.</p>"


def headers_weak():
    return {}


def headers_fixed():
    return {
        "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
    }


def cookie_weak(value):
    return f"sid={value}; Path=/"


def cookie_fixed(value):
    return f"sid={value}; Path=/; HttpOnly; SameSite=Lax"


class TooMany(Exception):
    pass


class Shop:
    def __init__(self, marker: str, fixed: set[str]):
        self.marker, self.fixed = marker, fixed
        self.db, self.files = database(marker), disk(marker)
        self.left = {"/backup/shop.sql": dump(marker)}
        self.accounts = {"admin": FIRST_PASSWORD, "alice": "sea-and-wind-7"}
        self.new_accounts = {**self.accounts, "admin": secrets.token_urlsafe(16)}          # the first password is gone
        self.failed: Counter = Counter()
        self.sessions: dict[str, str] = {}
        self.lock, self.end = threading.Lock(), 0.0
        self.db.set_progress_handler(lambda: int(time.monotonic() > self.end), 10000)          # a query that is made to run for ever is given up

    @contextmanager
    def asking(self):
        with self.lock:
            self.end = time.monotonic() + 2
            yield

    def use(self, hole: str, *args):
        return globals()[f"{hole}_{'fixed' if hole in self.fixed else 'weak'}"](*args)


_STYLE = ("body{font-family:sans-serif;margin:0;color:#3b2f2a;background:#fbf7f0}header{background:#2f5d62;color:#fff;padding:14px 22px}header b{font-size:20px}nav a{color:#fff;margin-right:14px;font-size:14px;white-space:nowrap}main{padding:14px 22px;max-width:860px}h1{font-size:22px;margin:0 0 10px}"
          "table{border-collapse:collapse;width:100%;background:#fff}td,th{border:1px solid #ddd0bd;padding:6px 10px;text-align:left;font-size:14px}input{padding:7px;border:1px solid #b9a88f}button{padding:7px 14px;background:#2f5d62;color:#fff;border:0}pre{white-space:pre-wrap;font-size:12px}footer{padding:18px 22px;color:#8a7a68;font-size:12px}")


def page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="en-GB"><head><meta charset="utf-8"><title>{html.escape(title)} | {NAME}</title><style>{_STYLE}</style></head><body><header><b>{NAME}</b>'
            '<nav><a href="/">Home</a><a href="/items?word=">Shop</a><a href="/faq?word=">Help</a><a href="/download?file=catalogue.txt">Catalogue</a><a href="/news">News</a><a href="/blog/">Blog</a><a href="/login">Log in</a></nav></header>'
            f"<main><h1>{html.escape(title)}</h1>{body}</main><footer>This shop does not exist. Weak points were left in it on purpose, for practice.</footer></body></html>")


def table(rows) -> str:
    def cell(v) -> str:
        return f"£{v:,.2f}" if isinstance(v, float) else html.escape(str(v))
    return "<table><tr><th>Item</th><th>Price</th><th>In stock</th></tr>" + "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


def handler(shop: Shop, key: bytes, log: Path):
    writing = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", 20
        server_version, sys_version = "HarbourShop/1.0", ""

        def log_message(self, *_):
            pass

        # -- who may talk to it
        def _known(self) -> bool:
            return hmac.compare_digest(self.headers.get("X-Dojo-Key", "").encode("latin-1", "replace"), key.hex().encode())

        def _visitor(self) -> str:
            try:
                ip = ipaddress.ip_address(self.headers.get("X-Dojo-From", ""))
            except ValueError:
                return "127.0.0.1"
            return str(ip) if any(ip in n for n in NOBODY) else "127.0.0.1"

        def _write_log(self, status: int, size: int) -> None:
            def field(v: str) -> str:
                return "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "".join(f"\\x{b:02x}" for b in c.encode("utf-8", "replace")) for c in v[:4000]) or "-"
            line = f'{self._visitor()} - - [{datetime.now().astimezone():%d/%b/%Y:%H:%M:%S %z}] "{field(self.command)} {field(self.path)} {self.request_version}" {status} {size} "{field(self.headers.get("Referer", "-"))}" "{field(self.headers.get("User-Agent", "-"))}"\n'
            with writing, open(log, "ab") as f:
                f.write(line.encode("ascii"))

        def _reply(self, status: int, body: str | bytes, kind: str = "text/html; charset=utf-8", more: dict | None = None) -> None:
            raw = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            for k, v in {**shop.use("headers"), **(more or {})}.items():
                self.send_header(k, "".join(c for c in v if c not in "\r\n"))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)
            self._write_log(status, len(raw))

        def _refuse(self) -> None:
            self.close_connection = True
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()

        def _all(self) -> None:
            url = urlsplit(self.path)
            if url.path == "/__dojo":          # proves that this is the shop that was started, without giving the key away
                proof = hmac.new(key, self.headers.get("X-Dojo-Nonce", "").encode("latin-1", "replace"), hashlib.sha256).hexdigest().encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(proof)))
                self.end_headers()
                self.wfile.write(proof)
                return
            if not self._known():
                self._refuse()
                return
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 65536)
            except ValueError:
                length = 0
            form = dict(parse_qsl(self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True)) if length > 0 else {}
            try:
                self._route(unquote(url.path), dict(parse_qsl(url.query, keep_blank_values=True)), form)
            except (BrokenPipeError, ConnectionError):
                self.close_connection = True
            except Exception as exc:          # an answer that shows its inside is one of the holes
                status, body = shop.use("error", exc)
                self._reply(status, page("Something went wrong", body))

        do_GET = do_POST = do_HEAD = _all

        def _user(self) -> str:
            jar = SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", ""))
            except Exception:
                return ""
            return shop.sessions.get(jar["sid"].value, "") if "sid" in jar else ""

        # -- the pages
        def _route(self, path: str, q: dict, form: dict) -> None:
            if path == "/":
                self._reply(200, page("A small shop by the harbour", "<p>Useful things for the home, in the colours of the sea.</p>" + table(ITEMS[:5]) + '<p><a href="/news/db">News: about the fault in our search</a></p>'))
            elif path == "/items":
                word = q.get("word", "")
                with shop.asking():
                    rows = shop.use("sqli", shop.db, word)
                self._reply(200, page("Search the shop", f'<form action="/items"><input name="word" value="{html.escape(word)}"><button>Search</button></form><p>{len(rows)} results</p>' + table(rows) + "".join(f'<a href="/item?id={n}">{n}</a> ' for n in (1, 2, 3))))
            elif path == "/item":
                with shop.asking():
                    row = shop.db.execute("SELECT name, price, stock FROM items WHERE id = ?", (int(q.get("id", "1")),)).fetchone()
                self._reply(200, page(row[0], table([row]))) if row else self._reply(404, page("Not found", "<p>We do not have that item.</p>"))
            elif path == "/faq":
                word = q.get("word", "")
                self._reply(200, page("Help", '<form action="/faq"><input name="word"><button>Search</button></form>' + (shop.use("xss", word) if word else "<p><b>How much is delivery?</b> £3.95 anywhere in the UK.</p><p><b>Can I return something?</b> Yes, within 30 days.</p>")))
            elif path == "/download":
                text = shop.use("traversal", shop.files, q.get("file", ""))
                self._reply(200, text, "text/plain; charset=utf-8") if text is not None else self._reply(404, page("Not found", "<p>There is no such file.</p>"))
            elif path == "/login" and self.command == "POST":
                self._login(form.get("user", "")[:60], form.get("password", "")[:200])
            elif path == "/login":
                self._reply(200, page("Log in", '<form action="/login" method="post"><input name="user" placeholder="User name"> <input name="password" type="password" placeholder="Password"> <button>Log in</button></form>'))
            elif path == "/account":
                user = self._user()
                self._reply(200, page("My account", f"<p>Hello, {html.escape(user)}.</p>" + ("<p>Administration: orders, stock, customer list</p>" if user == "admin" else '<p><a href="/order?no=1001">Order 1001</a></p>'))) if user else self._reply(302, "", more={"Location": "/login"})
            elif path == "/order":
                user = self._user()
                if not user:
                    self._reply(302, "", more={"Location": "/login"})
                    return
                with shop.asking():
                    row = shop.use("access", shop.db, int(q.get("no", "0")), 1)
                self._reply(200, page(f"Order {row[0]}", f"<p>{html.escape(row[1])}: £{row[2]:,.2f}</p><p>Deliver to: {html.escape(row[3])}</p>")) if row else self._reply(404, page("Not found", "<p>We cannot find that order.</p>"))
            elif path == "/go":
                self._reply(302, "", more={"Location": quote(shop.use("redirect", q.get("to", "/")), safe="/:?&=%#.-_~")})
            elif path in shop.left and shop.use("leftover", path, shop.left) is not None:
                self._reply(200, shop.use("leftover", path, shop.left), "application/sql; charset=utf-8")
            # three pages that look weak to a machine and are not
            elif path == "/news/db":
                self._reply(200, page("About the fault in our search", "<p>On 1 December some of you saw the words “You have an error in your SQL syntax; check the manual that corresponds to your MySQL server version” when you searched for an item. We have put this right, and no orders were lost. We are sorry for the trouble.</p>"))
            elif path == "/news":
                self._reply(200, page("News", '<p><a href="/news/db">About the fault in our search</a></p><p><a href="/go?to=/items">See our winter range</a></p><p><a href="/api/echo?text=hello">Message board (JSON)</a></p>'))
            elif path == "/api/echo":
                self._reply(200, json.dumps({"text": q.get("text", "")}, ensure_ascii=False), "application/json; charset=utf-8", {"X-Content-Type-Options": "nosniff"})
            elif path.startswith("/blog"):          # whatever is asked for, the answer is 200 and the same page
                self._reply(200, page("Blog", "<p>We are still writing. The article you are looking for will be here soon.</p>"))
            else:
                self._reply(404, page("Not found", "<p>There is no such page.</p>"))

        def _login(self, user: str, word: str) -> None:
            try:
                good = shop.use("password", shop, user, word)
            except TooMany:
                self._reply(429, page("Log in", "<p>Too many wrong tries. You cannot log in for a while.</p>"))
                return
            if not good:
                self._reply(401, page("Log in", "<p>The user name or the password is wrong.</p>"))
                return
            value = secrets.token_hex(16)
            shop.sessions[value] = user
            self._reply(302, "", more={"Location": "/account", "Set-Cookie": shop.use("cookie", value)})

    return Handler


def main() -> None:
    """The first line on stdin says how to start. When stdin closes, the program that started this one is gone, and so is the shop."""
    ask = json.loads(sys.stdin.readline())
    fixed = set(ask["fixed"]) & set(HOLES)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(Shop(ask["marker"], fixed), bytes.fromhex(ask["key"]), Path(ask["log"])))
    server.daemon_threads = True
    print(json.dumps({"port": server.server_address[1]}), flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while sys.stdin.readline():
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
