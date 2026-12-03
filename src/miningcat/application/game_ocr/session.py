import threading
import time
from dataclasses import dataclass
from typing import Callable

from PIL import Image

from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language, is_no_space
from miningcat.domain.ocr import layout, segment_builder
from miningcat.domain.ocr.frame_similarity import frames_are_similar
from miningcat.domain.ocr.plausibility import is_plausible_text
from miningcat.domain.ocr.regions import FULL_REGION, Region, region_to_pixels
from miningcat.domain.text.script_conversion import convert_text
from miningcat.infrastructure import capture
from miningcat.infrastructure.capture import CaptureBackend, CaptureError
from miningcat.infrastructure.capture.video import PollingVideoStream, VideoFrame, VideoStream


# Opens the backend saved in `settings` (the window backend of the current OS, or the webcams) on the window / camera saved
# there, without asking the user again. The backend state is saved back right away: Wayland portal restore tokens are single-use.
def open_saved_window(settings: GameOcrSettings, save: Callable[[GameOcrSettings], None] = GameOcrSettings.save) -> CaptureBackend:
    if not settings.has_window or capture.source_info(settings.backend) is None:
        raise CaptureError("No window selected yet: select the game window first.")
    backend = capture.create_source(settings.backend)
    try:
        backend.restore(settings.backend_state)
    except Exception:
        backend.close()
        raise
    settings.backend_state = backend.state
    # The window may have been found back under a new title (macOS): keep the GUI's label in sync.
    settings.window_label = backend.window_label or settings.window_label
    save(settings)
    return backend


def crop_region(image: Image.Image, region: Region | None) -> Image.Image:
    x, y, w, h = region_to_pixels(region or FULL_REGION, image.width, image.height)
    return image.crop((x, y, x + w, y + h))


# Returns (screenshot, text crop): the screenshot area of the frame, and the text area inside it.
def crop_areas(frame: Image.Image, screenshot_region: Region | None, text_region: Region | None) -> tuple[Image.Image, Image.Image]:
    screenshot = crop_region(frame, screenshot_region)
    return screenshot, crop_region(screenshot, text_region)


def join_lines(text: str, language: Language) -> str:
    separator = "" if is_no_space(language.profile.key) else " "
    return separator.join(line.strip() for line in text.splitlines() if line.strip())


# Decides when the text area is worth an OCR pass, in automatic mode.
# Games often draw text progressively (typewriter effect): reading mid-animation would push half sentences,
# so the area must first stay the same between two polls, and differ from the last area that was read.
# `changed_at`: when the area read last began to change (`clock` time), i.e. when its text appeared: its voice starts then.
# It's the poll before the one that saw the change: the text can have appeared right after it, a whole interval earlier.
class ChangeDetector:
    def __init__(self, similar: Callable[[Image.Image, Image.Image], bool] = frames_are_similar,
                 clock: Callable[[], float] = time.monotonic):
        self._similar = similar
        self._clock = clock
        self._last_seen: Image.Image | None = None
        self._last_seen_at: float | None = None
        self._last_read: Image.Image | None = None
        self._changing_since: float | None = None
        self.changed_at: float | None = None

    def should_read(self, crop: Image.Image) -> bool:
        now = self._clock()
        previous, self._last_seen = self._last_seen, crop
        previous_at, self._last_seen_at = self._last_seen_at, now
        if previous is None or not self._similar(crop, previous):
            if self._changing_since is None:
                self._changing_since = previous_at if previous_at is not None else now
            return False  # first poll, or still changing: wait until it settles
        changed_at, self._changing_since = self._changing_since, None
        if self._last_read is not None and self._similar(crop, self._last_read):
            return False  # settled, but already read
        self._last_read = crop
        self.changed_at = changed_at if changed_at is not None else now
        return True


# `at`: when the line was said, on the clock of the recorded sound (time.monotonic): when its text appeared (`appeared`,
# continuous capture), or when the capture was asked for (the capture key, during or after the line).
@dataclass
class CaptureResult:
    text: str
    screenshot: Image.Image
    ms: int
    at: float = 0.0
    appeared: bool = False


class GameOcrSession:
    def __init__(
        self,
        backend: CaptureBackend,
        settings: GameOcrSettings,
        language: Language,
        convert_target: str | None = None,
        join: bool = True,
        engine=None,
    ):
        self._backend = backend
        self._settings = settings
        self._language = language
        self._convert_source = language.profile.script if convert_target else None
        self._convert_target = convert_target
        self._join = join
        if engine is None:
            from miningcat.application import user_preferences
            from miningcat.infrastructure.ocr.engine import OcrEngine
            engine = OcrEngine(language, preferred=user_preferences.ocr_engine())
        self._engine = engine
        self._detector = ChangeDetector()
        # Raw OCR reading (one line per dialog box line) of the last capture pushed to the page, for repeat detection.
        self._last_reading: str | None = None
        # Backends aren't thread-safe: the live video of a backend without its own stream grabs in another thread.
        self._backend_lock = threading.Lock()
        self._video: VideoStream | None = None

    @property
    def screenshot_region(self) -> Region | None:
        return self._settings.screenshot_region

    # The live video: while it's open, the captures use its latest image.
    def open_video(self, fps: int) -> VideoStream:
        with self._backend_lock:
            video = self._backend.video_stream(fps) or PollingVideoStream(self._grab_backend, fps)
        video.start()
        self._video = video
        return video

    def close_video(self) -> None:
        video, self._video = self._video, None
        if video is not None:
            video.close()

    def _grab_backend(self) -> Image.Image:
        with self._backend_lock:
            return self._backend.grab_frame()

    def _grab_frame(self) -> Image.Image:
        video = self._video
        frame = video.latest if video is not None and video.error is None else None
        return frame.image() if frame is not None else self._grab_backend()

    # The screenshot and text crop of an image of the live video.
    def crop(self, frame: VideoFrame) -> tuple[Image.Image, Image.Image]:
        return crop_areas(frame.image(), self._settings.screenshot_region, self._settings.text_region)

    def grab(self) -> tuple[Image.Image, Image.Image]:
        return crop_areas(self._grab_frame(), self._settings.screenshot_region, self._settings.text_region)

    # The blocks of text of a screenshot's text area, where they were read (layout.to_json(), fractions of the screenshot),
    # in the script converted to.
    def read_blocks(self, screenshot: Image.Image) -> list[dict]:
        x, y, w, h = region_to_pixels(self._settings.text_region or FULL_REGION, screenshot.width, screenshot.height)
        lines = [layout.Line(text, x + lx, y + ly, lw, lh)
                 for text, lx, ly, lw, lh in self._engine.read_lines(screenshot.crop((x, y, x + w, y + h)))]
        blocks = [b for b in layout.group_lines(lines) if is_plausible_text(layout.block_text(b, True), self._language)]
        for block in blocks:
            self._convert_block(block)
        return layout.to_json(blocks, screenshot.width, screenshot.height, is_no_space(self._language.profile.key))

    # The whole block at once: a word cut by the end of a line (头/发) is only converted right with its other half.
    def _convert_block(self, block: layout.Block) -> None:
        if self._convert_source is None:
            return
        texts = [line.text.strip() for line in block.lines]
        whole = convert_text("".join(texts), self._convert_source, self._convert_target)
        same_length = len(whole) == sum(map(len, texts)) and is_no_space(self._language.profile.key)
        start = 0
        for line, text in zip(block.lines, texts):
            line.text = (whole[start:start + len(text)] if same_length
                         else convert_text(text, self._convert_source, self._convert_target))
            start += len(text)

    def read(self, text_crop: Image.Image) -> str:
        return self._format(self._read_lines(text_crop))

    # The OCR reading as-is (one line per line of the dialog box), or "" if it isn't plausible text in the language.
    def _read_lines(self, text_crop: Image.Image) -> str:
        # Every line of a dialog box matters: the hardsubs "drop narrow lines" heuristic would cut short last lines.
        text = self._engine.read_text(text_crop, drop_narrow_lines=False)
        if not is_plausible_text(text, self._language):
            return ""
        return "\n".join(line.strip() for line in text.splitlines() if line.strip())

    def _format(self, reading: str) -> str:
        text = join_lines(reading, self._language) if self._join else reading
        if text and self._convert_source is not None:
            text = convert_text(text, self._convert_source, self._convert_target)
        return text.strip()

    # `force` (manual trigger) skips the change detection. Returns (result, "") or (None, reason it was skipped).
    def capture(self, force: bool = False) -> tuple[CaptureResult | None, str]:
        start = time.perf_counter()
        asked_at = time.monotonic()
        screenshot, text_crop = self.grab()
        if not force and not self._detector.should_read(text_crop):
            return None, "text area unchanged"
        reading = self._read_lines(text_crop)
        if not reading:
            return None, "no text detected"
        if self._is_repeat(reading, near_duplicates=not force):
            return None, "same text as the previous capture"
        self._last_reading = reading
        text = self._format(reading)
        ms = round((time.perf_counter() - start) * 1000)
        if force:
            return CaptureResult(text=text, screenshot=screenshot, ms=ms, at=asked_at), ""
        return CaptureResult(text=text, screenshot=screenshot, ms=ms, at=self._detector.changed_at, appeared=True), ""

    # Called when the page's history is cleared, so the current line can be captured again.
    def forget_last_text(self) -> None:
        self._last_reading = None

    # An exact repeat is always skipped. In continuous mode, a near-duplicate reading is skipped too, with the hardsubs rules
    # (edits allowed in proportion to the line length, a line dropping out, lines read run together or swapped):
    # it's the same line read again after the area flickered (animated background, cursor...).
    # A capture asked for with the key is never skipped for being merely close: two real lines can differ by a character.
    def _is_repeat(self, reading: str, near_duplicates: bool) -> bool:
        last = self._last_reading
        if last is None:
            return False
        if reading == last:
            return True
        return near_duplicates and segment_builder.lines_are_near_duplicate(
            last, reading, segment_builder.NEAR_DUPLICATE_MAX_EDITS, is_contiguous=False,
        )
