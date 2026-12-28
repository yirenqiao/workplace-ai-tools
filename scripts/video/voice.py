"""Narration with a local VOICEVOX engine (127.0.0.1:50021). Credit: VOICEVOX:九州そら

    python scripts/video/voice.py <app>/video <work folder>

A line in lines.json may have "kana": {"wrong reading": "right reading"} to correct the accent.
"""
import io
import json
import sys
import urllib.parse
import urllib.request
import wave
from pathlib import Path

BASE, SPEAKER = "http://127.0.0.1:50021", 16
APP, WORK = Path(sys.argv[1]), Path(sys.argv[2])


def post(path: str, body: bytes = b"") -> bytes:
    return urllib.request.urlopen(urllib.request.Request(BASE + path, data=body, headers={"Content-Type": "application/json"})).read()


total = 0.0
(WORK / "audio").mkdir(parents=True, exist_ok=True)
for line in json.loads((APP / "lines.json").read_text(encoding="utf-8")):
    query = json.loads(post(f"/audio_query?speaker={SPEAKER}&text=" + urllib.parse.quote(line["say"])))
    kana = query["kana"]
    for wrong, right in line.get("kana", {}).items():
        assert wrong in kana, (wrong, kana)
        kana = kana.replace(wrong, right)
    if kana != query["kana"]:
        query["accent_phrases"] = json.loads(post(f"/accent_phrases?speaker={SPEAKER}&is_kana=true&text=" + urllib.parse.quote(kana)))
    query.update(speedScale=1.25, prePhonemeLength=.05, postPhonemeLength=.1, outputSamplingRate=48000, outputStereo=False, intonationScale=1.0)
    sound = post(f"/synthesis?speaker={SPEAKER}", json.dumps(query).encode())
    (WORK / "audio" / f"{line['id']}.wav").write_bytes(sound)
    with wave.open(io.BytesIO(sound)) as w:
        seconds = w.getnframes() / w.getframerate()
    total += seconds
    print(line["id"], round(seconds, 2), kana)
print(round(total, 1))
