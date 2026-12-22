import pytest

from miningcat.application.converter.ebook_source import read_chapters
from miningcat.application.converter.source_files import gather_sources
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


def names(folder) -> list[str]:
    return sorted(file.name for file in folder.iterdir())


@pytest.mark.parametrize("picked", [[0, 1, 2], [0, 2], [0], [2]])
def test_a_conversion_only_gets_the_files_picked(audio, picked):
    files = [audio[index] for index in picked]
    gather_sources(files, [], lambda text: None)
    assert names(paths.job_sources / "audiobook") == [file.name for file in files]
    assert (paths.job_sources / "audiobook" / files[0].name).read_text() == files[0].stem
    # The user's own files stay, whatever was picked.
    assert names(paths.audiobook) == ["01.mp3", "02.mp3"]


def test_the_files_of_the_previous_conversion_are_replaced(audio):
    gather_sources(audio, [], lambda text: None)
    gather_sources([audio[1]], [], lambda text: None)
    assert names(paths.job_sources / "audiobook") == ["02.mp3"]
    assert all(file.exists() for file in audio)


def test_text_files_in_another_encoding_than_utf_8(tmp_path):
    first, second = tmp_path / "1.txt", tmp_path / "2.txt"
    first.write_bytes("他們說這個國家很漂亮。".encode("big5"))
    second.write_bytes("Он сказал, что всё хорошо.\r\nДа.".encode("cp1251"))
    assert read_chapters([first]) == [("1", "他們說這個國家很漂亮。")]
    assert read_chapters([first, second]) == [
        ("1", "他們說這個國家很漂亮。"),
        ("2", "Он сказал, что всё хорошо.\nДа."),
    ]
