"""Where the memory lies: the Rust engine StrataDB, or SQLite when the engine is not there for this computer.

Both do the same: keys and values, several writes that count together or not at all, keys that expire, and a search for the
nearest vectors. Keys that begin with ``v:`` hold vectors (float32).
"""
from __future__ import annotations

import ctypes
import json
import math
import sqlite3
import struct
import sys
import threading
import time
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
_product = getattr(math, "sumprod", None) or (lambda a, b: sum(x * y for x, y in zip(a, b)))


class StoreError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def library() -> Path | None:
    name = {"win32": "stratadb.dll", "darwin": "libstratadb.dylib"}.get(sys.platform, "libstratadb.so")
    path = HERE / "native" / name
    return path if path.is_file() else None


class _Buf(ctypes.Structure):
    _fields_ = [("ptr", ctypes.c_void_p), ("len", ctypes.c_size_t)]


def _bind(path: Path):
    lib = ctypes.CDLL(str(path))
    B, N, P, O = ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.POINTER(_Buf)
    for name, args in {"sdb_open": [B, N, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), O], "sdb_close": [P, O], "sdb_get": [P, B, N, O], "sdb_batch": [P, B, N, O],
                       "sdb_scan": [P, B, N, N, O], "sdb_nearest": [P, B, N, B, N, N, O], "sdb_stats": [P, O], "sdb_verify": [P, O], "sdb_backup": [P, B, N, O]}.items():
        f = getattr(lib, name)
        f.argtypes, f.restype = args, ctypes.c_int
    lib.sdb_free.argtypes, lib.sdb_free.restype = [_Buf], None
    return lib


class Native:
    kind = "rust"

    def __init__(self, folder: Path, sync: bool = True):
        path = library()
        if not path:
            raise StoreError("no_library")
        try:
            self._lib = _bind(path)
        except (OSError, AttributeError) as exc:          # built for another system
            raise StoreError("no_library", str(exc)) from exc
        self.folder, self._gate, self._using, self._h = folder, threading.Condition(), 0, None
        raw, handle = str(folder).encode("utf-8"), ctypes.c_void_p()
        self._call("sdb_open", raw, len(raw), int(sync), ctypes.byref(handle), opening=True)
        self._h = handle

    def _call(self, name: str, *args, opening: bool = False) -> bytes | None:
        if not opening:
            with self._gate:
                if self._h is None:
                    raise StoreError("closed")
                self._using += 1
        out = _Buf()
        try:
            code = getattr(self._lib, name)(*(args if opening else (self._h, *args)), ctypes.byref(out))
            data = ctypes.string_at(out.ptr, out.len) if out.len else b""
        finally:
            if out.ptr:
                self._lib.sdb_free(out)
            if not opening:
                with self._gate:
                    self._using -= 1
                    self._gate.notify_all()
        if code < 0:
            raise StoreError(*data.decode("utf-8", "replace").split("\n", 1))
        return None if code == 1 else data

    def get(self, key: bytes) -> bytes | None:
        return self._call("sdb_get", key, len(key))

    def write(self, ops: list[tuple]) -> None:
        """[(key, value | None, expires at in ms | 0)]: all of them or none."""
        raw = bytearray()
        for key, value, expire in ops:
            raw += struct.pack("<BI", value is not None, len(key)) + key
            if value is not None:
                raw += struct.pack("<QI", expire, len(value)) + value
        self._call("sdb_batch", bytes(raw), len(raw))

    def scan(self, prefix: bytes, limit: int = 0) -> list[tuple[bytes, bytes]]:
        raw, out, i = self._call("sdb_scan", prefix, len(prefix), limit), [], 0
        while i < len(raw):
            pair = []
            for _ in range(2):
                n = struct.unpack_from("<I", raw, i)[0]
                pair.append(raw[i + 4:i + 4 + n])
                i += 4 + n
            out.append(tuple(pair))
        return out

    def nearest(self, prefix: bytes, vector: array, k: int) -> list[tuple[bytes, float]]:
        q = vector.tobytes()
        raw, out, i = self._call("sdb_nearest", prefix, len(prefix), q, len(q), k), [], 0
        while i < len(raw):
            n = struct.unpack_from("<I", raw, i)[0]
            out.append((raw[i + 4:i + 4 + n], struct.unpack_from("<f", raw, i + 4 + n)[0]))
            i += 8 + n
        return out

    def stats(self) -> dict:
        return json.loads(self._call("sdb_stats")) | {"kind": self.kind}

    def verify(self) -> dict:
        return json.loads(self._call("sdb_verify"))

    def backup(self, dest: Path) -> dict:
        raw = str(dest).encode("utf-8")
        return json.loads(self._call("sdb_backup", raw, len(raw)))

    def close(self) -> None:
        with self._gate:
            handle, self._h = self._h, None
            while self._using:          # another thread is still inside the engine
                self._gate.wait(10)
        if handle:
            out = _Buf()
            self._lib.sdb_close(handle, ctypes.byref(out))
            if out.ptr:
                self._lib.sdb_free(out)


class Plain:
    """The spare engine: SQLite, which comes with Python. The same results, a little slower with many vectors."""
    kind = "python"

    def __init__(self, folder: Path, sync: bool = True):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder, self._lock = folder, threading.RLock()
        self._db = sqlite3.connect(folder / "memory.sqlite", check_same_thread=False, isolation_level=None)
        try:
            self._db.execute("PRAGMA locking_mode=EXCLUSIVE")
            self._db.execute(f"PRAGMA synchronous={'FULL' if sync else 'OFF'}")
            self._db.execute("CREATE TABLE IF NOT EXISTS kv (k BLOB PRIMARY KEY, v BLOB NOT NULL, x INTEGER NOT NULL) WITHOUT ROWID")
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute("COMMIT")
        except sqlite3.OperationalError as exc:
            self._db.close()
            raise StoreError("locked", str(exc)) from exc
        self._vectors = {k: array("f", v) for k, v in self.scan(b"v:")}

    def _all(self, sql: str, *args) -> list:
        with self._lock:
            if self._db is None:
                raise StoreError("closed")
            return self._db.execute(sql, args).fetchall()

    @staticmethod
    def _now() -> int:
        return int(time.time() * 1000)

    def get(self, key: bytes) -> bytes | None:
        rows = self._all("SELECT v FROM kv WHERE k=? AND (x=0 OR x>?)", key, self._now())
        return rows[0][0] if rows else None

    def write(self, ops: list[tuple]) -> None:
        with self._lock:
            if self._db is None:
                raise StoreError("closed")
            for key, value, _ in ops:
                if key.startswith(b"v:") and value is not None and (not value or len(value) % 4 or not all(math.isfinite(x) for x in array("f", value))):
                    raise StoreError("invalid_argument", "this is not a vector")
            self._db.execute("BEGIN IMMEDIATE")
            try:
                for key, value, expire in ops:
                    if value is None:
                        self._db.execute("DELETE FROM kv WHERE k=?", (key,))
                    else:
                        self._db.execute("INSERT OR REPLACE INTO kv VALUES (?,?,?)", (key, value, expire))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            for key, value, _ in ops:
                if key.startswith(b"v:"):
                    if value is None:
                        self._vectors.pop(key, None)
                    else:
                        self._vectors[key] = array("f", value)

    def scan(self, prefix: bytes, limit: int = 0) -> list[tuple[bytes, bytes]]:
        end = next((prefix[:i] + bytes([prefix[i] + 1]) for i in range(len(prefix) - 1, -1, -1) if prefix[i] < 255), b"\xff" * 64)
        return self._all("SELECT k, v FROM kv WHERE k>=? AND k<? AND (x=0 OR x>?) ORDER BY k LIMIT ?", prefix, end, self._now(), limit or -1)

    def nearest(self, prefix: bytes, vector: array, k: int) -> list[tuple[bytes, float]]:
        with self._lock:
            found = [(key, _product(vector, v)) for key, v in self._vectors.items() if key.startswith(prefix) and len(v) == len(vector)]
        return sorted(found, key=lambda x: (-x[1], x[0]))[:k]

    def stats(self) -> dict:
        size = sum(f.stat().st_size for f in self.folder.iterdir() if f.is_file())
        return {"version": sqlite3.sqlite_version, "bytes": size, "vectors": len(self._vectors), "recovered": 0, "kind": self.kind}

    def verify(self) -> dict:
        ok = self._all("PRAGMA integrity_check")[0][0] == "ok"
        n = self._all("SELECT COUNT(*) FROM kv")[0][0]
        return {"ok": ok, "files": 1, "blocks": self._all("PRAGMA page_count")[0][0], "entries": n, "bytes": self.stats()["bytes"]}

    def backup(self, dest: Path) -> dict:
        dest.mkdir(parents=True)
        with self._lock, sqlite3.connect(dest / "memory.sqlite") as copy:
            self._db.backup(copy)
        copy.close()
        return {"files": 1, "bytes": (dest / "memory.sqlite").stat().st_size, "entries": self._all("SELECT COUNT(*) FROM kv")[0][0]}

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None


def open_store(folder: Path, sync: bool = True, engine: str = "") -> tuple[Native | Plain, str]:
    """The engine, and why it is the spare one ("" when it is not). What the spare engine has collected moves over to the Rust engine."""
    if engine == "python" or not library():
        left = (folder / "strata/CURRENT").exists()          # collected with the Rust engine, which is not here any more
        return Plain(folder / "python", sync), "left_behind" if left else "" if engine == "python" else "no_library"
    try:
        store = Native(folder / "strata", sync)
    except StoreError as exc:
        if exc.code != "no_library":
            raise          # locked or damaged: an empty memory would hide that
        return Plain(folder / "python", sync), "no_library"
    old = folder / "python" / "memory.sqlite"
    if old.exists() and not store.scan(b"", 1):
        spare = Plain(folder / "python", sync)
        rows = spare._all("SELECT k, v, x FROM kv WHERE x=0 OR x>?", spare._now())
        for i in range(0, len(rows), 500):
            store.write(rows[i:i + 500])
        spare.close()
        old.rename(old.with_suffix(".moved"))
    return store, ""
