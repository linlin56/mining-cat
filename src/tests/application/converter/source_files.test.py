import pytest

from miningcat.application.converter.source_files import copy_sources
from miningcat.config.paths import paths


@pytest.fixture
def audio(tmp_path):
    """Two files already in sources/audiobook, and one the user adds from elsewhere."""
    paths.audiobook.mkdir(parents=True)
    added = tmp_path / "added"
    added.mkdir()
    files = [paths.audiobook / "01.mp3", paths.audiobook / "02.mp3", added / "03.mp3"]
    for file in files:
        file.write_text(file.stem)
    return files


def contents() -> dict[str, str]:
    return {file.name: file.read_text() for file in paths.audiobook.iterdir()}


def test_a_file_added_to_those_in_place_keeps_them(audio):
    copy_sources(audio, [], lambda text: None)
    assert contents() == {"01.mp3": "01", "02.mp3": "02", "03.mp3": "03"}


def test_the_files_left_out_are_removed(audio):
    copy_sources([audio[0], audio[2]], [], lambda text: None)
    assert contents() == {"01.mp3": "01", "03.mp3": "03"}


def test_new_files_replace_those_in_place(audio):
    copy_sources([audio[2]], [], lambda text: None)
    assert contents() == {"03.mp3": "03"}
