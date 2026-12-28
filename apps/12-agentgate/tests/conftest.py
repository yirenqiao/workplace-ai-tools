import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "ai-core" / "tests"))
from helpers import api, home, model  # noqa: E402, F401


@pytest.fixture
def planner_model(model, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LLAMA_SERVER", str(Path(__file__).with_name("fake_planner.py")))
    return model
