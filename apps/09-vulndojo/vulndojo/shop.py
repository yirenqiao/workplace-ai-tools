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
NAME = "みなと雑貨店"
# Addresses that belong to nobody stand in for visitors from outside: customers from a net for documents (RFC 5737), attackers from the net for
# tests (RFC 2544). The samples of LogSentinel AI use the nets for documents too; an attacker of today must not be taken for one of those.
NOBODY = tuple(ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.18.0.0/15"))
FIRST_PASSWORD = "minato2026"          # gitleaks:allow - the weak password that the lesson is about
ITEMS = [("帆布のトートバッグ", 3200, 14), ("木のコースター 4枚組", 1200, 40), ("波佐見焼のマグカップ", 1980, 23), ("リネンのふきん", 780, 65), ("真鍮のペーパーウェイト", 2600, 8), ("港のポストカード 5枚組", 600, 120),
         ("ガラスの小鉢", 1450, 31), ("革のキーホルダー", 1100, 52), ("い草の鍋敷き", 900, 27), ("手ぬぐい（波）", 1300, 44), ("手ぬぐい（灯台）", 1300, 39), ("ミニほうき", 850, 18)]
FAMILY, GIVEN = ("見本", "架空", "仮名", "試験", "練習"), ("太郎", "花子", "次郎", "桜子", "三郎", "梅子", "四郎", "松子")
ROOT = "/srv/shop/files/public"


def customers(marker: str) -> list[tuple]:
    """Nobody: names that say so, a mail domain and numbers that cannot exist. The first one carries the marker that proves a hole."""
    out = [(n + 1, f"{f} {g}", f"user{n + 1:02d}@example.com", f"000-0000-{n + 1:04d}") for n, (f, g) in enumerate((f, g) for g in GIVEN for f in FAMILY)]
    out[1] = (2, out[1][1], f"{marker}@example.com", out[1][3])
    return out


def database(marker: str) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.executescript("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, price INTEGER, stock INTEGER); CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, mail TEXT, tel TEXT);"
                     "CREATE TABLE orders (no INTEGER PRIMARY KEY, customer INTEGER, item TEXT, amount INTEGER, send_to TEXT);")
    db.executemany("INSERT INTO items (name, price, stock) VALUES (?,?,?)", ITEMS)
    people = customers(marker)
    db.executemany("INSERT INTO customers VALUES (?,?,?,?)", people)
    db.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", [(1000 + c[0], c[0], ITEMS[c[0] % len(ITEMS)][0], ITEMS[c[0] % len(ITEMS)][1], f"{c[1]} 様　{c[2]}") for c in people])
    db.commit()
    reading = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    db.set_authorizer(lambda what, *_: sqlite3.SQLITE_OK if what in reading else sqlite3.SQLITE_DENY)          # no writing, no other file, no extension
    return db


def disk(marker: str) -> dict[str, str]:
    """All files of the shop. Only this table is ever looked at."""
    return {f"{ROOT}/catalog.txt": "みなと雑貨店 カタログ\n" + "\n".join(f"{n}　{p:,}円" for n, p, _ in ITEMS), f"{ROOT}/guide.txt": "ご利用案内\nお届けは、ご注文から3日から5日です。\n送料は全国一律 550円です。",
            f"{ROOT}/size.txt": "サイズ表\nトートバッグ　横36cm　縦38cm　まち12cm", "/srv/shop/settings/shop.ini": f"[database]\nhost = db.example.internal\nuser = shop\npassword = {marker}\n\n[mail]\nserver = mail.example.internal\n" + "# 本番の設定。外に出さないこと。\n" * 20,
            "/etc/passwd": "root:x:0:0:root:/root:/bin/bash\nshop:x:1000:1000:shop:/srv/shop:/usr/sbin/nologin\n"}


def dump(marker: str) -> str:
    return "-- みなと雑貨店 控え\nCREATE TABLE customers (id, name, mail, tel);\n" + "\n".join("INSERT INTO customers VALUES ({}, '{}', '{}', '{}');".format(*c) for c in customers(marker)) + "\n"


# ---------------------------------------------------------------- the pairs
def sqli_weak(db, word):
    return db.execute(f"SELECT name, price, stock FROM items WHERE name LIKE '%{word}%'").fetchall()


def sqli_fixed(db, word):
    return db.execute("SELECT name, price, stock FROM items WHERE name LIKE ?", (f"%{word}%",)).fetchall()


def traversal_weak(files, name):
    return files.get(posixpath.normpath(posixpath.join(ROOT, name)))


def traversal_fixed(files, name):
    if name not in ("catalog.txt", "guide.txt", "size.txt"):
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
    return f"<p>「{word}」のご質問は見つかりませんでした。</p>"


def xss_fixed(word):
    return f"<p>「{html.escape(word)}」のご質問は見つかりませんでした。</p>"


def redirect_weak(to):
    return to


def redirect_fixed(to):
    if not to.startswith("/") or to.startswith(("//", "/\\")):
        return "/"
    return to


def error_weak(exc):
    return 500, "<pre>" + html.escape("".join(traceback.format_exception(exc))) + f"\nPython/{sys.version.split()[0]} sqlite/{sqlite3.sqlite_version}</pre>"


def error_fixed(exc):
    return 400, "<p>お探しの商品が見つかりませんでした。</p>"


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
        self.accounts = {"admin": FIRST_PASSWORD, "hanako": "umi-to-kaze-7"}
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


_STYLE = ("body{font-family:sans-serif;margin:0;color:#3b2f2a;background:#fbf7f0}header{background:#2f5d62;color:#fff;padding:14px 22px}header b{font-size:20px}nav a{color:#fff;margin-right:14px;font-size:14px}main{padding:18px 22px;max-width:860px}"
          "table{border-collapse:collapse;width:100%;background:#fff}td,th{border:1px solid #ddd0bd;padding:6px 10px;text-align:left;font-size:14px}input{padding:7px;border:1px solid #b9a88f}button{padding:7px 14px;background:#2f5d62;color:#fff;border:0}pre{white-space:pre-wrap;font-size:12px}footer{padding:18px 22px;color:#8a7a68;font-size:12px}")


def page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><title>{html.escape(title)}｜{NAME}</title><style>{_STYLE}</style></head><body><header><b>{NAME}</b>'
            '<nav><a href="/">トップ</a><a href="/items?word=">商品をさがす</a><a href="/faq?word=">よくある質問</a><a href="/download?file=catalog.txt">カタログ</a><a href="/news">お知らせ</a><a href="/blog/">ブログ</a><a href="/login">ログイン</a></nav></header>'
            f"<main><h1>{html.escape(title)}</h1>{body}</main><footer>架空の店です。練習用に、弱点を残してあります。</footer></body></html>")


def table(rows) -> str:
    return "<table><tr><th>商品</th><th>値段</th><th>在庫</th></tr>" + "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


def handler(shop: Shop, key: bytes, log: Path):
    writing = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", 20
        server_version, sys_version = "MinatoShop/1.0", ""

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
                self._reply(status, page("エラー", body))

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
                self._reply(200, page("港のそばの、小さな雑貨店", "<p>毎日の暮らしに、海の色を。</p>" + table(ITEMS[:5]) + '<p><a href="/news/db">お知らせ：検索の不具合について</a></p>'))
            elif path == "/items":
                word = q.get("word", "")
                with shop.asking():
                    rows = shop.use("sqli", shop.db, word)
                self._reply(200, page("商品をさがす", f'<form action="/items"><input name="word" value="{html.escape(word)}"><button>さがす</button></form><p>{len(rows)}件</p>' + table(rows) + "".join(f'<a href="/item?id={n}">{n}</a> ' for n in (1, 2, 3))))
            elif path == "/item":
                with shop.asking():
                    row = shop.db.execute("SELECT name, price, stock FROM items WHERE id = ?", (int(q.get("id", "1")),)).fetchone()
                self._reply(200, page(row[0], table([row]))) if row else self._reply(404, page("見つかりません", "<p>その商品はありません。</p>"))
            elif path == "/faq":
                word = q.get("word", "")
                self._reply(200, page("よくある質問", '<form action="/faq"><input name="word"><button>さがす</button></form>' + (shop.use("xss", word) if word else "<p>送料はいくらですか？　全国一律 550円です。</p><p>返品はできますか？　7日以内ならできます。</p>")))
            elif path == "/download":
                text = shop.use("traversal", shop.files, q.get("file", ""))
                self._reply(200, text, "text/plain; charset=utf-8") if text is not None else self._reply(404, page("見つかりません", "<p>そのファイルはありません。</p>"))
            elif path == "/login" and self.command == "POST":
                self._login(form.get("user", "")[:60], form.get("password", "")[:200])
            elif path == "/login":
                self._reply(200, page("ログイン", '<form action="/login" method="post"><input name="user" placeholder="ID"> <input name="password" type="password" placeholder="パスワード"> <button>ログイン</button></form>'))
            elif path == "/mypage":
                user = self._user()
                self._reply(200, page("マイページ", f"<p>{html.escape(user)} さん、こんにちは。</p>" + ("<p>管理の画面：受注、在庫、お客様の一覧</p>" if user == "admin" else '<p><a href="/order?no=1001">ご注文 1001</a></p>'))) if user else self._reply(302, "", more={"Location": "/login"})
            elif path == "/order":
                user = self._user()
                if not user:
                    self._reply(302, "", more={"Location": "/login"})
                    return
                with shop.asking():
                    row = shop.use("access", shop.db, int(q.get("no", "0")), 1)
                self._reply(200, page(f"ご注文 {row[0]}", f"<p>{html.escape(row[1])}　{row[2]:,}円</p><p>お届け先：{html.escape(row[3])}</p>")) if row else self._reply(404, page("見つかりません", "<p>そのご注文はありません。</p>"))
            elif path == "/go":
                self._reply(302, "", more={"Location": quote(shop.use("redirect", q.get("to", "/")), safe="/:?&=%#.-_~")})
            elif path in shop.left and shop.use("leftover", path, shop.left) is not None:
                self._reply(200, shop.use("leftover", path, shop.left), "application/sql; charset=utf-8")
            # three pages that look weak to a machine and are not
            elif path == "/news/db":
                self._reply(200, page("検索の不具合について", "<p>12月1日、商品の検索で「You have an error in your SQL syntax; check the manual that corresponds to your MySQL server version」という英語の文が出ることがありました。すでに直っています。</p>"))
            elif path == "/news":
                self._reply(200, page("お知らせ", '<p><a href="/news/db">検索の不具合について</a></p><p><a href="/go?to=/items">冬の品ぞろえを見る</a></p><p><a href="/api/echo?text=hello">店の伝言板（JSON）</a></p>'))
            elif path == "/api/echo":
                self._reply(200, json.dumps({"text": q.get("text", "")}, ensure_ascii=False), "application/json; charset=utf-8", {"X-Content-Type-Options": "nosniff"})
            elif path.startswith("/blog"):          # whatever is asked for, the answer is 200 and the same page
                self._reply(200, page("ブログ", "<p>ただいま準備中です。お探しの記事は、もうすぐ公開します。</p>"))
            else:
                self._reply(404, page("見つかりません", "<p>そのページはありません。</p>"))

        def _login(self, user: str, word: str) -> None:
            try:
                good = shop.use("password", shop, user, word)
            except TooMany:
                self._reply(429, page("ログイン", "<p>続けて間違えたため、しばらくログインできません。</p>"))
                return
            if not good:
                self._reply(401, page("ログイン", "<p>ID かパスワードが違います。</p>"))
                return
            value = secrets.token_hex(16)
            shop.sessions[value] = user
            self._reply(302, "", more={"Location": "/mypage", "Set-Cookie": shop.use("cookie", value)})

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
