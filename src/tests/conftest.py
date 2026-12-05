import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

# Before any test imports MiningCat: the developer's own sources/, library/... at the root aren't moved into my-data/ (see config/paths.py).
os.environ["MININGCAT_KEEP_LEGACY_DATA"] = "1"


# Never read or write the user's files (my-data/: sources/, output/, library/ and its database): everything goes to a temporary folder.
# Every page reads the language studied from the database.
@pytest.fixture(autouse=True)
def _isolated_paths(tmp_path, monkeypatch):
    from miningcat.config.paths import paths
    from miningcat.infrastructure.persistence.database import database

    monkeypatch.setattr(paths, "root", tmp_path)
    database.reset_cache()
    yield
    database.reset_cache()


# Never start the real OmniVoice (its model takes GBs of memory): it isn't installed, unless a test fakes it.
@pytest.fixture(autouse=True)
def _no_omnivoice(tmp_path, monkeypatch):
    from miningcat.infrastructure.speech import omnivoice_tts

    venv = tmp_path / "no-omnivoice-venv"
    monkeypatch.setattr(omnivoice_tts, "VENV", venv)
    monkeypatch.setattr(omnivoice_tts, "PYTHON", venv / "bin" / "python3")
