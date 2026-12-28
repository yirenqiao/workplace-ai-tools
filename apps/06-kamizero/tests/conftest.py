import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "ai-core" / "tests"))
from helpers import api, home, model  # noqa: E402, F401
from kamizero import models  # noqa: E402

READY = models.ready()          # asked before the tests get an empty home folder
PLACE = models.folder()


@pytest.fixture(scope="session")
def reader():
    """The real reading models (38 MB): KAMIZERO_MODELS=folder, or once `python -m kamizero.models`."""
    if not READY:
        pytest.skip("the reading models are not here: python -m kamizero.models")
    from kamizero.ocr import Reader
    return Reader(PLACE)


@pytest.fixture
def reading(monkeypatch):
    if not READY:
        pytest.skip("the reading models are not here: python -m kamizero.models")
    monkeypatch.setenv("KAMIZERO_MODELS", str(PLACE))
