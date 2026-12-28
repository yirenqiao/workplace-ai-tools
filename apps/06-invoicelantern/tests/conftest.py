import os
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "ai-core" / "tests"))
from helpers import api, home, model  # noqa: E402, F401
from invoicelantern import models  # noqa: E402

os.environ["FAKE_REPLIES"] = str(Path(__file__).with_name("fake_replies.py"))          # what the stand-in model answers to the prompts of this app
READY = models.ready()          # asked before the tests get an empty home folder
PLACE = models.folder()


@pytest.fixture(scope="session")
def reader():
    """The real reading models (38 MB): INVOICELANTERN_MODELS=folder, or once `python -m invoicelantern.models`."""
    if not READY:
        pytest.skip("the reading models are not here: python -m invoicelantern.models")
    from invoicelantern.ocr import Reader
    return Reader(PLACE)


@pytest.fixture
def reading(monkeypatch):
    if not READY:
        pytest.skip("the reading models are not here: python -m invoicelantern.models")
    monkeypatch.setenv("INVOICELANTERN_MODELS", str(PLACE))


@pytest.fixture(scope="session")
def samples_read(tmp_path_factory):
    """The folder of the program after it has read all samples with the real models. That takes a minute, so it is done once."""
    if not READY:
        pytest.skip("the reading models are not here: python -m invoicelantern.models")
    from invoicelantern.ocr import Reader
    from invoicelantern.tray import Tray
    folder = tmp_path_factory.mktemp("samples") / "invoicelantern"
    tray = Tray(folder, reader=lambda: Reader(PLACE))
    tray.start()
    end = time.time() + 1500
    while any(r["state"] in ("waiting", "reading") for r in tray._rows()):
        assert time.time() < end
        time.sleep(.2)
    tray.close()
    return folder


@pytest.fixture
def samples(samples_read, reading, home):
    """A copy of it as the folder of this test."""
    from ai_core.paths import data_dir
    shutil.copytree(samples_read, data_dir() / "invoicelantern")
