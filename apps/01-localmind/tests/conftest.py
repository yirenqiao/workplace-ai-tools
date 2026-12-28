import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "ai-core" / "tests"))
from helpers import api, home, model  # noqa: E402, F401

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def fake_replies(monkeypatch):
    monkeypatch.setenv("FAKE_REPLIES", str(Path(__file__).with_name("fake_replies.py")))
