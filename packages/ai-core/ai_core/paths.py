"""Where data lives. Nothing is written outside this folder."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("GENBA_AI_HOME")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "GenbaAI"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "genba-ai"
    base.mkdir(parents=True, exist_ok=True)
    return base


def models_dir() -> Path:
    path = Path(os.environ["GENBA_AI_MODELS"]) if os.environ.get("GENBA_AI_MODELS") else data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def runtime_dir() -> Path:
    path = data_dir() / "runtime"
    path.mkdir(parents=True, exist_ok=True)
    return path
