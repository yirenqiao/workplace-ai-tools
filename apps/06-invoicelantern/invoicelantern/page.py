"""From a file to upright pages with their lines of text.

A PDF that was made by a program carries its characters: they are taken as they are. Everything else (scans, photos, faxes, PDFs that
only hold pictures) is read by ocr.py after the page has been cut out of the photo and turned upright.
"""
from __future__ import annotations

import io
import math
import unicodedata
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from PIL import Image, ImageOps

from ai_core.errors import AIError

from .ocr import HEIGHT, Char, Line, Reader, _hull, _spots

DPI = 200
MAX_PAGES = 60
MAX_PIXELS = 80_000_000
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@dataclass
class Page:
    image: Image.Image          # upright, this is what people see
    lines: list[Line]
    source: str                 # "text" = the characters of the PDF, "ocr"
    turned: int = 0
    seals: list | None = None          # where something is stamped in red


# ---------------------------------------------------------------- PDF
def _pdf_lines(page, height: float, scale: float) -> list[Line]:
    text = page.get_textpage()
    chars, bare = [], []
    for i in range(text.count_chars()):
        c = text.get_text_range(i, 1)
        if not c or not c.strip() or ord(c[0]) in (0xFFFE, 0xFFFF):
            continue
        left, bottom, right, top = text.get_charbox(i, loose=True)
        if right > left and top > bottom:
            chars.append((c, left * scale, (height - top) * scale, right * scale, (height - bottom) * scale))
            ink = text.get_charbox(i)
            bare.append(bottom == ink[1] or top == ink[3])
    text.close()
    chars = _level(chars, bare)
    rows: list[list] = []
    for c in sorted(_apart(chars), key=lambda c: (c[2] + c[4]) / 2):
        mid = (c[2] + c[4]) / 2
        near = next((r for r in reversed(rows[-6:]) if abs(mid - r[0]) < .3 * min(c[4] - c[2], r[1])), None)
        if near:
            near[2].append(c)
        else:
            rows.append([mid, c[4] - c[2], [c]])
    out = []
    for _, _, row in rows:
        row.sort(key=lambda c: c[1])
        part = [row[0]]
        for c in row[1:]:
            size = max(c[4] - c[2], part[-1][4] - part[-1][2])
            if c[1] - part[-1][3] > .75 * size or not .45 < (c[4] - c[2]) / (part[-1][4] - part[-1][2]) < 2.2:
                out.append(_from_chars(part))
                part = [c]
            elif c[0] != part[-1][0] or c[1] - part[-1][1] > .15 * size:          # bold letters are sometimes printed twice
                part.append(c)
        out.append(_from_chars(part))
    return out


def _level(chars: list, bare: list) -> list:
    """Every letter comes with the height of its line. Some fonts have none for a hyphen or a few letters: only the ink itself. "BO-897" would fall into three lines then, so these take the height of the letter beside them."""
    out = list(chars)
    for i, (c, x0, y0, x1, y1) in enumerate(chars):
        if not bare[i]:
            continue
        for j in (i - 1, i + 1, i - 2, i + 2):
            if not 0 <= j < len(chars) or bare[j]:
                continue
            _, a0, b0, a1, b1 = chars[j]
            h = b1 - b0
            if y1 - y0 < h and b0 - .1 * h <= y0 and y1 <= b1 + .1 * h and x0 - a1 < 1.6 * h and a0 - x1 < 1.6 * h:
                out[i] = (c, x0, b0, x1, b1)
                break
    return out


def _apart(chars: list) -> list:
    """Some fonts have one sign for tt, ti or ff (Calibri and Carlito do). Both letters come with the same box then: each of them gets its part of it."""
    out, n, usual = [], 0, {}
    for a, c, b in zip([None, *chars], chars, [*chars[1:], None]):          # how wide a letter is that stands alone
        if (a is None or a[1:] != c[1:]) and (b is None or b[1:] != c[1:]):
            usual.setdefault(c[0], (c[3] - c[1]) / (c[4] - c[2]))
    while n < len(chars):
        m = n + 1
        while m < len(chars) and chars[m][1:] == chars[n][1:]:
            m += 1
        run, (_, x0, y0, x1, y1) = chars[n:m], chars[n]
        if len(run) > 1 and len({c[0] for c in run}) == 1 and (x1 - x0) / (y1 - y0) < 1.4 * usual.get(run[0][0], .3):          # the same letter twice, no wider than one: it is only printed twice, to look bold
            run = run[:1]
        step = (x1 - x0) / len(run)
        out += [(c[0], x0 + k * step, y0, x0 + (k + 1) * step, y1) for k, c in enumerate(run)]
        n = m
    return out


def _from_chars(part: list) -> Line:
    """The spaces are put in by the gaps between the letters: some programs write none, others write them somewhere else. In letters that are
    set wide apart ("I N V O I C E") only a gap that is wider than the usual one is a space."""
    left, right = part[0][1], part[-1][3]
    box = (left, min(c[2] for c in part), right, max(c[4] for c in part))
    size, gaps = box[3] - box[1], [b[1] - a[3] for a, b in zip(part, part[1:])]
    space = max(0., sorted(gaps)[len(gaps) // 2] if len(gaps) > 2 else 0.) + .13 * size
    chars = []
    for n, c in enumerate(part):
        if n and gaps[n - 1] > space:
            chars.append(Char(" ", 1., [], ((part[n - 1][3] + c[1]) / 2 - left) / max(1, right - left)))
        chars.append(Char(c[0], 1., [], ((c[1] + c[3]) / 2 - left) / max(1, right - left)))
    return Line("".join(c.text for c in chars), 1., box, chars)


def _is_scan(page) -> bool:
    """A scanner PDF is one big picture. Text that some other program has put behind it is not trusted."""
    w, h = page.get_size()
    for obj in page.get_objects(max_depth=2):
        if obj.type == 3:           # picture
            left, bottom, right, top = obj.get_bounds() if hasattr(obj, "get_bounds") else obj.get_pos()
            if (right - left) * (top - bottom) > .6 * w * h:
                return True
    return False


# ---------------------------------------------------------------- pictures
def _sheet(img: Image.Image) -> list | None:
    """The four corners of a sheet of paper that lies on a darker table, or None."""
    scale = 240 / max(img.size)
    small = np.asarray(img.convert("L").resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.BILINEAR), float)
    edge = np.concatenate([small[:4].ravel(), small[-4:].ravel(), small[:, :4].ravel(), small[:, -4:].ravel()])
    hist = np.histogram(small, 256, (0, 256))[0].astype(float)
    total, below, best, cut = hist.sum(), 0., 0., 128
    weights = np.arange(256) * hist
    for t in range(1, 256):             # Otsu
        below += hist[t - 1]
        if 0 < below < total:
            a, b = weights[:t].sum() / below, weights[t:].sum() / (total - below)
            if below * (total - below) * (a - b) ** 2 > best:
                best, cut = below * (total - below) * (a - b) ** 2, t
    if np.median(edge) >= cut:          # the border is as bright as the paper: a scan
        return None
    spots = _spots(small >= cut)
    spot = max(spots, key=lambda s: np.ptp(s[:, 0]) * np.ptp(s[:, 1]), default=None)
    if spot is None:
        return None
    hull = _hull(spot.astype(float))
    while len(hull) > 16:               # drops the corner that changes the shape least
        a, b, c = np.roll(hull, 1, 0), hull, np.roll(hull, -1, 0)
        hull = np.delete(hull, np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]).argmin(), 0)

    def area(p):
        return abs(np.dot(p[:, 0], np.roll(p[:, 1], 1)) - np.dot(p[:, 1], np.roll(p[:, 0], 1))) / 2
    quad = max((hull[list(k)] for k in combinations(range(len(hull)), 4)), key=area, default=None)
    if quad is None or not .25 * small.size < area(quad) < .97 * small.size or area(quad) < .9 * area(hull):
        return None
    quad = quad / scale
    s, d = quad.sum(1), quad[:, 1] - quad[:, 0]
    corners = [quad[s.argmin()], quad[d.argmin()], quad[s.argmax()], quad[d.argmax()]]
    return corners if len({tuple(c) for c in corners}) == 4 else None


def _flatten(img: Image.Image, corners: list) -> Image.Image:
    (a, b, c, d) = corners
    w, h = round(max(math.dist(a, b), math.dist(d, c))), round(max(math.dist(a, d), math.dist(b, c)))
    rows, right = [], []
    for (x, y), (u, v) in zip(((0, 0), (w, 0), (w, h), (0, h)), corners):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        right += [u, v]
    return img.transform((w, h), Image.PERSPECTIVE, np.linalg.solve(np.array(rows, float), np.array(right, float)), Image.BICUBIC)


def _without_seal(img: Image.Image) -> tuple[Image.Image | None, np.ndarray | None]:
    """A red stamp (RECEIVED, PAID) over black letters disappears when only the red light is looked at: black stays dark there, red becomes as
    bright as the paper. Returns that picture and where the red is."""
    a = np.asarray(img, np.int16)
    more = a[..., 0] - np.maximum(a[..., 1], a[..., 2])
    red = (more > 35) & (a[..., 0] > 110)
    if red.mean() < .0004:
        return None, None
    light = a[..., 0] + np.where(more > 12, .8 * more, 0)          # the faint shadow that is left of the stamp goes up to the paper
    grey = Image.fromarray(np.minimum(light, max(200., float(np.percentile(a[::8, ::8, 0], 70)))).astype(np.uint8)).convert("RGB")
    return grey, red


def upright(img: Image.Image, reader: Reader) -> tuple[Image.Image, int]:
    corners = _sheet(img)
    if corners:
        img = _flatten(img, corners)
    turn, sure = reader.turned(img)
    if turn and sure > .6:
        img = img.rotate({90: 90, 180: 180, 270: 270}[turn], expand=True)
    return img, turn if sure > .6 else 0


def read_picture(img: Image.Image, reader: Reader) -> Page:
    img = ImageOps.exif_transpose(img).convert("RGB")
    if max(img.size) > 3400:
        img.thumbnail((3400, 3400), Image.LANCZOS)
    img, turned = upright(img, reader)
    if max(img.size) < 1300 and min(img.size) > 40:
        k = 1300 / max(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    spots = reader.find(img)
    long = [(s[4], s[2]) for s in spots if s[2] > 4 * s[3] and abs(s[4]) < .3]
    if long:            # the angle that most of the text has
        angles, weights = np.array(long).T
        order = angles.argsort()
        skew = float(angles[order][np.searchsorted(weights[order].cumsum(), weights.sum() / 2)])
        if abs(skew) > .003:
            img = img.rotate(math.degrees(skew), Image.BICUBIC, fillcolor=tuple(int(x) for x in np.median(np.asarray(img)[::20, ::20].reshape(-1, 3), 0)))
            spots = reader.find(img)
    grey, red = _without_seal(img)
    pieces = []
    middle = float(np.median([s[3] for s in spots])) if spots else 1.
    for s in spots:
        source = img
        if grey is not None:
            x0, y0, x1, y1 = _around(s, img.size)
            part = red[y0:y1, x0:x1]
            if part.size and part.mean() > .004:
                dark = np.asarray(grey.crop((x0, y0, x1, y1)).convert("L"), float)
                if (dark < np.percentile(dark, 85) - 70).mean() > .035:          # there are black letters as well
                    source = grey
        pieces.append(_turned(source, s) if _is_vertical(s, middle) else reader.cut(source, s))
    lines = []
    for s, (text, sure, chars) in zip(spots, reader.read(pieces)):
        if text.strip():
            x, y, w, h, a = s[:5]
            lines.append(Line(text, sure, (x - w / 2, y - h / 2, x + w / 2, y + h / 2), chars))
    seals = []
    if red is not None:
        small = red[:red.shape[0] // 8 * 8, :red.shape[1] // 8 * 8].reshape(red.shape[0] // 8, 8, -1, 8).mean((1, 3)) > .08
        for spot in _spots(small):
            (x0, y0), (x1, y1) = spot.min(0) * 8, spot.max(0) * 8
            if x1 - x0 > 40 and y1 - y0 > 40:
                seals.append((float(x0), float(y0), float(x1), float(y1)))
    return Page(img, lines, "ocr", turned, seals)


def _is_vertical(s: tuple, middle: float) -> bool:
    return s[3] > 3.2 * s[2] and s[3] > 2.6 * middle


def _turned(img: Image.Image, s: tuple) -> Image.Image:
    """Small print that runs up the margin."""
    strip = img.crop(_around(s, img.size)).rotate(-90, expand=True)
    return strip.resize((max(8, round(strip.width * HEIGHT / strip.height)), HEIGHT), Image.BICUBIC)


def _around(s: tuple, size: tuple) -> tuple[int, int, int, int]:
    x, y, w, h, a = s[:5]
    dx, dy = (w * abs(math.cos(a)) + h * abs(math.sin(a))) / 2, (w * abs(math.sin(a)) + h * abs(math.cos(a))) / 2
    return max(0, int(x - dx)), max(0, int(y - dy)), min(size[0], int(x + dx) + 1), min(size[1], int(y + dy) + 1)


# ---------------------------------------------------------------- files
def load(name: str, raw: bytes, reader: Reader, progress=None) -> list[Page]:
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if not raw:
        raise AIError("doc_empty")
    if suffix == ".pdf" or raw[:5] == b"%PDF-":
        return _load_pdf(raw, reader, progress)
    if suffix not in PICTURES:
        raise AIError("doc_type", types="PDF, JPEG, PNG, TIFF, WebP")
    try:
        img = Image.open(io.BytesIO(raw))
        frames = min(getattr(img, "n_frames", 1), MAX_PAGES)
        out = []
        for k in range(frames):
            img.seek(k)
            out.append(read_picture(img.copy(), reader))
            if progress:
                progress(k + 1, frames)
        return out
    except Image.DecompressionBombError as exc:
        raise AIError("doc_too_big", mb=30) from exc
    except (OSError, SyntaxError, ValueError, EOFError) as exc:
        raise AIError("doc_broken") from exc


def _load_pdf(raw: bytes, reader: Reader, progress=None) -> list[Page]:
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(raw)
    except pdfium.PdfiumError as exc:
        raise AIError("doc_locked" if "password" in str(exc).lower() else "doc_broken") from exc
    try:
        if len(doc) > MAX_PAGES:
            raise AIError("doc_too_long", n=MAX_PAGES)
        out = []
        for k, page in enumerate(doc):
            w, h = page.get_size()
            scale = min(DPI / 72, (MAX_PIXELS / 4 / max(1, w * h)) ** .5)
            image = page.render(scale=scale).to_pil().convert("RGB")
            lines = [] if _is_scan(page) else _pdf_lines(page, h, scale)
            letters = "".join(x.text for x in lines)
            readable = sum(unicodedata.category(c)[0] in "LNPSZ" for c in letters)
            if len(letters) > 40 and readable > .97 * len(letters):
                out.append(Page(image, lines, "text"))
            else:
                out.append(read_picture(image, reader))
            page.close()
            if progress:
                progress(k + 1, len(doc))
        return out
    finally:
        doc.close()


def peek(pages: list[Page], reader: Reader):
    """Reads a small field of a page again, for example an empty field of a table. Returns a function (page, box) -> Piece or None."""
    from .words import Piece

    def look(n: int, box: tuple):
        page = pages[n]
        if page.source != "ocr":
            return None
        x0, y0, x1, y1 = max(0, int(box[0])), max(0, int(box[1])), min(page.image.width, int(box[2])), min(page.image.height, int(box[3]))
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        grey = np.asarray(page.image.crop((x0, y0, x1, y1)).convert("L"), float)
        paper = np.percentile(grey, 80)
        ink = grey < paper - 60
        ink[:, ink.mean(0) > .8] = False            # the lines of the table
        ink[ink.mean(1) > .6, :] = False
        cols, rows = np.nonzero(ink.sum(0) >= 2)[0], np.nonzero(ink.any(1))[0]
        if len(cols) == 0 or len(rows) < 6:
            return None
        pad = (y1 - y0) * .25
        a, b = max(0., x0 + cols[0] - pad), min(page.image.width, x0 + cols[-1] + pad)
        cut = page.image.crop((int(a), y0, int(b), y1))
        cut = cut.resize((max(8, round(cut.width * 48 / cut.height)), 48), Image.BICUBIC)
        text, sure, chars = reader.read([cut])[0]
        return Piece(n, (a, y0, b, y1), chars, "ocr") if text.strip() and sure > .5 else None
    return look
