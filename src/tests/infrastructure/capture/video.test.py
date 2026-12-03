import time

from PIL import Image

from miningcat.infrastructure.capture import CaptureError
from miningcat.infrastructure.capture.video import PollingVideoStream


def test_polling_gives_numbered_images_in_the_right_colours():
    stream = PollingVideoStream(lambda: Image.new("RGB", (4, 2), (255, 0, 10)), fps=200)
    stream.start()
    try:
        first = stream.wait_next(0, 2)
        assert first.image().getpixel((0, 0)) == (255, 0, 10)
        assert stream.wait_next(first.number, 2).number > first.number
    finally:
        stream.close()


def test_wait_next_gives_up_when_nothing_new_comes():
    stream = PollingVideoStream(lambda: None, fps=30)
    stream._put(Image.new("RGB", (4, 2)))
    assert stream.wait_next(0, 0).number == 1
    assert stream.wait_next(1, 0.01) is None


def test_an_error_is_told_until_images_come_again():
    broken = [True]

    def grab():
        if broken[0]:
            raise CaptureError("gone")
        return Image.new("RGB", (4, 2))

    stream = PollingVideoStream(grab, fps=200)
    stream.start()
    try:
        deadline = time.monotonic() + 2
        while stream.error is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert stream.error == "gone"
        broken[0] = False
        assert stream.wait_next(0, 3) is not None
        assert stream.error is None
    finally:
        stream.close()
