"""Takes the macros out of a workbook. The file is only read; nothing in it is started.

.xlsm/.xlsb/.xlam keep them in xl/vbaProject.bin, .xls in a storage of its own; both are compound files (MS-CFB) with
compressed text (MS-OVBA). .bas/.cls/.txt are the text that Excel exports.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

import olefile

from .ovba import decompress
from .vba import Module, parse

LIMIT = 40 * 1024 * 1024          # of one unpacked part
WORKBOOKS = (".xlsm", ".xltm", ".xlam", ".xlsb")
TEXTS = (".bas", ".cls", ".txt", ".vb")
KINDS = {".xls", ".xla", *WORKBOOKS, *TEXTS}
_EAST_ASIA = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_CODEPAGES = {65001: "utf-8", 10001: "cp932", 932: "cp932", 936: "gbk", 949: "cp949", 950: "cp950"}


class MacroFileError(Exception):
    """code: a key of the messages"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


@dataclass
class Macros:
    modules: list[Module] = field(default_factory=list)
    texts: dict[str, str] = field(default_factory=dict)          # module -> the text as the editor of Excel shows it
    sheets: dict[str, str] = field(default_factory=dict)            # code name -> sheet name
    buttons: list[dict] = field(default_factory=list)           # {sheet, label, macro}
    shortcuts: dict[str, str] = field(default_factory=dict)         # procedure -> key
    forms: list[str] = field(default_factory=list)
    locked: bool = False            # a password protects the code
    workbook: bool = False          # the cells can be read too (xlsm)
    region: str = "en-GB"           # the regional settings that the old PC probably had, see vba_runtime.REGIONS

    @property
    def lines(self) -> int:
        return sum(len(m.lines) for m in self.modules)


def _unzip(z: zipfile.ZipFile, name: str) -> bytes:
    if z.getinfo(name).file_size > LIMIT:
        raise MacroFileError("too_large")
    with z.open(name) as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise MacroFileError("too_large")
    return data


def read(path: Path) -> Macros:
    try:
        out = _read(path)
        # how dates are read and written depends on Windows, and the file does not say it. Japanese in the code or in the names of the sheets is a safe sign
        if _EAST_ASIA.search("".join([*out.texts.values(), *out.sheets.values()])):
            out.region = "ja-JP"
        return out
    except (struct.error, IndexError, KeyError, ValueError, OSError, RecursionError, UnicodeError) as exc:
        raise MacroFileError("broken", f"{type(exc).__name__}: {exc}") from exc


def _read(path: Path) -> Macros:
    end = path.suffix.lower()
    if end in TEXTS:
        return _from_text(path)
    data = path.read_bytes()
    out = Macros()
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                part = next((n for n in z.namelist() if n.lower().endswith("vbaproject.bin")), None)
                if part is None:
                    raise MacroFileError("no_macros")
                project = _unzip(z, part)
                out.sheets, out.buttons = _workbook_parts(z)
                out.workbook = end in (".xlsm", ".xltm")
        except zipfile.BadZipFile as exc:
            raise MacroFileError("broken", str(exc)) from exc
        _project(project, out)
    elif data[:8] == olefile.MAGIC:
        _project(data, out)
    else:
        raise MacroFileError("not_excel")
    if not any(m.procs for m in out.modules):
        raise MacroFileError("no_macros")
    return out


# -- text files -----------------------------------------------------------------------------------------------
def decode(data: bytes) -> str:
    """The file does not say its code page. Two East Asian characters next to each other do not happen by chance; everything else is Western"""
    for enc in ("utf-8-sig", "cp932", "gbk"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "utf-8-sig" or re.search(_EAST_ASIA.pattern + "{2}", text):
            return text
    return data.decode("cp1252", "replace")


def _from_text(path: Path) -> Macros:
    if path.stat().st_size > 5 * 1024 * 1024:
        raise MacroFileError("too_large")
    text = decode(path.read_bytes())
    out = Macros()
    name = re.search(r'^Attribute VB_Name = "(.+?)"', text, re.M)
    _add(out, name[1] if name else re.sub(r"\W", "_", path.stem) or "Module1", text, "class" if path.suffix.lower() == ".cls" else "standard")
    if not out.modules or not any(m.procs for m in out.modules):
        raise MacroFileError("no_macros")
    return out


def _add(out: Macros, name: str, text: str, kind: str) -> None:
    name = re.sub(r"\W", "_", name)[:60] or "Module"            # Excel allows nothing else; a made-up file could
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("VERSION "):
        text = re.sub(r"\AVERSION .*?\n(BEGIN.*?\nEND\n)?", "", text, count=1, flags=re.S)
    for proc, key in re.findall(r'^Attribute (\S+)\.VB_ProcData\.VB_Invoke_Func = "(.)\\n14"', text, re.M):
        if key != " ":
            out.shortcuts[proc] = ("Ctrl+Shift+" if key.isupper() else "Ctrl+") + key.upper()
    # the editor of Excel does not show these lines, and counts without them
    text = "\n".join(line for line in text.split("\n") if not line.startswith("Attribute ")).rstrip("\n") + "\n"
    if not text.strip():
        return
    module = parse(text, name)
    module.kind = kind
    out.modules.append(module)
    out.texts[name] = text


# -- vbaProject.bin -----------------------------------------------------------------------------------------------
def _project(data: bytes, out: Macros) -> None:
    try:
        ole = olefile.OleFileIO(io.BytesIO(data))
    except OSError as exc:
        raise MacroFileError("broken", str(exc)) from exc
    with ole:
        names = ole.listdir()
        if any(n[-1] == "EncryptedPackage" for n in names):
            raise MacroFileError("password")
        at = next((n[:-1] for n in names if len(n) >= 2 and n[-1].lower() == "dir" and n[-2].upper() == "VBA"), None)
        if at is None:
            raise MacroFileError("no_macros")

        def stream(*parts: str) -> bytes:
            where = [*at, *parts]
            if ole.get_size(where) > LIMIT:
                raise MacroFileError("too_large")
            return ole.openstream(where).read()
        try:
            directory = decompress(stream("dir"))
        except MacroFileError:
            raise
        except Exception as exc:  # noqa: BLE001 - damaged data inside an unknown file
            raise MacroFileError("broken", str(exc)) from exc
        page, modules = _directory(directory)
        top = at[:-1]
        project = ole.openstream([*top, "PROJECT"]).read().decode(page, "replace") if ole.exists([*top, "PROJECT"]) else ""
        out.locked = _locked(project)
        documents = {m.lower() for m in re.findall(r"^Document=([^/\r\n]+)", project, re.M)}
        out.forms = re.findall(r"^BaseClass=(.+?)\s*$", project, re.M)
        forms = {f.lower() for f in out.forms}
        for name, where, offset, is_class in modules:
            try:
                text = decompress(stream(where)[offset:]).decode(page, "replace")
            except MacroFileError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise MacroFileError("broken", f"{name}: {exc}") from exc
            low = name.lower()
            kind = "form" if low in forms else "workbook" if low in documents and _is_workbook(text) else "sheet" if low in documents else "class" if is_class else "standard"
            _add(out, name, text, kind)


def _is_workbook(text: str) -> bool:
    return "00020819-0000-0000-C000-000000000046" in text[:600]


def _directory(d: bytes) -> tuple[str, list[tuple[str, str, int, bool]]]:
    """The table of contents (MS-OVBA 2.3.4.2): (encoding, [(name, stream, offset of the text, is it a class)])"""
    at, page, modules, now = 0, "cp1252", [], {}
    while at + 6 <= len(d):
        kind, size = struct.unpack_from("<HI", d, at)
        at += 6
        if kind == 0x0009:          # version: the size field does not count the last two bytes
            size += 2
        body = d[at:at + size]
        at += size
        if kind == 0x0003:
            n = struct.unpack("<H", body)[0]
            page = _CODEPAGES.get(n, f"cp{n}")
            try:
                "".encode(page)
            except LookupError:
                page = "cp1252"
        elif kind == 0x0019:
            now = {"name": body.decode(page, "replace")}
        elif kind == 0x0047 and now:
            now["name"] = body.decode("utf-16-le", "replace")
        elif kind == 0x001A and now:
            now["stream"] = body.decode(page, "replace")
        elif kind == 0x0032 and now:
            now["stream"] = body.decode("utf-16-le", "replace")
        elif kind == 0x0031 and now:
            now["offset"] = struct.unpack("<I", body)[0]
        elif kind == 0x0022 and now:
            now["class"] = True
        elif kind == 0x002B and now:
            modules.append((now["name"], now.get("stream", now["name"]), now.get("offset", 0), now.get("class", False)))
            now = {}
    return page, modules


def _locked(project: str) -> bool:
    """Is there a password on the code? (DPB, MS-OVBA 2.4.3)"""
    m = re.search(r'^DPB="([0-9A-Fa-f]+)"', project, re.M)
    if not m:
        return False
    data = bytes.fromhex(m[1][:len(m[1]) // 2 * 2])
    if len(data) < 4:
        return False
    seed, version, key = data[0], data[1] ^ data[0], data[2] ^ data[0]
    if version != 2:
        return False
    clear, last, before, plain = [], data[2], data[1], key
    for b in data[3:]:
        plain, before, last = b ^ ((before + plain) & 0xFF), last, b
        clear.append(plain)
    skip = (seed & 6) // 2
    length = int.from_bytes(bytes(clear[skip:skip + 4]), "little")
    return length > 1


# -- the other parts of the workbook --------------------------------------------------------------------------------
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _xml(z: zipfile.ZipFile, name: str) -> ElementTree.Element | None:
    try:
        data = _unzip(z, name)
    except KeyError:
        return None
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data:
        return None
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError:
        return None


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    p = PurePosixPath(part)
    root = _xml(z, str(p.parent / "_rels" / (p.name + ".rels")))
    out = {}
    for r in root if root is not None else ():
        t = r.get("Target", "")
        if r.get("TargetMode") != "External":
            full = t.lstrip("/") if t.startswith("/") else str(p.parent / t)
            parts: list[str] = []
            for x in full.split("/"):
                parts = parts[:-1] if x == ".." else [*parts, x] if x != "." else parts
            out[r.get("Id", "")] = "/".join(parts)
    return out


def _workbook_parts(z: zipfile.ZipFile) -> tuple[dict[str, str], list[dict]]:
    """Code names of the sheets, and the buttons with the macro behind them"""
    book = _xml(z, "xl/workbook.xml")
    sheets, buttons = {}, []
    if book is None:
        return sheets, buttons
    rels = _rels(z, "xl/workbook.xml")
    for s in book.iter():
        if not s.tag.endswith("}sheet"):
            continue
        part = rels.get(s.get(_REL, ""), "")
        if not part or part not in z.namelist():
            continue
        name = s.get("name", "")
        root = _xml(z, part)
        pr = next((e for e in root if e.tag.endswith("}sheetPr")), None) if root is not None else None
        if pr is not None and pr.get("codeName"):
            sheets[pr.get("codeName")] = name
        for target in _rels(z, part).values():
            if "drawing" in target.lower() and target in z.namelist():
                buttons += _buttons(_unzip(z, target).decode("utf-8", "replace"), name)
    seen, unique = set(), []
    for b in buttons:
        k = (b["sheet"], b["macro"], b["label"])
        if k not in seen:
            seen.add(k)
            unique.append(b)
    return sheets, unique


def _buttons(xml: str, sheet: str) -> list[dict]:
    from html import unescape

    def label(part: str, tag: str) -> str:
        return re.sub(r"\s+", " ", unescape("".join(re.findall(tag, part, re.S)))).strip()

    def macro(s: str) -> str:
        return unescape(s).split("!")[-1].strip("'").split(".")[-1]
    out = []
    for shape in re.findall(r"<v:shape\b.*?</v:shape>", xml, re.S):          # buttons of the forms toolbar
        m = re.search(r"<x:FmlaMacro>(.*?)</x:FmlaMacro>", shape, re.S)
        if m:
            box = re.search(r"<v:textbox.*?</v:textbox>", shape, re.S)
            out.append({"sheet": sheet, "label": label(re.sub(r"<[^>]+>", "\0", box[0]), r"[^\0]+") if box else "", "macro": macro(m[1])})
    for shape in re.findall(r"<xdr:(?:sp|pic|grpSp)\b.*?</xdr:(?:sp|pic|grpSp)>", xml, re.S):          # drawn shapes
        m = re.search(r'\bmacro="([^"]+)"', shape)
        if m:
            out.append({"sheet": sheet, "label": label(shape, r"<a:t>(.*?)</a:t>"), "macro": macro(m[1])})
    return out
