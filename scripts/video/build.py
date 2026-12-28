"""Builds the promo video from real footage: one template, three languages.

    python scripts/video/build.py <app>/video <work folder> [ja zh en]

The work folder holds raw/ (film.py, stills.py), audio/ (voice.py) and gsap.min.js. Rendering: HyperFrames.
"""
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

HERE, WORK = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
RAW, FPS = WORK / "raw", 30
LINES = json.loads((HERE / "lines.json").read_text(encoding="utf-8"))
TEXT = json.loads((HERE / "text.json").read_text(encoding="utf-8"))
FONT = {"ja": "Noto Sans CJK JP", "zh": "Noto Sans CJK SC", "en": "Noto Sans CJK JP"}


def seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def scenes() -> tuple[dict, float]:
    at, out = 0.0, {}
    for line in LINES:
        voice = seconds(WORK / "audio" / f"{line['id']}.wav")
        length = round(voice + line.get("tail", 1.7 if line is LINES[-1] else 0.5), 2)
        out[line["id"]] = {"start": round(at, 2), "voice": round(voice, 2), "length": length}
        at += length
    return out, round(at, 2)


def ask_clip() -> dict:
    """Screencast frames -> 30 fps film. Waiting is played faster (and labelled so on screen)."""
    data = json.loads((RAW / "ask.json").read_text())
    marks, frames = data["marks"], data["frames"]
    t0 = marks["start"]
    wait = marks["done"] - marks["send"]
    speed = [(0, marks["send"] - t0, marks.get("typing", 1.2)), (marks["send"] - t0, marks["done"] - t0, max(1.0, wait / marks.get("wait", 3.3))), (marks["done"] - t0, 1e9, 1.0)]

    def film_time(t: float) -> float:
        total = 0.0
        for a, b, s in speed:
            if t > a:
                total += (min(t, b) - a) / s
        return total
    times = [max(0.0, film_time(t - t0)) for t, _ in frames]
    end, listing, i = film_time(marks["end"] - t0) + 4, [], 0
    for n in range(int(end * FPS)):
        while i + 1 < len(times) and times[i + 1] <= n / FPS:
            i += 1
        listing.append(f"file '{RAW}/ask/{frames[i][1]:05d}.jpg'\nduration {1 / FPS:.6f}")
    (WORK / "ask.txt").write_text("\n".join(listing))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(WORK / "ask.txt"), "-r", str(FPS), "-c:v", "libx264",
                    "-crf", "12", "-pix_fmt", "yuv420p", "-g", "15", str(WORK / "ask.mp4")], check=True)
    return {k: round(film_time(marks[k] - t0), 2) for k in ("type", "send", "done", "cite")}


def main() -> None:
    plan, total = scenes()
    cues = ask_clip()
    boxes = json.loads((RAW / "boxes.json").read_text()) | {"ask": json.loads((RAW / "ask.json").read_text())["marks"]["boxes"]}
    template = (HERE / "template.html").read_text(encoding="utf-8")
    for lang in sys.argv[3:] or ["ja", "zh", "en"]:
        out = WORK / f"film_{lang}"
        assets = out / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        for f in [*RAW.glob("*.png"), WORK / "ask.mp4", WORK / "gsap.min.js", *(WORK / "audio").glob("*.wav")]:
            shutil.copy(f, assets / f.name)
        audio = "\n".join(f'<audio id="v-{k}" src="assets/{k}.wav" data-start="{v["start"] + 0.2:.2f}" data-duration="{v["voice"]:.2f}" data-track-index="9"></audio>' for k, v in plan.items())
        config = {"plan": plan, "total": total, "cues": cues, "boxes": boxes, "lines": {x["id"]: x[lang] for x in LINES}}
        html = template.replace("{{LANG}}", lang).replace("{{FONT}}", FONT[lang]).replace("{{TOTAL}}", str(total)).replace("{{AUDIO}}", audio)
        for key, value in TEXT[lang].items():
            html = html.replace("{{" + key + "}}", value)
        for key, v in plan.items():
            html = html.replace("{{" + key + "}}", f'data-start="{v["start"]}" data-duration="{v["length"]}"')
        html = html.replace("{{ASK_VIDEO}}", f'data-start="{plan["s3"]["start"]}" data-duration="{plan["s3"]["length"]}"')
        html = html.replace("/*CONFIG*/", "const C = " + json.dumps(config, ensure_ascii=False) + ";")
        assert "{{" not in html, html[html.index("{{"):][:60]
        (out / "index.html").write_text(html, encoding="utf-8")
        shutil.copy(WORK / "proj" / "package.json", out / "package.json")
        (out / "hyperframes.json").write_text((WORK / "proj" / "hyperframes.json").read_text())
        (out / "meta.json").write_text(json.dumps({"id": f"{HERE.parent.name}-{lang}", "name": f"{HERE.parent.name}-{lang}"}))
    print(total, plan, cues)


main()
