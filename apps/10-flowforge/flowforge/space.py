"""One folder that a person chose, and a picture of it on which a flow can work without touching it.

``Space``    the real folder. Nothing outside it can be named: every name goes through ``clean``, every link is refused.
``Overlay``  the picture. It reads the real folder, keeps all changes to itself and writes them down as a list of deeds.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import stat
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from ai_core.errors import AIError
from ai_core.paths import data_dir

MAX_FILES, MAX_DEEDS, MAX_READ = 5000, 2000, 50 * 1024 ** 2
_FORBIDDEN = re.compile(r'[<>:"|?*\x00-\x1f]')
_RESERVED = re.compile(r"(?i)^(?:con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])(?:\.|$)")
_NOISE = re.compile(r"(?i)^(?:\..*|~\$.*|desktop\.ini|thumbs\.db|.*\.(?:crdownload|partial))$")          # of the system, of Office, half downloaded
_SYSTEM = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA")


def clean(name: str, empty: bool = False) -> str:
    """A name inside the folder, with / between the parts, or an error. Never .., never a drive, never a name that Windows keeps for itself."""
    text = unicodedata.normalize("NFC", str(name or "")).replace("\\", "/").strip()
    if len(text) > 400 or text.startswith("/") or re.match(r"[A-Za-z]:", text):
        raise AIError("outside", name=text[:80])
    parts = [p.strip() for p in text.split("/") if p.strip() not in ("", ".")]
    for p in parts:
        if set(p) == {"."}:
            raise AIError("outside", name=text[:80])
        if _FORBIDDEN.search(p) or _RESERVED.match(p) or p.endswith(".") or len(p.encode()) > 240:
            raise AIError("bad_name", name=p[:80], better=(re.sub(r"[. ]+$", "", _FORBIDDEN.sub("_", p)) or "_")[:80])
    if not parts and not empty:
        raise AIError("name_missing")
    return "/".join(parts)


def key(name: str) -> str:
    """Windows and macOS take A.txt and a.txt for the same file, so nothing here tells them apart."""
    return unicodedata.normalize("NFC", name).casefold()


def _is_link(entry: os.DirEntry | Path) -> bool:
    info = entry.stat(follow_symlinks=False)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)          # a junction of Windows is no symlink, but leads out as well


class Space:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    @staticmethod
    def choose(path: str) -> Path:
        """May a person hand this folder over? Not a whole drive, not the system, not the home folder as such."""
        try:
            p = Path(path.strip().strip('"')).expanduser()
            if not p.is_absolute() or not p.is_dir():
                raise AIError("folder_not_there", name=str(path)[:200])
            p = p.resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise AIError("folder_not_there", name=str(path)[:200]) from exc
        guarded = [Path(os.environ[v]).resolve() for v in _SYSTEM if os.environ.get(v)] if sys.platform == "win32" else [Path(x) for x in ("/bin", "/boot", "/dev", "/etc", "/lib", "/proc", "/sbin", "/sys", "/usr", "/var/lib", "/System", "/Library", "/Applications")]
        data = data_dir().resolve()
        temp = Path(tempfile.gettempdir()).resolve()          # lies inside AppData on Windows
        guarded = [] if p != temp and p.is_relative_to(temp) else guarded
        mine = p.is_relative_to(data / "flowforge" / "samples") and p != data / "flowforge" / "samples"
        if p == p.parent or p == Path.home().resolve() or Path.home().resolve().is_relative_to(p) or not mine and (p.is_relative_to(data) or data.is_relative_to(p) or any(p == g or p.is_relative_to(g) for g in guarded)):
            raise AIError("folder_guarded", name=str(p)[:200])
        return p

    def real(self, name: str) -> Path:
        """The place on the disk. Each part on the way is looked at again right now: a folder may have become a link since."""
        path, inside = self.root, str(name).replace("\\", "/")
        parts = inside.split("/")
        if not inside or len(inside) > 1000 or any(p in ("", ".", "..") or _FORBIDDEN.search(p) for p in parts):
            clean(name)          # says what is wrong with it
            raise AIError("outside", name=inside[:80])
        for part in parts:
            path = self._as_written(path, part)
            if path.is_symlink() or path.exists() and _is_link(path):
                raise AIError("outside", name=inside[:80])
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise AIError("outside", name=inside[:80])
        return path

    @staticmethod
    def _as_written(folder: Path, part: str) -> Path:
        """A Mac writes the é of Café as two characters. Such a file is shown like any other, and found again here."""
        path = folder / part
        if part.isascii() or os.path.lexists(path) or not folder.is_dir():
            return path
        want = unicodedata.normalize("NFC", part)
        return next((folder / e for e in os.listdir(folder) if unicodedata.normalize("NFC", e) == want), path)

    def there(self) -> None:
        if not self.root.is_dir():
            raise AIError("folder_not_there", name=str(self.root)[:200])

    def scan(self, folder: str = "", deep: bool = False) -> list[Node]:
        self.there()
        start = self.real(folder) if folder else self.root
        if not start.is_dir():
            return []
        out, todo = [], [(start, folder)]
        while todo:
            place, name = todo.pop()
            try:
                entries = sorted(os.scandir(place), key=lambda e: e.name)
            except PermissionError as exc:
                raise AIError("no_permission", name=name or place.name) from exc
            for e in entries:
                if _NOISE.match(e.name) or _is_link(e):
                    continue
                inside = f"{name}/{e.name}" if name else e.name
                if e.is_dir():
                    if deep:
                        todo.append((Path(e.path), inside))
                elif e.is_file():
                    info = e.stat()
                    out.append(Node(unicodedata.normalize("NFC", inside), info.st_size, info.st_mtime_ns, Path(e.path)))
                if len(out) > MAX_FILES:
                    raise AIError("too_many_files", max=MAX_FILES)
        return sorted(out, key=lambda n: key(n.name))

    def folders(self, depth: int = 3) -> list[str]:
        out, todo = [], [(self.root, "", 0)]
        while todo and len(out) < 300:
            place, name, d = todo.pop(0)
            try:
                entries = sorted(os.scandir(place), key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                if e.is_dir() and not _NOISE.match(e.name) and not _is_link(e):
                    inside = unicodedata.normalize("NFC", f"{name}/{e.name}" if name else e.name)
                    out.append(inside)
                    if d + 1 < depth:
                        todo.append((Path(e.path), inside, d + 1))
        return out


@dataclass
class Node:
    """A file of the picture. ``real``: where its contents lie now. ``data``: contents that exist only in the picture."""
    name: str
    size: int
    mtime: int
    real: Path | None = None
    data: bytes | None = None

    @property
    def base(self) -> str:
        return self.name.rsplit("/", 1)[-1]

    @property
    def folder(self) -> str:
        return self.name.rpartition("/")[0]

    @property
    def stem(self) -> str:
        return self.base.rpartition(".")[0] if "." in self.base[1:] else self.base

    @property
    def suffix(self) -> str:
        return self.base[len(self.stem):]

    @property
    def day(self) -> dt.date:
        return dt.datetime.fromtimestamp(self.mtime / 1e9).date()


@dataclass
class Overlay:
    space: Space
    now: dt.datetime
    deeds: list[dict] = field(default_factory=list)
    _new: dict[str, Node] = field(default_factory=dict)
    _gone: set[str] = field(default_factory=set)
    _names: dict[str, dict[str, str]] = field(default_factory=dict)

    def scan(self, folder: str, deep: bool) -> list[Node]:
        base = key(folder)
        inside = [n for k, n in self._new.items() if k.rpartition("/")[0] == base or deep and (not base or k.startswith(base + "/"))]
        real = [n for n in self.space.scan(folder, deep) if key(n.name) not in self._gone and key(n.name) not in self._new]
        return sorted(real + inside, key=lambda n: key(n.name))

    def exists(self, name: str) -> bool:
        return self.spelled(name) is not None

    def spelled(self, name: str) -> str | None:
        """How the name that is there is written: x.csv, although X.csv was asked for."""
        k = key(name)
        if k in self._new:
            return self._new[k].name
        if k in self._gone:
            return None
        folder, _, base = name.rpartition("/")
        if key(folder) not in self._names:
            place = self.space.real(folder) if folder else self.space.root
            self._names[key(folder)] = {key(e): unicodedata.normalize("NFC", e) for e in os.listdir(place)} if place.is_dir() else {}
        found = self._names[key(folder)].get(key(base))
        return found and (f"{folder}/{found}" if folder else found)

    def free(self, name: str, clash: str) -> tuple[str | None, bool]:
        """(name to use, does it replace a file). None: leave this one alone."""
        name = clean(name)
        if not self.exists(name):
            return name, False
        if clash == "skip":
            return None, False
        if clash == "stop":
            raise AIError("name_taken", name=name)
        if clash == "replace":
            name = self.spelled(name)          # the file that is replaced keeps the way it was written
            if key(name) not in self._new and self.space.real(name).is_dir():
                raise AIError("name_taken", name=name)
            return name, True
        stem, dot, suffix = name.rpartition(".") if "." in name.rsplit("/", 1)[-1][1:] else (name, "", "")
        for n in range(2, 10000):
            other = f"{stem}_{n}{dot}{suffix}"
            if not self.exists(other):
                return other, False
        raise AIError("name_taken", name=name)

    def read(self, node: Node) -> bytes:
        if node.data is not None:
            return node.data
        if node.size > MAX_READ:
            raise AIError("file_too_big", name=node.base, mb=MAX_READ // 1024 ** 2)
        try:
            return node.real.read_bytes()
        except PermissionError as exc:
            raise AIError("file_locked", name=node.name) from exc
        except OSError as exc:
            raise AIError("file_vanished", name=node.name) from exc

    # -- deeds ------------------------------------------------------------------------------------------------------
    def _deed(self, do: str, step: str, node: Node | None, to: str, over: bool, **more) -> None:
        if len(self.deeds) >= MAX_DEEDS:
            raise AIError("too_many_deeds", max=MAX_DEEDS)
        d = {"do": do, "step": step, "from": node.name if node else "", "to": to, "over": over, **more}
        if node:
            d |= {"size": node.size, "mtime": node.mtime}
        if over and key(to) not in self._new:          # what is replaced belongs to what was agreed on
            info = self.space.real(to).stat()
            d["old"] = [info.st_size, info.st_mtime_ns]
        self.deeds.append(d)

    def _put(self, node: Node) -> None:
        self._gone.discard(key(node.name))
        self._new[key(node.name)] = node

    def _drop(self, name: str) -> None:
        self._new.pop(key(name), None)
        self._gone.add(key(name))

    def move(self, step: str, node: Node, to: str, clash: str) -> Node:
        if clean(to) == node.name:
            return node
        if key(to) == key(node.name):          # only capital letters change: the file is not in its own way
            to, over = clean(to), False
        else:
            to, over = self.free(to, clash)
        if to is None:
            return node
        self._deed("move", step, node, to, over)
        self._drop(node.name)
        moved = Node(to, node.size, node.mtime, node.real, node.data)
        self._put(moved)
        return moved

    def copy(self, step: str, node: Node, to: str, clash: str) -> Node | None:
        if key(clean(to)) == key(node.name):
            clash = "number"
        to, over = self.free(to, clash)
        if to is None:
            return None
        self._deed("copy", step, node, to, over)
        twin = Node(to, node.size, node.mtime, node.real, node.data)
        self._put(twin)
        return twin

    def trash(self, step: str, node: Node) -> None:
        self._deed("trash", step, node, "", False)
        self._drop(node.name)

    def write(self, step: str, to: str, data: bytes, clash: str, digest: str = "", **more) -> Node | None:
        to, over = self.free(to, clash)
        if to is None:
            return None
        self._deed("write", step, None, to, over, digest=digest or hashlib.sha256(data).hexdigest(), bytes=len(data), **more)
        node = Node(to, len(data), int(self.now.timestamp() * 1e9), None, data)
        self._put(node)
        return node

    def pack(self, step: str, to: str, nodes: list[Node], clash: str) -> Node | None:
        """The zip itself is only made when the flow really runs; until then the list of its contents is enough."""
        to, over = self.free(to, clash)
        if to is None:
            return None
        inside, taken = [], set()
        for n in nodes:
            name, i = n.base, 1
            while key(name) in taken:
                i += 1
                name = f"{n.stem}_{i}{n.suffix}"
            taken.add(key(name))
            inside.append([n.name, name, n.size, n.mtime])
        self._deed("zip", step, None, to, over, inside=inside, bytes=sum(n.size for n in nodes))
        node = Node(to, sum(n.size for n in nodes), int(self.now.timestamp() * 1e9), None, b"")
        self._put(node)
        return node
