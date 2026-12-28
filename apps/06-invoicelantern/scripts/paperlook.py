"""Makes a clean page look like a scan, a photo taken with a phone or a coarse black and white copy. Used for the samples only."""
import io
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
_L = {"light": 0, "normal": 1, "hard": 2}


def _jpeg(img, q):
    b = io.BytesIO(); img.convert("RGB").save(b, "JPEG", quality=int(q)); return Image.open(io.BytesIO(b.getvalue())).convert("RGB")


def _noise(img, rng, sigma):
    a = np.asarray(img).astype(np.float32); a += rng.normal(0, sigma, a.shape[:2])[..., None]; return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def scan(img, seed=0, level="normal"):
    rng, k = np.random.default_rng(seed), _L[level]
    img = img.convert("RGB")
    paper = np.array([255, 253, 248]) - rng.integers(0, 8 + 6 * k)
    a = np.asarray(img).astype(np.float32) / 255
    fade = 1 - [0, .12, .35][k] * rng.random()                          # weak toner
    a = 1 - (1 - a) * fade
    img = Image.fromarray((a * paper).clip(0, 255).astype(np.uint8))
    if k:                                                                # specks of dust, a streak of the scanner glass
        d = ImageDraw.Draw(img)
        for _ in range(int(rng.integers(5, 30 * k))):
            x, y, r = rng.integers(0, img.width), rng.integers(0, img.height), rng.random() * 2.5
            d.ellipse((x - r, y - r, x + r, y + r), fill=(90, 90, 90))
        if rng.random() < .3 * k:
            x = int(rng.integers(50, img.width - 50)); d.line((x, 0, x + int(rng.integers(-3, 4)), img.height), fill=(170, 170, 170), width=1)
    img = img.rotate(float(rng.uniform(-1, 1) * [.4, 1.5, 3.5][k]), resample=Image.BICUBIC, expand=False, fillcolor=(235, 235, 235))
    scale = [1, .8, .62][k]                                             # 200, 160, 124 dpi
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS).filter(ImageFilter.GaussianBlur([.3, .5, .8][k] * rng.uniform(.6, 1)))
    return _jpeg(_noise(img, rng, [2, 5, 9][k]), [88, 72, 45][k])


def _solve(dst, src):
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
    return np.linalg.solve(np.array(m, float), np.array([c for p in src for c in p], float))


def photo(img, seed=0, level="normal"):
    rng, k = np.random.default_rng(seed), _L[level]
    img = img.convert("RGB"); w, h = img.size
    W, H = int(w * 1.25), int(h * 1.18); ox, oy = (W - w) // 2, (H - h) // 2
    j = [.012, .03, .06][k] * w
    dst = [(ox + rng.uniform(-j, j), oy + rng.uniform(-j, j)), (ox + w + rng.uniform(-j, j), oy + rng.uniform(-j, j)), (ox + w + rng.uniform(-j, j), oy + h + rng.uniform(-j, j)), (ox + rng.uniform(-j, j), oy + h + rng.uniform(-j, j))]
    ang = np.deg2rad(rng.uniform(-1, 1) * [1, 4, 8][k]); c = np.array([W / 2, H / 2])
    R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]]); dst = [tuple(R @ (np.array(p) - c) + c) for p in dst]
    co = _solve(dst, [(0, 0), (w, 0), (w, h), (0, h)])
    page = img.transform((W, H), Image.PERSPECTIVE, co, Image.BICUBIC); mask = Image.new("L", (w, h), 255).transform((W, H), Image.PERSPECTIVE, co)
    desk = np.ones((H, W, 3), np.float32) * np.array([[120, 90, 62], [70, 74, 80], [176, 160, 140]][int(rng.integers(3))])
    desk += rng.normal(0, 6, (H, 1, 1)) + rng.normal(0, 4, (H, W, 1))
    a = np.where(np.asarray(mask)[..., None] > 127, np.asarray(page).astype(np.float32), desk)
    yy, xx = np.mgrid[0:H, 0:W]; t = rng.uniform(0, 2 * np.pi)
    light = 1 - [.08, .22, .42][k] * ((np.cos(t) * xx / W + np.sin(t) * yy / H) % 1.0 if k == 0 else (np.cos(t) * (xx / W - .5) + np.sin(t) * (yy / H - .5) + .5).clip(0, 1))
    a = a * light[..., None] * np.array([1, .98 - .02 * k, .95 - .05 * k])
    out = Image.fromarray(a.clip(0, 255).astype(np.uint8))
    s = [.95, .8, .62][k]; out = out.resize((int(W * s), int(H * s)), Image.LANCZOS).filter(ImageFilter.GaussianBlur([.4, .8, 1.2][k]))
    return _jpeg(_noise(out, rng, [3, 6, 10][k]), [90, 78, 60][k])


def copy(img, seed=0):
    rng = np.random.default_rng(seed)
    g = img.convert("L").rotate(float(rng.uniform(-.8, .8)), resample=Image.BICUBIC, fillcolor=255).resize((1728, int(img.height * 1728 / img.width * .5)), Image.LANCZOS)
    a = np.asarray(g).astype(np.float32) + rng.normal(0, 14, (g.height, g.width)); a = np.where(a > 150, 255, 0).astype(np.uint8)
    a[rng.random(a.shape) < .0008] = 0
    return Image.fromarray(a).resize((1728, int(img.height * 1728 / img.width)), Image.NEAREST)


def stamp(img, at, rows, size=30, seed=0, colour=(.86, .15, .15)):
    """A rubber stamp (RECEIVED, the day) that covers what is printed below it, as in real life."""
    rng = np.random.default_rng(seed); f = ImageFont.truetype(FONT, size)
    w, h = int(max(f.getlength(r) for r in rows) + size * 1.2), int(size * (1.25 * len(rows) + .7))
    s = Image.new("L", (w + size, h + size), 0); d = ImageDraw.Draw(s)
    d.rounded_rectangle((size // 2, size // 2, size // 2 + w, size // 2 + h), size // 4, outline=255, width=max(3, size // 9))
    for n, r in enumerate(rows):
        d.text((size // 2 + (w - f.getlength(r)) / 2, size * (.8 + 1.25 * n)), r, font=f, fill=255)
    a = np.asarray(s.rotate(float(rng.uniform(-6, 6)), resample=Image.BICUBIC, expand=True)).astype(np.float32) / 255
    a = a * (rng.random(a.shape) * .35 + .6)
    out = np.asarray(img.convert("RGB")).astype(np.float32).copy(); x, y = int(at[0]), int(at[1])
    part = out[y:y + a.shape[0], x:x + a.shape[1]]; a = a[:part.shape[0], :part.shape[1], None]
    out[y:y + a.shape[0], x:x + a.shape[1]] = part * (1 - a) + part * np.array(colour) * a
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))
