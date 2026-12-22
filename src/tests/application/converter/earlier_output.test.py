import pytest

from miningcat.application.converter import jobs
from miningcat.application.converter.audiobook_request import AudiobookRequest
from miningcat.application.converter.earlier_output import start_conversion
from miningcat.application.converter.jobs import AudiobookJob, run_job
from miningcat.application.converter.modes import ConversionMode
from miningcat.config.paths import paths
from miningcat.domain.languages import Language

OPTIONS = {"mode": "GENERATE_AUDIO", "language": "french", "engine": "fr-FR-DeniseNeural", "chapters": None}


def write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def book(tmp_path):
    return write(tmp_path / "book.txt", "Livre A.")


@pytest.fixture
def converted(book):
    """A conversion of the book already made, beside a video of the Subtitles page."""
    start_conversion(OPTIONS, [], [book], log=lambda text: None)
    for path in (paths.chapters_audio / "chapter_001.mp3", paths.srt / "chapter_001.srt"):
        write(path, "A")
    write(paths.final / "chapter_001.mp4")
    write(paths.temp / "video_frame_chapter_001.png")
    write(paths.srt / "movie_whisper.srt")
    write(paths.final / "movie.mp4")


def chapters() -> set[str]:
    folders = (paths.chapters_audio, paths.srt, paths.final)
    return {file.name for folder in folders for file in folder.glob("chapter_*")}


ALL = {"chapter_001.mp3", "chapter_001.srt", "chapter_001.mp4"}


def test_the_same_conversion_goes_on_where_it_stopped(converted, book, tmp_path):
    start_conversion(OPTIONS, [], [book])
    # The page copies the files again when they are picked again.
    start_conversion(OPTIONS, [], [write(tmp_path / "again/book.txt", "Livre A.")])
    assert chapters() == ALL and not paths.earlier.exists()


@pytest.mark.parametrize("change", ["text", "engine", "language", "chapters"])
def test_another_conversion_starts_afresh(converted, book, change):
    if change == "text":
        book.write_text("Livre B.", encoding="utf-8")
    start_conversion(OPTIONS if change == "text" else {**OPTIONS, change: "other"}, [], [book])
    assert chapters() == set() and not list(paths.temp.iterdir())
    assert {file.name for file in paths.earlier.glob("*/*")} == ALL
    assert (paths.srt / "movie_whisper.srt").exists() and (paths.final / "movie.mp4").exists()


def test_subtitles_are_only_kept_when_their_script_can_still_be_converted(converted, book):
    start_conversion(OPTIONS, [], [book], "s")
    assert chapters() == ALL
    start_conversion(OPTIONS, [], [book], "s")
    assert chapters() == ALL
    start_conversion(OPTIONS, [], [book], "tw")
    assert chapters() == set()


def test_subtitles_left_without_their_audio_are_not_used_for_a_new_file(tmp_path):
    write(paths.srt / "01.srt")
    start_conversion(OPTIONS, [write(tmp_path / "01.mp3")], [])
    assert not (paths.srt / "01.srt").exists()


def test_a_second_book_is_not_given_the_audio_of_the_first(tmp_path, monkeypatch):
    """Each step runs as a stand-in: the voice skips the chapters already there, as the real one does."""

    def run_step(command, on_line):
        audio = paths.chapters_audio / "chapter_001.mp3"
        if command[3] == "tts" and not audio.exists():
            write(audio, next((paths.job_sources / "ebook").iterdir()).read_text(encoding="utf-8"))
        return 0

    monkeypatch.setattr(jobs.processes, "run", run_step)

    class Listener:
        def log(self, text): ...

        def status(self, text, pct): ...

    for name in ("Livre A.", "Livre B."):
        file = write(tmp_path / name / "book.txt", name)
        request = AudiobookRequest(
            ConversionMode.GENERATE_AUDIO, Language.FRENCH, voice_id="fr-FR-DeniseNeural", ebook_files=[file]
        )
        assert run_job(AudiobookJob(request), Listener())[0]
        assert (paths.chapters_audio / "chapter_001.mp3").read_text(encoding="utf-8") == name
