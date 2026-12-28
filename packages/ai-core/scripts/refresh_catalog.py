"""Rebuild ai_core/model_catalog.json from Hugging Face.

Sizes, SHA-256 hashes, revisions and licenses are read from the Hugging Face API, never typed
by hand. Run it when a model should be added or updated:

    python scripts/refresh_catalog.py
"""
from __future__ import annotations

import json
import urllib.request
from datetime import date
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "ai_core" / "model_catalog.json"

# id, label, repo, file(s), base model repo, billions of parameters, active GB share, quality rank, use
# "active" = share of the file that has to be read for one token (1.0 for ordinary models,
# active/total parameters for MoE models). It is only used for the speed estimate.
WANTED = [
    ("qwen3.5-2b", "Qwen3.5 2B", "unsloth/Qwen3.5-2B-GGUF", ["Qwen3.5-2B-Q4_K_M.gguf"], "Qwen/Qwen3.5-2B", 1.0, 1, "fast"),
    ("qwen3.5-4b", "Qwen3.5 4B", "unsloth/Qwen3.5-4B-GGUF", ["Qwen3.5-4B-Q4_K_M.gguf"], "Qwen/Qwen3.5-4B", 1.0, 2, "fast"),
    ("qwen3.5-9b", "Qwen3.5 9B", "unsloth/Qwen3.5-9B-GGUF", ["Qwen3.5-9B-Q4_K_M.gguf"], "Qwen/Qwen3.5-9B", 1.0, 3, "fast"),
    ("gemma-4-12b", "Gemma 4 12B", "unsloth/gemma-4-12b-it-GGUF", ["gemma-4-12b-it-Q4_K_M.gguf"], "google/gemma-4-12B-it", 1.0, 4, "fast"),
    ("gemma-4-26b-a4b", "Gemma 4 26B (MoE)", "unsloth/gemma-4-26B-A4B-it-GGUF", ["gemma-4-26B-A4B-it-UD-Q4_K_M.gguf"], "google/gemma-4-26B-A4B-it", 0.2, 5, "both"),
    ("qwen3.8-27b", "Qwen3.8 27B", "unsloth/Qwen3.8-27B-GGUF", ["Qwen3.8-27B-UD-Q4_K_M.gguf"], "Qwen/Qwen3.8-27B", 1.0, 6, "fast"),
    ("qwen4-35b-a3b", "Qwen4 35B (MoE)", "ggml-org/Qwen4-35B-A3B-GGUF",
     ["Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf", "Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf",
      "Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf"], "Qwen/Qwen4-35B-A3B", 0.12, 7, "both"),
]


def get(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python"}), timeout=30) as r:
        return json.load(r)


def main() -> None:
    models = []
    for mid, label, repo, names, base, active, rank, use in WANTED:
        info = get(f"https://huggingface.co/api/models/{repo}")
        tree = {f["path"]: f for f in get(f"https://huggingface.co/api/models/{repo}/tree/{info['sha']}?recursive=1")}
        lic = next((t.split(":", 1)[1] for t in info["tags"] if t.startswith("license:")), "unknown")
        try:
            base_lic = next((t.split(":", 1)[1] for t in get(f"https://huggingface.co/api/models/{base}")["tags"]
                             if t.startswith("license:")), "unknown")
        except Exception as exc:  # noqa: BLE001
            base_lic = f"unknown ({exc})"
        files = [{"name": n, "size": tree[n]["size"], "sha256": tree[n]["lfs"]["oid"]} for n in names]
        models.append({"id": mid, "label": label, "repo": repo, "revision": info["sha"], "base": base,
                       "license": lic, "license_base": base_lic, "license_url": f"https://huggingface.co/{base}",
                       "files": files, "size": sum(f["size"] for f in files), "active_share": active,
                       "rank": rank, "use": use})
        print(f"{mid:18} {sum(f['size'] for f in files) / 1e9:6.2f} GB  {lic} / base: {base_lic}")
    OUT.write_text(json.dumps({"checked": date.today().isoformat(), "models": models}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")


if __name__ == "__main__":
    main()
