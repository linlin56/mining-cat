import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image

from miningcat.application import activity
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language, is_no_space
from miningcat.domain.ocr import layout, segment_builder
from miningcat.domain.ocr.colours import line_colours
from miningcat.domain.ocr.frame_similarity import frames_are_similar
from miningcat.domain.ocr.plausibility import is_plausible_text
from miningcat.domain.ocr.regions import FULL_REGION, Region, region_to_pixels
from miningcat.domain.text.name_replacements import replace_names
from miningcat.domain.text.script_conversion import convert_chinese, convert_text
from miningcat.infrastructure import capture
from miningcat.infrastructure.capture import CaptureBackend, CaptureError
from miningcat.infrastructure.capture.video import PollingVideoStream, VideoFrame, VideoStream

# The languages written in traditional or simplified characters (Taigi's Hanji aren't converted).
CHINESE = ("zh", "yue")

# Why a source of screenshots (capture.FOLDER) gave nothing: the only reason not worth telling the page.
NO_NEW_SHOT = "no new screenshot"


# The backend and the window or camera saved in `settings` are opened without asking the user again.
# The backend state is saved back right away, because Wayland portal restore tokens are single-use.
def open_saved_window(
    settings: GameOcrSettings, save: Callable[[GameOcrSettings], None] = GameOcrSettings.save
) -> CaptureBackend:
    if not settings.has_window or capture.source_info(settings.backend) is None:
        raise CaptureError("No window selected yet: select the game window first.")
    backend = capture.create_source(settings.backend)
    try:
        backend.restore(settings.backend_state)
    except Exception:
        backend.close()
        raise
    settings.renew_window(backend.state)
    # The window may have been found back under a new title (macOS): keep the GUI's label in sync.
    settings.window_label = backend.window_label or settings.window_label
    save(settings)
    return backend


def crop_region(image: Image.Image, region: Region | None) -> Image.Image:
    left, top, crop_width, crop_height = region_to_pixels(region or FULL_REGION, image.width, image.height)
    return image.crop((left, top, left + crop_width, top + crop_height))


# Returns (screenshot, text crop): the screenshot area of the frame, and the text area inside it.
def crop_areas(
    frame: Image.Image, screenshot_region: Region | None, text_region: Region | None
) -> tuple[Image.Image, Image.Image]:
    screenshot = crop_region(frame, screenshot_region)
    return screenshot, crop_region(screenshot, text_region)


def join_lines(text: str, language: Language) -> str:
    separator = "" if is_no_space(language.profile.key) else " "
    return separator.join(line.strip() for line in text.splitlines() if line.strip())


# In automatic mode, games often draw text with a typewriter effect, and reading mid-animation would push half sentences.
# The area must first stay the same between two polls, and differ from the last area that was read.
# The `changed_at` time is when the area began to change, which is when its text appeared and its voice started.
# It is the poll before the one that saw the change, since the text can have appeared right after it.
class ChangeDetector:
    def __init__(
        self,
        similar: Callable[[Image.Image, Image.Image], bool] = frames_are_similar,
        clock: Callable[[], float] = time.monotonic,
    ):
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
            return False  # On the first poll, or while it is still changing, the area must settle first.
        changed_at, self._changing_since = self._changing_since, None
        if self._last_read is not None and self._similar(crop, self._last_read):
            return False  # The area settled, but it was already read.
        self._last_read = crop
        self.changed_at = changed_at if changed_at is not None else now
        return True


# The `at` time is when the line was said on the sound's clock (time.monotonic).
# It is when its text appeared in continuous capture, or when the capture key was pressed during or after the line.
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

    # A source of screenshots (a folder): each is captured once, as it arrives (see capture()).
    @property
    def takes_shots(self) -> bool:
        return self._backend.takes_shots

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

    # Whether its text can be shown in other Chinese characters (see convert_blocks()).
    @property
    def is_chinese(self) -> bool:
        return self._language.profile.key in CHINESE

    # The characters the text is converted to since the start of the capture: "traditional", "simplified" or None.
    @property
    def chinese_target(self) -> str | None:
        if not self.is_chinese or self._convert_target is None:
            return None
        return "simplified" if self._convert_target == "s" else "traditional"

    # Blocks of text are read in the screenshot's text area, or in `region` of it, with their place as fractions of the screenshot.
    # The lines of a Chinese text have their colours too ("bg", "fg").
    def read_blocks(self, screenshot: Image.Image, region: Region | None = None) -> list[dict]:
        left, top, crop_width, crop_height = region_to_pixels(
            region or self._settings.text_region or FULL_REGION, screenshot.width, screenshot.height
        )
        lines = [
            layout.Line(text, left + lx, top + ly, lw, lh)
            for text, lx, ly, lw, lh in self._engine.read_lines(
                screenshot.crop((left, top, left + crop_width, top + crop_height))
            )
        ]
        blocks = [
            found_block
            for found_block in layout.group_lines(lines)
            if is_plausible_text(layout.block_text(found_block, True), self._language)
        ]
        data = layout.to_json(blocks, screenshot.width, screenshot.height, is_no_space(self._language.profile.key))
        if self.is_chinese:
            for block, described in zip(blocks, data):
                for line, described_line in zip(block.lines, described["lines"]):
                    described_line["bg"], described_line["fg"] = line_colours(
                        screenshot, (line.left, line.top, line.width, line.height)
                    )
        return data

    # Where the blocks' texts are in the text crop (pixels), with a margin for the characters that may follow.
    def text_boxes(self, blocks: list[dict], screenshot: Image.Image) -> list[tuple[int, int, int, int]]:
        crop_left, crop_top, crop_width, crop_height = region_to_pixels(
            self._settings.text_region or FULL_REGION, screenshot.width, screenshot.height
        )
        boxes = []
        for block in blocks:
            for line in block["lines"]:
                bx, by, bw, bh = line["box"]
                left, top = bx * screenshot.width - crop_left, by * screenshot.height - crop_top
                width, height = bw * screenshot.width, bh * screenshot.height
                margin = 2 * min(width, height)
                box = (
                    max(0, round(left - margin)),
                    max(0, round(top - margin / 4)),
                    min(crop_width, round(left + width + margin)),
                    min(crop_height, round(top + height + margin / 4)),
                )
                if box[2] > box[0] and box[3] > box[1]:
                    boxes.append(box)
        return boxes

    # Copies of read_blocks()'s blocks in "traditional" or "simplified" characters, or as read (None).
    # The lines the conversion changed are marked "converted".
    # Taigi's text is in the writing system of the capture, if it has one.
    # The names are replaced before the conversion and after it, as in the captures (see _format()).
    def convert_blocks(self, blocks: list[dict], target: str | None) -> list[dict]:
        return self._replace_names_in_blocks(self._convert_blocks(self._replace_names_in_blocks(blocks), target))

    # The game's names replaced (GameOcrSettings.replacements) line by line: a name cut by the end of a line stays.
    def _replace_names_in_blocks(self, blocks: list[dict]) -> list[dict]:
        replacements = self._settings.replacements
        if not replacements:
            return blocks
        separator = "" if is_no_space(self._language.profile.key) else " "
        replaced = []
        for block in blocks:
            lines = [{**line, "text": replace_names(line["text"], replacements)} for line in block["lines"]]
            replaced.append({**block, "lines": lines, "text": separator.join(line["text"] for line in lines)})
        return replaced

    def _convert_blocks(self, blocks: list[dict], target: str | None) -> list[dict]:
        if self.is_chinese:
            if target is None:
                return blocks

            def convert(text: str) -> str:
                if target == self.chinese_target and self._convert_target == "t":  # These are not Taiwan's forms.
                    return convert_text(text, self._convert_source, self._convert_target)
                return convert_chinese(text, self._language.profile.key, target)
        elif self._convert_source is not None:

            def convert(text: str) -> str:
                return convert_text(text, self._convert_source, self._convert_target)
        else:
            return blocks
        return [self._convert_block(block, convert) for block in blocks]

    # The whole block at once: a word cut by the end of a line (头/发) is only converted right with its other half.
    def _convert_block(self, block: dict, convert: Callable[[str], str]) -> dict:
        texts = [line["text"] for line in block["lines"]]
        whole = convert("".join(texts))
        same_length = len(whole) == sum(map(len, texts)) and is_no_space(self._language.profile.key)
        lines, start = [], 0
        for line, text in zip(block["lines"], texts):
            converted = whole[start : start + len(text)] if same_length else convert(text)
            start += len(text)
            lines.append({**line, "text": converted, "converted": self.is_chinese and converted != text})
        separator = "" if is_no_space(self._language.profile.key) else " "
        return {**block, "lines": lines, "text": separator.join(line["text"] for line in lines)}

    def read(self, text_crop: Image.Image) -> str:
        return self._format(self._read_lines(text_crop))

    # The OCR reading as-is (one line per line of the dialog box), or "" if it isn't plausible text in the language.
    def _read_lines(self, text_crop: Image.Image) -> str:
        # Every line of a dialog box matters: the hardsubs "drop narrow lines" heuristic would cut short last lines.
        text = self._engine.read_text(text_crop, drop_narrow_lines=False)
        if not is_plausible_text(text, self._language):
            return ""
        return "\n".join(line.strip() for line in text.splitlines() if line.strip())

    # The names are replaced before the conversion and after it: written in the game's characters or in the converted ones.
    def _format(self, reading: str) -> str:
        text = join_lines(reading, self._language) if self._join else reading
        if text and self._convert_source is not None:
            text = replace_names(text, self._settings.replacements)
            text = convert_text(text, self._convert_source, self._convert_target)
        return replace_names(text, self._settings.replacements).strip()

    def record_line(self) -> None:
        """Counts a new line of the game for the achievements: its OCR engine, and the capture used."""
        language = self._language.profile.key
        activity.record("game_line", language, self._engine.engine_name)
        activity.record("capture", language, self._settings.backend, once=True)

    # `force` (manual trigger) skips the change detection.
    # Returns (result, "") or (None, reason it was skipped).
    # A source of screenshots gives its next one, unless forced: the one read last is then read again.
    def capture(self, force: bool = False) -> tuple[CaptureResult | None, str]:
        if self.takes_shots and not force:
            return self._capture_shot()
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

    # The next screenshot of a source of screenshots: read as it is, like a capture asked for with the key.
    def _capture_shot(self) -> tuple[CaptureResult | None, str]:
        start = time.perf_counter()
        with self._backend_lock:
            shot = self._backend.next_shot()
        if shot is None:
            return None, NO_NEW_SHOT
        screenshot, text_crop = crop_areas(shot, self._settings.screenshot_region, self._settings.text_region)
        reading = self._read_lines(text_crop)
        if not reading:
            return None, "no text detected"
        if self._is_repeat(reading, near_duplicates=False):
            return None, "same text as the previous capture"
        self._last_reading = reading
        ms = round((time.perf_counter() - start) * 1000)
        return CaptureResult(text=self._format(reading), screenshot=screenshot, ms=ms, at=time.monotonic()), ""

    # Called when the page's history is cleared, so the current line can be captured again.
    def forget_last_text(self) -> None:
        self._last_reading = None

    # An exact repeat is always skipped.
    # In continuous mode, a near-duplicate is skipped too with the hardsubs rules, since the area may have flickered.
    # A capture asked for with the key is never skipped for being merely close, since two real lines can differ by a character.
    def _is_repeat(self, reading: str, near_duplicates: bool) -> bool:
        last = self._last_reading
        if last is None:
            return False
        if reading == last:
            return True
        return near_duplicates and segment_builder.lines_are_near_duplicate(
            last,
            reading,
            segment_builder.NEAR_DUPLICATE_MAX_EDITS,
            is_contiguous=False,
        )
