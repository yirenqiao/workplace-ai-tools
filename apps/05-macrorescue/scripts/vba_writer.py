"""Writes xl/vbaProject.bin from macro text, for the sample workbooks and the tests. Not part of the application.

The layout follows MS-OVBA and MS-CFB and was compared with a file made by Excel. The compiled code is left out
(version 0xFFFF in _VBA_PROJECT), so that Excel compiles the text itself.
"""
from __future__ import annotations

import struct

from macrorescue.ovba import compress

WORKBOOK, SHEET = "0{00020819-0000-0000-C000-000000000046}", "0{00020820-0000-0000-C000-000000000046}"
_END, _FREE, _FAT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD


def _record(kind: int, body: bytes = b"") -> bytes:
    return struct.pack("<HI", kind, len(body)) + body


def project(modules: list[tuple[str, str, str]], page: int = 1252) -> bytes:
    """modules: [(name, standard | workbook | sheet, text)]"""
    enc = f"cp{page}"
    streams: dict[str, bytes] = {}
    d = _record(0x01, struct.pack("<I", 1)) + _record(0x02, struct.pack("<I", 0x409)) + _record(0x14, struct.pack("<I", 0x409)) + _record(0x03, struct.pack("<H", page)) + _record(0x04, b"VBAProject") + _record(0x05) + _record(0x40)
    d += _record(0x06) + _record(0x3D) + _record(0x07, bytes(4)) + _record(0x08, bytes(4)) + struct.pack("<HIIH", 0x09, 4, 0x52671F51, 0x20) + _record(0x0C) + _record(0x3C)
    lib = rb"*\G{00020430-0000-0000-C000-000000000046}#2.0#0#C:\Windows\System32\stdole2.tlb#OLE Automation"
    d += _record(0x16, b"stdole") + _record(0x3E, "stdole".encode("utf-16-le")) + _record(0x0D, struct.pack("<I", len(lib)) + lib + bytes(6))
    d += _record(0x0F, struct.pack("<H", len(modules))) + _record(0x13, b"\xff\xff")
    for name, kind, text in modules:
        attributes = [f'Attribute VB_Name = "{name}"']
        if kind != "standard":
            attributes += [f'Attribute VB_Base = "{WORKBOOK if kind == "workbook" else SHEET}"', "Attribute VB_GlobalNameSpace = False", "Attribute VB_Creatable = False", "Attribute VB_PredeclaredId = True", "Attribute VB_Exposed = True", "Attribute VB_TemplateDerived = False", "Attribute VB_Customizable = True"]
        whole = "\r\n".join([*attributes, *text.strip("\n").split("\n")]) + "\r\n"
        streams["VBA/" + name] = compress(whole.encode(enc))
        n, u = name.encode(enc), name.encode("utf-16-le")
        d += _record(0x19, n) + _record(0x47, u) + _record(0x1A, n) + _record(0x32, u) + _record(0x1C) + _record(0x48) + _record(0x31, bytes(4)) + _record(0x1E, bytes(4)) + _record(0x2C, b"\xff\xff") + _record(0x21 if kind == "standard" else 0x22) + _record(0x2B)
    d += _record(0x10)
    streams["VBA/dir"] = compress(d)
    streams["VBA/_VBA_PROJECT"] = b"\xcc\x61\xff\xff\x00\x00\x00"
    lines = ['ID="{8D807122-0657-42C8-BC6F-4B5FD08031C9}"', *(f"{'Module' if k == 'standard' else 'Document'}={n}{'' if k == 'standard' else '/&H00000000'}" for n, k, _ in modules), 'Name="VBAProject"', 'HelpContextID="0"', 'VersionCompatible32="393222000"', 'CMG="DBD966ECE4F0E4F0E4F0E4F0"', 'DPB="5557E86E18E919E919E9"', 'GC="CFCD72F0961011111111EE"', "",
             "[Host Extender Info]", "&H00000001={3832D640-CF90-11CF-8E43-00A0C911005A};VBE;&H00000000", "", "[Workspace]", *(f"{n}=0, 0, 0, 0, C" for n, _, _ in modules), ""]
    streams["PROJECT"] = "\r\n".join(lines).encode(enc)
    streams["PROJECTwm"] = b"".join(n.encode(enc) + b"\0" + n.encode("utf-16-le") + b"\0\0" for n, _, _ in modules) + b"\0\0"
    return compound_file(streams)


def compound_file(streams: dict[str, bytes]) -> bytes:
    """A compound file with one level of folders (names with a slash)"""
    folders = sorted({n.split("/")[0] for n in streams if "/" in n})
    entries = [["Root Entry", 5, b"", []]]
    for f in folders:
        entries.append([f, 1, b"", []])
        entries[0][3].append(len(entries) - 1)
    for n, data in streams.items():
        entries.append([n.split("/")[-1], 2, data, []])
        entries[1 + folders.index(n.split("/")[0]) if "/" in n else 0][3].append(len(entries) - 1)
    sectors: list[bytes] = []
    fat: list[int] = []

    def store(data: bytes) -> int:
        """Puts data into sectors and returns the first one"""
        if not data:
            return _END
        first = len(sectors)
        parts = [data[i:i + 512].ljust(512, b"\0") for i in range(0, len(data), 512)]
        for i, p in enumerate(parts):
            sectors.append(p)
            fat.append(first + i + 1 if i + 1 < len(parts) else _END)
        return first
    mini, minifat, start = b"", [], {}
    for i, (_, kind, data, _) in enumerate(entries):
        if kind == 2 and 0 < len(data) < 4096:
            start[i] = len(minifat)
            n = -(-len(data) // 64)
            minifat += [len(minifat) + k + 1 for k in range(n - 1)] + [_END]
            mini += data.ljust(n * 64, b"\0")
        elif kind == 2:
            start[i] = store(data)
    start[0] = store(mini)
    mini_at = store(b"".join(struct.pack("<I", x) for x in minifat).ljust(-(-len(minifat) * 4 // 512) * 512, b"\xff"))
    left, right, child = ({} for _ in range(3))

    def tree(ids: list[int]) -> int:
        """A balanced search tree in the order of the format: short names first, then by capital letters"""
        if not ids:
            return _FREE
        m = len(ids) // 2
        left[ids[m]], right[ids[m]] = tree(ids[:m]), tree(ids[m + 1:])
        return ids[m]
    for i, e in enumerate(entries):
        child[i] = tree(sorted(e[3], key=lambda k: (len(entries[k][0]), entries[k][0].upper())))
    directory = b""
    for i, (name, kind, data, _) in enumerate(entries):
        u = name.encode("utf-16-le") + b"\0\0"
        size = len(mini) if i == 0 else len(data)
        directory += u.ljust(64, b"\0") + struct.pack("<HBBIII", len(u), kind, 1, left.get(i, _FREE), right.get(i, _FREE), child[i]) + bytes(16 + 4 + 16) + struct.pack("<IQ", start.get(i, 0 if kind == 1 else _END), size)
    while len(directory) % 512:
        directory += bytes(68) + struct.pack("<III", _FREE, _FREE, _FREE) + bytes(48)
    dir_at = store(directory)
    n_fat = 1
    while len(sectors) + n_fat > n_fat * 128:
        n_fat += 1
    fat_at = len(sectors)
    table = [*fat, *([_FAT] * n_fat)]
    table += [_FREE] * (n_fat * 128 - len(table))
    header = bytes.fromhex("D0CF11E0A1B11AE1") + bytes(16) + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + bytes(6) + struct.pack("<IIIIIIIII", 0, n_fat, dir_at, 0, 4096, mini_at, -(-len(minifat) * 4 // 512), _END, 0)
    header += b"".join(struct.pack("<I", fat_at + i if i < n_fat else _FREE) for i in range(109))
    return header + b"".join(sectors) + b"".join(struct.pack("<I", x) for x in table)
