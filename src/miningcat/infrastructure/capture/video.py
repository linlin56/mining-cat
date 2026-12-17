"""The images of a capture source as a live video (the Live view of the video game page)."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from miningcat.infrastructure.capture.base import CaptureError

# After an error (window closed, nothing mirrored...), wait longer before asking again.
_ERROR_BACKOFF_S = 0.5


@dataclass(frozen=True)
class VideoFrame:
    number: int
    pixels: np.ndarray  # It is BGR or BGRA as captured, and never written to.
    at: float  # This is the time.time() of its capture.

    def image(self) -> Image.Image:
        code = cv2.COLOR_BGRA2RGB if self.pixels.shape[2] == 4 else cv2.COLOR_BGR2RGB
        return Image.fromarray(cv2.cvtColor(self.pixels, code))


class VideoStream:
    """Keeps the latest image only: a slow reader skips images rather than lagging behind."""

    def __init__(self):
        self._changed = threading.Condition()
        self._frame: VideoFrame | None = None
        self._error: str | None = None

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def latest(self) -> VideoFrame | None:
        return self._frame

    def wait_next(self, after: int, timeout: float) -> VideoFrame | None:
        """The latest image if it's newer than number `after`, waiting for one up to `timeout` s; else None (a window
        that doesn't change may send nothing)."""
        with self._changed:
            self._changed.wait_for(lambda: self._frame is not None and self._frame.number > after, timeout)
            return self._frame if self._frame is not None and self._frame.number > after else None

    def start(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def check(self) -> None:
        """Called about once a second while the video is watched."""

    def _put(self, pixels: np.ndarray) -> None:
        with self._changed:
            number = self._frame.number + 1 if self._frame else 1
            self._frame = VideoFrame(number, pixels, time.time())
            self._error = None
            self._changed.notify_all()

    def _fail(self, message: str) -> None:
        self._error = message


class PollingVideoStream(VideoStream):
    """Any backend's video: its images asked for one by one, in a thread."""

    def __init__(self, grab: Callable[[], Image.Image], fps: int):
        super().__init__()
        self._grab, self._interval = grab, 1 / fps
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="live-video")

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stopping.set()
        if self._thread.is_alive():
            self._thread.join(timeout=6)

    def _run(self) -> None:
        while not self._stopping.is_set():
            started = time.monotonic()
            try:
                image = self._grab()
                self._put(cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR))
                delay = self._interval - (time.monotonic() - started)
            except CaptureError as exc:
                self._fail(str(exc))
                delay = _ERROR_BACKOFF_S
            except Exception as exc:
                self._fail(f"{type(exc).__name__}: {exc}")
                delay = _ERROR_BACKOFF_S
            # There is always a pause, however short, because the requested captures wait for the same lock.
            self._stopping.wait(max(0.001, delay))
