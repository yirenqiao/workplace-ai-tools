"""Does what was agreed to, one deed after the other, with a copy put aside before and a line in a journal around each.

If a deed fails, all are taken back at once. If the power fails, ``recover`` takes them back at the next start. ``undo`` does the same days
later, and leaves alone what a person has changed since: that is named, not overwritten.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path

from ai_core.errors import AIError

from .engine import Result
from .space import Space

SPARE = 200 * 1024 ** 2


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


class Journal:
    """One line per event, on the disk before the deed begins."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.file = folder / "journal.jsonl"
        (folder / "kept").mkdir(parents=True, exist_ok=True)

    def add(self, **event) -> None:
        with open(self.file, "a", encoding="utf-8") as f:
            f.write(("\n" if self._torn() else "") + json.dumps(event, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _torn(self) -> bool:
        with open(self.file, "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - 1))
            return f.read(1) not in (b"", b"\n")

    def events(self) -> list[dict]:
        out = []
        try:
            for line in self.file.read_text(encoding="utf-8").splitlines():
                try:
                    out.append(json.loads(line))
                except ValueError:          # the line that was being written when the power went
                    continue
        except OSError:
            pass
        return out

    def state(self) -> str:
        return next((e["is"] for e in reversed(self.events()) if "is" in e), "")


def _why(exc: OSError, name: str) -> AIError:
    if isinstance(exc, PermissionError) or getattr(exc, "winerror", 0) in (5, 32, 33):
        return AIError("file_locked", name=name)
    if exc.errno == errno.ENOSPC or getattr(exc, "winerror", 0) == 112:
        return AIError("disk_short", mb=0)
    if isinstance(exc, FileNotFoundError):
        return AIError("file_vanished", name=name)
    return AIError("deed_failed", name=name, reason=exc.strerror or type(exc).__name__)


def _before(space: Space, result: Result, journal: Journal) -> None:
    """All that can be known to go wrong is found before anything is touched."""
    need, new = 0, set()
    for d in result.deeds:
        if d["from"] and d["from"] not in new:
            p = space.real(d["from"])
            try:
                if d["do"] != "copy":
                    with open(p, "r+b"):          # Windows says no when Excel has it open
                        pass
                need += p.stat().st_size * (1 if d["do"] == "trash" else 2)
            except OSError as exc:
                raise _why(exc, d["from"]) from exc
        if d["over"] and d["to"] not in new:
            p = space.real(d["to"])
            try:
                with open(p, "r+b"):
                    pass
                need += p.stat().st_size
            except OSError as exc:
                raise _why(exc, d["to"]) from exc
        need += d.get("bytes", 0)
        if d["to"]:
            new.add(d["to"])
    for place in (space.root, journal.folder):
        if shutil.disk_usage(place).free < need + SPARE:
            raise AIError("disk_short", mb=round((need + SPARE) / 1e6))


def run(space: Space, result: Result, folder: Path, stop_after: int | None = None, late: bool = False) -> None:
    """``stop_after`` is for the tests: the program dies in the middle of that deed, before or after the file has changed."""
    journal = Journal(folder)
    _before(space, result, journal)
    journal.add(**{"is": "running"}, root=str(space.root))
    for n, d in enumerate(result.deeds):
        try:
            _one(space, d, n, journal, result.contents, ("late" if late else "early") if stop_after == n else "")
        except (OSError, AIError) as exc:
            left = take_back(space.root, journal)
            why = exc if isinstance(exc, AIError) else _why(exc, d["from"] or d["to"])
            why.params["left"] = [x["name"] for x in left]
            raise why from exc
    journal.add(**{"is": "done"})


def _keep(journal: Journal, path: Path, n: int, what: str) -> dict:
    kept = journal.folder / "kept" / f"{n:05d}_{what}"
    shutil.copy2(path, kept)
    info = path.stat()
    if kept.stat().st_size != info.st_size:
        raise OSError(errno.EIO, "copy")
    return {"file": kept.name, "size": info.st_size, "mtime": info.st_mtime_ns}


def _one(space: Space, d: dict, n: int, journal: Journal, contents: dict[str, bytes], die: str) -> None:
    source = space.real(d["from"]) if d["from"] else None
    target = space.real(d["to"]) if d["to"] else None
    event = {"n": n, "do": d["do"], "from": d["from"], "to": d["to"]}
    if source and d["do"] != "copy":
        event["kept"], event["actual"] = _keep(journal, source, n, "from"), source.name
    if target:
        if d["over"]:
            event["replaced"] = _keep(journal, target, n, "to")
        elif target.exists() and not (source and target.exists() and os.path.samefile(source, target)):          # it was free when the person agreed
            raise AIError("name_taken", name=d["to"])
        made, place = [], target.parent
        while not place.exists():
            made.append(place.relative_to(space.root).as_posix())
            place = place.parent
        event["folders"] = made
    journal.add(**event, begin=True)
    if die == "early":
        raise KeyboardInterrupt
    if target:
        target.parent.mkdir(parents=True, exist_ok=True)
        space.real(d["to"])          # once more, now that the folders exist
    if d["do"] == "move":
        os.replace(source, target)
    elif d["do"] == "trash":
        source.unlink()
    else:
        fresh = target.with_name(f".{target.name[:80]}.{os.getpid()}.tmp")          # complete under another name first
        try:
            if d["do"] == "copy":
                shutil.copy2(source, fresh)
            elif d["do"] == "write":
                fresh.write_bytes(contents[d["digest"]])
            elif d["do"] == "zip":
                with zipfile.ZipFile(fresh, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                    for name, inside, *_ in d["inside"]:
                        z.write(space.real(name), inside)
                with zipfile.ZipFile(fresh) as z:          # originals may be cleared away next
                    if z.testzip() is not None or len(z.namelist()) != len(d["inside"]):
                        raise OSError(errno.EIO, "zip")
            journal.add(n=n, made=sha(fresh))          # so that after a power cut only this very file is taken for ours
            os.replace(fresh, target)
        finally:
            fresh.unlink(missing_ok=True)
    if die == "late":
        raise KeyboardInterrupt
    after = {}
    if target:
        info = target.stat()
        after = {"size": info.st_size, "mtime": info.st_mtime_ns} | ({"sha": sha(target)} if d["do"] in ("write", "zip") else {})
    journal.add(n=n, end=True, after=after)


def _untouched(path: Path, after: dict | None, ours: str = "") -> bool:
    """Is it still what this program left there? After a power cut there is no ``after``. Then the contents decide: whoever finds the
    place empty may have put a file of the same name there before the program was started again."""
    if after is None:
        return bool(ours) and sha(path) == ours
    info = path.stat()
    if info.st_size != after.get("size"):
        return False
    return info.st_mtime_ns == after.get("mtime") or "sha" in after and sha(path) == after["sha"]


def take_back(root: Path, journal: Journal) -> list[dict]:
    """The deeds backwards. Returns what could not be put back, with the reason and the place of the copy."""
    events = journal.events()
    begun = [e for e in events if e.get("begin")]
    after = {e["n"]: e["after"] for e in events if e.get("end")}
    made = {e["n"]: e["made"] for e in events if "made" in e}
    space, left, folders = Space(root), [], []
    journal.add(**{"is": "undoing"})

    def problem(code: str, name: str, kept: str = "") -> None:
        left.append({"code": code, "name": name, "kept": str(journal.folder / "kept" / kept) if kept else ""})
    for e in reversed(begun):
        folders += e.get("folders", [])
        kept, name = e.get("kept"), e["from"] or e["to"]
        try:
            source = space.real(e["from"]) if e["from"] else None
            if source and e.get("actual") and not source.exists():
                source = source.with_name(e["actual"])          # letter by letter as it was
            target = space.real(e["to"]) if e["to"] else None
            ended = after.get(e["n"])
            gone_on = bool(source and not source.exists())          # move and trash: did it happen at all?
            if e["do"] == "move":
                case_only = target.exists() and source.exists() and os.path.samefile(source, target)
                if not gone_on and not case_only:
                    if ended is not None:
                        problem("place_taken", e["from"], kept["file"])
                    continue
                if target.exists() and _untouched(target, ended, sha(journal.folder / "kept" / kept["file"]) if ended is None else ""):
                    os.replace(target, source)
                else:          # moved on or changed by a person since: theirs stays, the old one comes back beside it
                    if target.exists():
                        problem("changed_since", e["to"])
                    shutil.copy2(journal.folder / "kept" / kept["file"], source)
            elif e["do"] == "trash":
                if gone_on:
                    source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(journal.folder / "kept" / kept["file"], source)
                elif ended is not None:
                    problem("place_taken", e["from"], kept["file"])
            elif target.exists():
                if _untouched(target, ended, made.get(e["n"], "")):
                    target.unlink()
                elif ended is None and (e["n"] not in made and not e.get("replaced") or e.get("replaced") and sha(target) == sha(journal.folder / "kept" / e["replaced"]["file"])):
                    continue          # the deed never came to pass: what stands there is the old file, or somebody else's
                else:
                    problem("changed_since", e["to"], (e.get("replaced") or {}).get("file", ""))
                    continue
            if e.get("replaced") and not target.exists():
                shutil.copy2(journal.folder / "kept" / e["replaced"]["file"], target)
        except (OSError, AIError):
            problem("not_undone", name, (kept or {}).get("file", ""))
    for f in sorted(set(folders), key=len, reverse=True):
        try:
            space.real(f).rmdir()          # only empty ones go
        except (OSError, AIError):
            pass
    journal.add(**{"is": "undone"}, left=left)
    return left


def recover(folder: Path) -> list[dict] | None:
    """After a crash. None: there was nothing to take back."""
    journal = Journal(folder)
    if journal.state() not in ("running", "undoing"):
        return None
    root = next((e["root"] for e in journal.events() if "root" in e), "")
    return take_back(Path(root), journal) if root and Path(root).is_dir() else [{"code": "folder_not_there", "name": root, "kept": str(folder / "kept")}]
