import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "ai-core" / "tests"))
from helpers import api, home, model  # noqa: E402, F401


@pytest.fixture(autouse=True)
def replies(monkeypatch):
    monkeypatch.setenv("FAKE_REPLIES", str(Path(__file__).with_name("fake_replies.py")))
