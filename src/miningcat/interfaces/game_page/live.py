"""The Live view: the captured window (or camera, phone) as a video, in JPEG images through a websocket.
Each message is the image's number and capture time (ms since 1970), as two big-endian doubles, then its JPEG.
The text read on the images comes between them: {"type": "text", "blocks": [...]}, whenever it changes.
The page answers "ok" to each image, and tells the Chinese characters it wants: {"convert": "traditional", "simplified"
or ""}. Without it, the text is in those chosen for the capture: told by {"type": "chinese", "target": ...}.
{"freeze": true or false} is the freeze key, pressed, or the page freezing by itself; {"focused": true} tells the page
has the focus. {"fullscreen": true or false} asks for larger images or not.
{"hold": number} keeps an image it was sent: the one it stays on, as the next ones come.
{"read": number}, for one of the last images or the one kept, reads the whole image: {"type": "read", "number",
"blocks", "error"}. Asked again meanwhile, only the last one asked is read next."""

import asyncio
import json
import struct
import time
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor

import cv2
from aiohttp import WSMsgType, web
from PIL import Image

from miningcat.application.game_ocr.capture_audio import CaptureAudio
from miningcat.application.game_ocr.live_lines import LiveLine, LiveLines, SteadyText
from miningcat.application.game_ocr.session import CaptureResult, GameOcrSession
from miningcat.domain.ocr.frame_similarity import frames_are_similar
from miningcat.domain.ocr.regions import FULL_REGION, Region, region_to_pixels
from miningcat.infrastructure.capture import CaptureError
from miningcat.infrastructure.capture.video import VideoFrame, VideoStream
from miningcat.infrastructure.system import foreground

FPS = 30
MAX_DIM = 1920
FULLSCREEN_DIM = 2560
JPEG_QUALITY = 88
HEADER = struct.Struct(">dd")
_CHECK_INTERVAL_S = 1.0
_ACK_TIMEOUT_S = 10
_FRAME_WAIT_S = 0.1
# The last images sent, for the page to have one of them read: the one clicked is hardly older.
_SENT_KEPT = 4
# The text is read again when the text area changed, at most this often...
_READ_PAUSE_S = 0.15
# ...and this often as long as images come: a few characters more in a big area hardly change it.
_READ_AGAIN_S = 1.0
# A box read again this close (in fractions of the screenshot) didn't move.
_BOX_TOLERANCE = 0.005


def encode_frame(frame: VideoFrame, region: Region | None, max_dim: int = MAX_DIM) -> bytes:
    pixels = frame.pixels
    left, top, width, height = region_to_pixels(region or FULL_REGION, pixels.shape[1], pixels.shape[0])
    pixels = pixels[top : top + height, left : left + width]
    scale = max_dim / max(width, height)
    if scale < 1:
        pixels = cv2.resize(
            pixels, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA
        )
    _ok, jpeg = cv2.imencode(".jpg", pixels[:, :, :3], [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return HEADER.pack(frame.number, frame.at * 1000) + jpeg.tobytes()


def same_blocks(first: list[dict], second: list[dict]) -> bool:
    """Whether two readings are the same text in the same place."""
    return len(first) == len(second) and all(
        first_block["text"] == second_block["text"]
        and len(first_block["lines"]) == len(second_block["lines"])
        and all(
            abs(first_edge - second_edge) <= _BOX_TOLERANCE
            for first_edge, second_edge in zip(first_block["box"], second_block["box"])
        )
        for first_block, second_block in zip(first, second)
    )


def text_changed(crop: Image.Image, last_crop: Image.Image, boxes: list[tuple[int, int, int, int]]) -> bool:
    """Whether the text area changed, as a whole or around one of the texts read in it (`boxes`, in pixels of the
    crop): a line that changed is little of a big area, but a converted line hides the new one until it's read."""
    if not frames_are_similar(crop, last_crop):
        return True
    return any(not frames_are_similar(crop.crop(box), last_crop.crop(box)) for box in boxes)


class LiveVideo:
    """The session's video and the text read on it, running while at least one page watches.
    `executor`: the captures' single thread (the OCR engine isn't thread-safe)."""

    def __init__(
        self,
        session: GameOcrSession,
        executor: Executor | None = None,
        fps: int = FPS,
        audio: CaptureAudio | None = None,
        on_line: Callable[[CaptureResult, str], Awaitable[None]] | None = None,
    ):
        self._session, self._executor, self._fps = session, executor, fps
        self.audio, self._lines = audio, LiveLines()
        # Called with each line to add to the history, and its id (None: the history isn't filled by the live text).
        self._on_line = on_line
        self.target: str | None = None  # These are the history's Chinese characters, the last ones chosen in a page.
        self._told: deque[tuple[LiveLine, list[LiveLine]]] = deque()
        self._teller: asyncio.Task | None = None
        self.frozen = False  # This tells whether the pages show a frozen image (the freeze key).
        self._browser = None  # This is the pages' window, the last time one had the focus.
        self._game = None  # This is the window that had the focus when the freeze key was pressed.
        self._reader: asyncio.Task | None = None
        self.blocks: list[dict] = []
        self.version = 0  # This is the version of `blocks`.
        self._viewers = 0
        self._lock = asyncio.Lock()
        self._stream: VideoStream | None = None

    def line_audio(self, line_id: str) -> dict | None:
        """The clip of a live line (see CaptureAudio.cut()), None without its sound."""
        line = self._lines.get(line_id)
        if self.audio is None:
            return None
        if line is not None:
            self.audio.add_line(line.id, line.at, line.end)
        return self.audio.cut(line_id)

    def history_cleared(self) -> None:
        self._lines.clear_history()
        self._told.clear()

    # The history is filled by its own task: encoding and sending it doesn't delay the text, nor stop with the video.
    def _tell(self, lines: list[LiveLine]) -> None:
        if self._on_line is None or not lines:
            return
        # Lines that appeared together, read on the same screenshot, are one entry.
        groups: dict[int, list[LiveLine]] = {}
        for line in lines:
            groups.setdefault(id(line.screenshot), []).append(line)
        for group in groups.values():
            longest = max(group, key=lambda line: len(line.text))
            if self.audio is not None:
                self.audio.add_line(longest.id, longest.at, longest.end)
            self._told.append((longest, group))
        if self._teller is None or self._teller.done():
            self._teller = asyncio.create_task(self._send_told())

    async def _send_told(self) -> None:
        while self._told:
            longest, group = self._told.popleft()
            try:
                blocks = await asyncio.to_thread(
                    self._session.convert_blocks, [line.block for line in group], self.target
                )
                await self._on_line(
                    CaptureResult(
                        text="\n".join(block["text"] for block in blocks),
                        ms=0,
                        screenshot=longest.screenshot,
                        at=longest.at,
                        appeared=True,
                    ),
                    longest.id,
                )
            except Exception as exc:  # The next lines are told anyway.
                print(f"[live history] failed: {exc}", flush=True)

    async def page_focused(self) -> None:
        self._browser = await asyncio.to_thread(foreground.foreground)

    async def toggle_freeze(self) -> bool:
        """The freeze key: the image freezes and the page comes to the front, then the game does again. False when no
        page is watching."""
        if self._viewers == 0:
            return False
        self.frozen = not self.frozen
        front = await asyncio.to_thread(foreground.foreground)
        if self.frozen:
            self._game = front if front != self._browser else None
            if self._game is not None:
                await asyncio.to_thread(foreground.activate, self._browser)
        elif front == self._browser:  # The focus doesn't go back if the user went elsewhere meanwhile.
            await asyncio.to_thread(foreground.activate, self._game)
        return True

    async def read_whole(self, frame: VideoFrame) -> list[dict]:
        """The text of a whole image, out of the text area too."""
        screenshot, _crop = await asyncio.to_thread(self._session.crop, frame)
        return await asyncio.get_running_loop().run_in_executor(
            self._executor, self._session.read_blocks, screenshot, FULL_REGION
        )

    @property
    def session(self) -> GameOcrSession:
        return self._session

    def region(self) -> Region | None:
        return self._session.screenshot_region

    async def join(self) -> VideoStream:
        async with self._lock:
            if self._stream is None:
                self.target = self._session.chinese_target
                self._stream = await asyncio.to_thread(self._session.open_video, self._fps)
                if self._executor is not None:
                    self._reader = asyncio.create_task(self._read_text(self._stream))
            self._viewers += 1
            return self._stream

    async def leave(self) -> None:
        async with self._lock:
            self._viewers -= 1
            if self._viewers == 0:
                self._stream = None
                if self._reader is not None:
                    self._reader.cancel()
                    self._reader = None
                gone, told = self._lines.close(time.monotonic())
                for line in gone:
                    if self.audio is not None:
                        self.audio.end_line(line.id, line.end)
                self._tell(told)
                self.frozen = False
                self.blocks, self.version = [], self.version + 1
                await asyncio.to_thread(self._session.close_video)

    async def _read_text(self, stream: VideoStream) -> None:
        loop = asyncio.get_running_loop()
        number, last_crop, boxes, read_at, told = 0, None, [], 0.0, None
        steady = SteadyText()  # This is what's shown and followed as lines, without the slips of the OCR.
        looked = previous = time.monotonic()  # These are the last two times the images were looked at.
        while True:
            try:
                frame = await asyncio.to_thread(stream.wait_next, number, 0.25)
                previous, looked = looked, time.monotonic()
                self._tell(self._lines.settled(time.monotonic()))
                if frame is None:
                    if steady.unsure:
                        number -= 1  # A still image is read again, to be sure of what it shows.
                    continue
                number = frame.number
                screenshot, crop = await asyncio.to_thread(self._session.crop, frame)
                if (
                    last_crop is not None
                    and not steady.unsure  # A text read once waits for the next image to tell whether it's a slip.
                    and time.monotonic() - read_at < _READ_AGAIN_S
                    and not await asyncio.to_thread(text_changed, crop, last_crop, boxes)
                ):
                    # A change too small to be read now is read in a moment, even if no other image comes.
                    number -= 1
                    await asyncio.sleep(_READ_PAUSE_S)
                    continue
                read = await loop.run_in_executor(self._executor, self._session.read_blocks, screenshot)
                last_crop, read_at, told = crop, time.monotonic(), None
                blocks, followed = steady.update(read)
                for line in self._lines.update(followed, previous, time.monotonic(), screenshot):
                    if self.audio is not None:
                        self.audio.end_line(line.id, line.end)
                boxes = self._session.text_boxes(
                    read, screenshot
                )  # These boxes show where the text really is, to see it change.
                if not same_blocks(blocks, self.blocks):
                    self.blocks, self.version = blocks, self.version + 1
            except Exception as exc:  # The video goes on without its text.
                if str(exc) != told:
                    told = str(exc)
                    print(f"[live text] failed: {exc}", flush=True)
                await asyncio.sleep(1)
            await asyncio.sleep(_READ_PAUSE_S)


LIVE_KEY = web.AppKey("live", LiveVideo)


async def handle_live(request: web.Request) -> web.StreamResponse:
    live = request.app[LIVE_KEY]
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    try:
        stream = await live.join()
    except CaptureError as exc:
        await ws.send_json({"type": "error", "message": str(exc)})
        await ws.close()
        return ws
    try:
        await _send_video(ws, stream, live)
    except TimeoutError, ConnectionResetError:
        pass
    finally:
        await asyncio.shield(live.leave())
    return ws


def chinese_choice(message: str) -> str | None:
    """The characters a page asks for ("": as read), None when the message isn't about them."""
    try:
        choice = json.loads(message).get("convert")
    except ValueError, AttributeError:
        return None
    return choice if choice in ("", "traditional", "simplified") else None


def boolean(message: str, key: str) -> bool | None:
    """A choice told by a page, None when the message isn't about it."""
    try:
        choice = json.loads(message).get(key)
    except ValueError, AttributeError:
        return None
    return choice if isinstance(choice, bool) else None


def image_number(message: str, key: str) -> int | None:
    """The number of the image a page wants read ("read") or kept ("hold")."""
    try:
        number = json.loads(message).get(key)
    except ValueError, AttributeError:
        return None
    return number if isinstance(number, int) and not isinstance(number, bool) else None


# The next image is sent once the page has drawn the previous one (it answers each): they never pile up in between.
async def _send_video(ws: web.WebSocketResponse, stream: VideoStream, live: LiveVideo) -> None:
    number, checked, told, text = 0, time.monotonic(), None, -1
    size, frozen = MAX_DIM, False
    sent: deque[VideoFrame] = deque(maxlen=_SENT_KEPT)
    held: VideoFrame | None = None
    reading: tuple[int, asyncio.Task] | None = None
    asked_next: VideoFrame | None = None
    target = live.session.chinese_target
    if live.session.is_chinese:
        await ws.send_json({"type": "chinese", "target": target or ""})
    while not ws.closed:
        frame = await asyncio.to_thread(stream.wait_next, number, _FRAME_WAIT_S)
        if time.monotonic() - checked >= _CHECK_INTERVAL_S:
            checked = time.monotonic()
            await asyncio.to_thread(stream.check)
        if stream.error != told:
            told = stream.error
            await ws.send_json({"type": "error", "message": told})  # A None message means it works again.
        if live.frozen != frozen and sent:  # A page freezes on an image.
            frozen = live.frozen
            await ws.send_json({"type": "freeze", "on": frozen})
        if live.version != text:
            text = live.version
            await ws.send_json(
                {"type": "text", "blocks": await asyncio.to_thread(live.session.convert_blocks, live.blocks, target)}
            )
        if reading is not None and reading[1].done():
            (asked, task), reading = reading, None
            blocks, error = [], None
            try:
                blocks = await asyncio.to_thread(live.session.convert_blocks, task.result(), target)
            except Exception as exc:
                error = str(exc)
                print(f"[live text] failed: {exc}", flush=True)
            await ws.send_json({"type": "read", "number": asked, "blocks": blocks, "error": error})
        if reading is None and asked_next is not None:
            reading = asked_next.number, asyncio.create_task(live.read_whole(asked_next))
            asked_next = None
        if frame is None:
            # A page that closed is only noticed when reading or writing.
            await ws.send_json({"type": "idle"})
        else:
            number = frame.number
            sent.append(frame)
            await ws.send_bytes(await asyncio.to_thread(encode_frame, frame, live.region(), size))
        while True:
            message = await ws.receive(timeout=_ACK_TIMEOUT_S)
            if message.type != WSMsgType.TEXT:
                return
            if message.data == "ok":
                break
            chosen = chinese_choice(message.data)
            if chosen is not None:
                target, text = chosen or None, -1
                live.target = target
            choice = boolean(message.data, "freeze")
            if choice is not None:
                live.frozen = frozen = choice
            if boolean(message.data, "focused"):
                await live.page_focused()
            fullscreen = boolean(message.data, "fullscreen")
            if fullscreen is not None:
                size = FULLSCREEN_DIM if fullscreen else MAX_DIM
                number = 0  # The image shown is sent again, since a still window sends no other.
            kept = image_number(message.data, "hold")
            if kept is not None:
                held = next(
                    (candidate for candidate in (*sent, held) if candidate is not None and candidate.number == kept),
                    None,
                )
            asked = image_number(message.data, "read")
            if asked is not None:
                asked_next = next(
                    (candidate for candidate in (*sent, held) if candidate is not None and candidate.number == asked),
                    None,
                )
                if asked_next is None:
                    await ws.send_json(
                        {"type": "read", "number": asked, "blocks": [], "error": "This image is gone: try again."}
                    )
