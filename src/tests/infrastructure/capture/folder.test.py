import os

import pytest
from PIL import Image

from miningcat.infrastructure import capture
from miningcat.infrastructure.capture import CaptureError, folder
from miningcat.infrastructure.capture.folder import FolderCapture

RED, GREEN, BLUE = (255, 0, 0), (0, 128, 0), (0, 0, 255)


def _shot(directory, name, colour, taken):
    path = directory / name
    Image.new("RGB", (40, 20), colour).save(path)
    os.utime(path, (taken, taken))
    return path


def _picked(directory) -> FolderCapture:
    backend = FolderCapture()
    backend.select_folder(str(directory))
    return backend


def _shots(backend):
    """next_shot() asked for several times, as the capture does: an image is read once it stopped growing."""
    colours = []
    for _ in range(10):
        shot = backend.next_shot()
        if shot is not None:
            colours.append(shot.getpixel((0, 0)))
    return colours


def test_it_is_a_source_of_every_system():
    assert capture.source_info("folder", "darwin") is capture.FOLDER
    assert isinstance(capture.create_source("folder", "linux"), FolderCapture)


def test_every_screenshot_of_the_folder_is_read_once_in_the_order_they_were_taken(tmp_path):
    _shot(tmp_path, "b.png", BLUE, taken=300)
    _shot(tmp_path, "a.png", GREEN, taken=200)
    (tmp_path / "notes.txt").write_text("not an image")
    backend = _picked(tmp_path)
    assert _shots(backend) == [GREEN, BLUE]
    assert backend.next_shot() is None


def test_the_screenshots_arriving_while_it_runs_are_read_too(tmp_path):
    _shot(tmp_path, "a.png", RED, taken=100)
    backend = _picked(tmp_path)
    assert _shots(backend) == [RED]
    _shot(tmp_path, "b.png", GREEN, taken=50)  # It was taken earlier and sent later.
    assert backend.next_shot() is None  # A file seen for the first time may still be growing.
    assert backend.next_shot().getpixel((0, 0)) == GREEN


def test_a_new_capture_reads_the_folder_again(tmp_path):
    _shot(tmp_path, "a.png", RED, taken=100)
    backend = _picked(tmp_path)
    _shots(backend)
    again = FolderCapture()
    again.restore(backend.state)
    assert backend.state == {"path": str(tmp_path.resolve())}
    assert _shots(again) == [RED]


def test_a_file_name_written_again_is_a_new_screenshot(tmp_path):
    _shot(tmp_path, "screenshot.png", RED, taken=100)
    backend = _picked(tmp_path)
    assert _shots(backend) == [RED]
    _shot(tmp_path, "screenshot.png", GREEN, taken=200)
    assert _shots(backend) == [GREEN]


def test_a_broken_image_is_passed_over(tmp_path):
    (tmp_path / "broken.jpg").write_bytes(b"not a jpeg")
    _shot(tmp_path, "good.png", GREEN, taken=300)
    assert _shots(_picked(tmp_path)) == [GREEN]


def test_the_areas_are_selected_on_the_newest_screenshots(tmp_path):
    backend = _picked(tmp_path)
    with pytest.raises(CaptureError, match="No screenshot"):
        backend.grab_frames(3)
    _shot(tmp_path, "a.png", RED, taken=100)
    _shot(tmp_path, "b.png", GREEN, taken=200)
    _shot(tmp_path, "c.png", BLUE, taken=300)
    assert [frame.getpixel((0, 0)) for frame in backend.grab_frames(2)] == [GREEN, BLUE]
    assert backend.grab_frame().getpixel((0, 0)) == BLUE


def test_the_live_image_is_the_screenshot_read_last(tmp_path):
    _shot(tmp_path, "a.png", RED, taken=100)
    _shot(tmp_path, "b.png", GREEN, taken=200)
    backend = _picked(tmp_path)
    backend.next_shot()
    assert backend.next_shot().getpixel((0, 0)) == RED
    assert backend.grab_frame().getpixel((0, 0)) == RED


def test_a_missing_folder_is_refused(tmp_path):
    with pytest.raises(CaptureError, match="no folder"):
        FolderCapture().select_folder(str(tmp_path / "missing"))
    with pytest.raises(CaptureError, match="select it again"):
        FolderCapture().restore({"path": str(tmp_path / "missing")})


def test_a_folder_of_the_home_is_shown_from_it():
    backend = FolderCapture()
    backend._folder = folder.Path.home() / "Downloads"
    assert backend.window_label == "~/Downloads"
