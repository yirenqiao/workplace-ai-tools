"""Reads the characters of a picture: PP-OCRv6 (Apache-2.0) on ONNX Runtime, without OpenCV and without a graphics card.

find the lines (a map of where text is -> boxes) -> turn the page upright -> read every line, keeping for every character how sure the
model is and what else it might be. The alternatives are used later: a digit that is hard to read is checked against the sums.
"""
from __future__ import annotations

import math
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

LONG_SIDE = 1920          # the page is searched at this size; the lines are cut out of the original
HEIGHT = 48


@dataclass
class Char:
    text: str
    sure: float
    other: list[tuple[str, float]]          # what else it might be, best first
    x: float                                # where it stands in the line, 0 .. 1


@dataclass
class Line:
    text: str
    sure: float
    box: tuple[float, float, float, float]          # left, top, right, bottom on the upright page
    chars: list[Char] = field(default_factory=list)
    quad: list | None = None                        # the corners on the picture that was read

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]


def _latin(c: str) -> float:
    """The model knows 50 languages. On a paper in English only the letters of western Europe and the usual signs are possible, and an accent is only
    believed when the model is clearly for it: specks of dust turn c into ç."""
    try:
        return 1. if c in ("", "₹") else float(bool(c.encode("cp1252"))) * (.4 if c.isalpha() and ord(c[0]) > 191 else 1.)
    except UnicodeEncodeError:
        return 0.


# ---------------------------------------------------------------- geometry
def _hull(points: np.ndarray) -> np.ndarray:
    pts = points[np.lexsort((points[:, 1], points[:, 0]))]
    if len(pts) < 3:
        return pts

    def half(ps):
        out: list = []
        for p in ps:
            while len(out) >= 2 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return np.array(half(pts) + half(pts[::-1]))


def _rect(points: np.ndarray) -> tuple[float, float, float, float, float]:
    """The smallest turned rectangle around the points: centre x, centre y, length along the text, height, angle."""
    hull = _hull(points.astype(float))
    if len(hull) < 3:
        lo, hi = points.min(0), points.max(0)
        return (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, max(1., hi[0] - lo[0]), max(1., hi[1] - lo[1]), 0.
    best = None
    edges = np.roll(hull, -1, 0) - hull
    for angle in np.unique(np.round(np.arctan2(edges[:, 1], edges[:, 0]) % (math.pi / 2), 4)):
        c, s = math.cos(angle), math.sin(angle)
        u, v = hull @ (c, s), hull @ (-s, c)
        w, h = np.ptp(u), np.ptp(v)
        if best is None or w * h < best[0]:
            mu, mv = (u.max() + u.min()) / 2, (v.max() + v.min()) / 2
            best = (w * h, mu * c - mv * s, mu * s + mv * c, w, h, angle)
    _, x, y, w, h, a = best
    if a > math.pi / 4:         # the page stands upright: a narrow box is a single digit, not a line that runs downwards
        w, h, a = h, w, a - math.pi / 2
    return x, y, max(w, 1.), max(h, 1.), a


def _spots(mask: np.ndarray) -> list[np.ndarray]:
    """Connected areas of a map, each as the end points of its horizontal runs [(x, y), ...]."""
    parent: list[int] = []

    def top(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    runs, before = [], []
    padded = np.pad(mask.astype(np.int8), ((0, 0), (1, 1)))
    ys, xs = np.nonzero(np.diff(padded, axis=1))
    start = 0
    for y in np.unique(ys):
        end = np.searchsorted(ys, y, "right")
        now = []
        for a, b in xs[start:end].reshape(-1, 2).tolist():
            me = len(parent)
            parent.append(me)
            for row, c, d, other in before:
                if row == y - 1 and c <= b and a <= d:
                    x, z = top(me), top(other)
                    parent[max(x, z)] = min(x, z)
            now.append((int(y), a, b, me))
            runs.append((int(y), a, b, me))
        before, start = now, end
    groups: dict[int, list] = {}
    for y, a, b, i in runs:
        groups.setdefault(top(i), []).extend(((a, y), (b, y), (a, y + 1), (b, y + 1)))
    return [np.array(g) for g in groups.values()]


def _corners(x, y, w, h, a) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([(x + dx * w / 2 * c - dy * h / 2 * s, y + dx * w / 2 * s + dy * h / 2 * c) for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


# ---------------------------------------------------------------- the models
class Reader:
    """Loads the models once. Every call may come from another thread."""

    def __init__(self, folder: Path, det: str = "det.onnx", rec: str = "rec.onnx", letters: str = "rec.yml", ori: str = "ori.onnx", threads: int | None = None):
        import onnxruntime as ort

        from .models import letters as listed
        options = ort.SessionOptions()
        options.log_severity_level = 3
        options.intra_op_num_threads = threads or max(1, min(8, (os.cpu_count() or 2)))
        self._new = lambda name: ort.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"])
        self.det, self.rec, self.ori = self._new(det), self._new(rec), self._new(ori)
        self.letters = ["", *listed((folder / letters).read_text(encoding="utf-8")), " "]
        self.weight = np.array([_latin(c) for c in self.letters], np.float32)
        self._lock = threading.Lock()

    # -- where is text? --------------------------------------------------------------------------
    def find(self, img: Image.Image, long_side: int = LONG_SIDE) -> list[tuple]:
        """[(centre x, centre y, length, height, angle, how sure)] in pixels of the picture."""
        scale = min(1.0, long_side / max(img.size))
        w, h = (max(32, round(s * scale / 32) * 32) for s in img.size)
        a = np.asarray(img.convert("RGB").resize((w, h), Image.BILINEAR), np.float32)[..., ::-1] / 255
        a = (a - (.485, .456, .406)) / (.229, .224, .225)
        prob = self.det.run(None, {"x": a.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
        fx, fy, out = img.width / w, img.height / h, []
        for spot in _spots(prob > .2):
            x0, y0 = spot.min(0)
            x1, y1 = spot.max(0)
            if x1 - x0 < 4 or y1 - y0 < 4:
                continue
            part = prob[y0:y1, x0:x1]
            sure = float(part[part > .2].mean())
            if sure < .45:
                continue
            x, y, rw, rh, angle = _rect(spot)
            grow = rw * rh * 1.4 / (2 * (rw + rh))          # the map shows the core of a line: it is grown to the whole line
            out.append((x * fx, y * fy, (rw + 2 * grow) * fx, (rh + 2 * grow) * fy, angle, sure))
        return out

    def turned(self, img: Image.Image) -> tuple[int, float]:
        """By how many degrees the page has to be turned to stand upright: 0, 90, 180 or 270, and how sure that is."""
        scale = 256 / min(img.size)
        small = img.convert("RGB").resize((round(img.width * scale), round(img.height * scale)), Image.BILINEAR)
        left, top = (small.width - 224) // 2, (small.height - 224) // 2
        a = np.asarray(small.crop((left, top, left + 224, top + 224)), np.float32)[..., ::-1] / 255
        a = (a - (.485, .456, .406)) / (.229, .224, .225)
        p = self.ori.run(None, {"x": a.transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
        return int(p.argmax()) * 90, float(p.max())

    # -- what does it say? --------------------------------------------------------------------------
    @staticmethod
    def cut(img: Image.Image, spot: tuple) -> Image.Image:
        x, y, w, h, a = spot[:5]
        q = _corners(x, y, w, h, a)
        height = HEIGHT
        width = max(8, round(w * height / h))
        c, s = math.cos(a), math.sin(a)
        return img.transform((width, height), Image.AFFINE, (w / width * c, -h / height * s, q[0][0], w / width * s, h / height * c, q[0][1]), Image.BICUBIC)

    def read(self, pieces: list[Image.Image], batch: int = 8) -> list[tuple[str, float, list[Char]]]:
        out: list = [None] * len(pieces)
        order = sorted(range(len(pieces)), key=lambda i: pieces[i].width)
        for k in range(0, len(order), batch):
            part = order[k:k + batch]
            width = max(64, math.ceil(max(pieces[i].width for i in part) / 8) * 8)
            x = np.zeros((len(part), 3, HEIGHT, width), np.float32)
            for n, i in enumerate(part):
                a = np.asarray(pieces[i].convert("RGB"), np.float32)[..., ::-1]
                x[n, :, :, :a.shape[1]] = (a / 127.5 - 1).transpose(2, 0, 1)
            with self._lock:
                y = self.rec.run(None, {"x": x})[0]
            for n, i in enumerate(part):
                out[i] = self._decode(y[n], width / pieces[i].width)
        return out

    def _decode(self, y: np.ndarray, stretch: float) -> tuple[str, float, list[Char]]:
        best = (y * self.weight).argmax(1)
        chars, steps = [], len(best)
        start = 0
        for t in range(1, steps + 1):
            if t < steps and best[t] == best[start]:
                continue
            if best[start]:
                peak = start + int(y[start:t, best[start]].argmax())
                row = y[start:t].max(0) * (self.weight > 0)
                near = np.argpartition(row, -6)[-6:]
                other = sorted(((self.letters[i], float(row[i])) for i in near if i != best[start] and i != 0 and row[i] > 1e-4), key=lambda p: -p[1])
                chars.append(Char(self.letters[best[start]], float(y[peak, best[start]]), other[:4], min(1., (peak + .5) / steps * stretch)))
            start = t
        return "".join(c.text for c in chars), float(np.mean([c.sure for c in chars])) if chars else 0., chars
