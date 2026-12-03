"""The Live view: the captured window (or camera, phone) as a video, in JPEG images through a websocket.
Each message is the image's number and capture time (ms since 1970), as two big-endian doubles, then its JPEG.
The text read on the images comes between them: {"type": "text", "blocks": [...]}, whenever it changes."""
import asyncio
import struct
import time
from concurrent.futures import Executor
from urllib.parse import urlsplit

import cv2
from aiohttp import WSMsgType, web

from miningcat.application.game_ocr.session import GameOcrSession
from miningcat.domain.ocr.frame_similarity import frames_are_similar
from miningcat.domain.ocr.regions import FULL_REGION, Region, region_to_pixels
from miningcat.infrastructure.capture import CaptureError
from miningcat.infrastructure.capture.video import VideoFrame, VideoStream

FPS = 30
MAX_DIM = 1280
JPEG_QUALITY = 75
HEADER = struct.Struct(">dd")
_CHECK_INTERVAL_S = 1.0
_ACK_TIMEOUT_S = 10
_FRAME_WAIT_S = 0.1
# The text is read again when the text area changed, at most this often...
_READ_PAUSE_S = 0.15
# ...and this often as long as images come: a few characters more in a big area hardly change it.
_READ_AGAIN_S = 1.0
# A box read again this close (in fractions of the screenshot) didn't move.
_BOX_TOLERANCE = 0.005
_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def encode_frame(frame: VideoFrame, region: Region | None) -> bytes:
    pixels = frame.pixels
    x, y, w, h = region_to_pixels(region or FULL_REGION, pixels.shape[1], pixels.shape[0])
    pixels = pixels[y:y + h, x:x + w]
    scale = MAX_DIM / max(w, h)
    if scale < 1:
        pixels = cv2.resize(pixels, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    _ok, jpeg = cv2.imencode(".jpg", pixels[:, :, :3], [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return HEADER.pack(frame.number, frame.at * 1000) + jpeg.tobytes()


def same_blocks(a: list[dict], b: list[dict]) -> bool:
    """Whether two readings are the same text in the same place."""
    return len(a) == len(b) and all(
        x["text"] == y["text"] and len(x["lines"]) == len(y["lines"])
        and all(abs(p - q) <= _BOX_TOLERANCE for p, q in zip(x["box"], y["box"])) for x, y in zip(a, b))


class LiveVideo:
    """The session's video and the text read on it, running while at least one page watches.
    `executor`: the captures' single thread (the OCR engine isn't thread-safe)."""

    def __init__(self, session: GameOcrSession, executor: Executor | None = None, fps: int = FPS):
        self._session, self._executor, self._fps = session, executor, fps
        self._reader: asyncio.Task | None = None
        self.blocks: list[dict] = []
        self.version = 0  # of `blocks`
        self._viewers = 0
        self._lock = asyncio.Lock()
        self._stream: VideoStream | None = None

    def region(self) -> Region | None:
        return self._session.screenshot_region

    async def join(self) -> VideoStream:
        async with self._lock:
            if self._stream is None:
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
                self.blocks, self.version = [], self.version + 1
                await asyncio.to_thread(self._session.close_video)

    async def _read_text(self, stream: VideoStream) -> None:
        loop = asyncio.get_running_loop()
        number, last_crop, read_at, told = 0, None, 0.0, None
        while True:
            try:
                frame = await asyncio.to_thread(stream.wait_next, number, 0.25)
                if frame is None:
                    continue
                number = frame.number
                screenshot, crop = await asyncio.to_thread(self._session.crop, frame)
                if (last_crop is not None and time.monotonic() - read_at < _READ_AGAIN_S
                        and await asyncio.to_thread(frames_are_similar, crop, last_crop)):
                    # a change too small to be read now still is in a moment, even if no other image comes
                    number -= 1
                    await asyncio.sleep(_READ_PAUSE_S)
                    continue
                blocks = await loop.run_in_executor(self._executor, self._session.read_blocks, screenshot)
                last_crop, read_at, told = crop, time.monotonic(), None
                if not same_blocks(blocks, self.blocks):
                    self.blocks, self.version = blocks, self.version + 1
            except Exception as exc:  # the video goes on without its text
                if str(exc) != told:
                    told = str(exc)
                    print(f"[live text] failed: {exc}", flush=True)
                await asyncio.sleep(1)
            await asyncio.sleep(_READ_PAUSE_S)


LIVE_KEY = web.AppKey("live", LiveVideo)


# Browsers let any website open a websocket to this computer: only MiningCat's own pages may watch the screen.
def allowed_origin(origin: str | None) -> bool:
    return origin is None or urlsplit(origin).hostname in _LOCAL_HOSTS


async def handle_live(request: web.Request) -> web.StreamResponse:
    if not allowed_origin(request.headers.get("Origin")):
        return web.Response(status=403)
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
    except (ConnectionResetError, asyncio.TimeoutError):
        pass
    finally:
        await asyncio.shield(live.leave())
    return ws


# The next image is sent once the page has drawn the previous one (it answers each): they never pile up in between.
async def _send_video(ws: web.WebSocketResponse, stream: VideoStream, live: LiveVideo) -> None:
    number, checked, told, text = 0, time.monotonic(), None, -1
    while not ws.closed:
        frame = await asyncio.to_thread(stream.wait_next, number, _FRAME_WAIT_S)
        if time.monotonic() - checked >= _CHECK_INTERVAL_S:
            checked = time.monotonic()
            await asyncio.to_thread(stream.check)
        if stream.error != told:
            told = stream.error
            await ws.send_json({"type": "error", "message": told})  # None: it works again
        if live.version != text:
            text = live.version
            await ws.send_json({"type": "text", "blocks": live.blocks})
        if frame is None:
            # a page that closed is only seen when reading or writing
            await ws.send_json({"type": "idle"})
        else:
            number = frame.number
            await ws.send_bytes(await asyncio.to_thread(encode_frame, frame, live.region()))
        message = await ws.receive(timeout=_ACK_TIMEOUT_S)
        if message.type != WSMsgType.TEXT:
            return
