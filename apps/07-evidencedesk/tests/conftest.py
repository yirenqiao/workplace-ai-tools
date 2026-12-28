import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "ai-core" / "tests"))
from helpers import api, home, model  # noqa: E402, F401
