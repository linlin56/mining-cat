import asyncio
import base64
import io
import itertools
import math
import time
import uuid
import webbrowser
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiohttp import WSMsgType, web
from PIL import Image

from miningcat.application import activity
from miningcat.application.game_ocr.capture_audio import CaptureAudio
from miningcat.application.game_ocr.session import NO_NEW_SHOT, CaptureResult, GameOcrSession
from miningcat.domain.languages import Language
from miningcat.infrastructure.capture import CaptureError
from miningcat.infrastructure.hotkeys import Hotkey
from miningcat.interfaces.game_page import live
from miningcat.interfaces.game_page.access import local_only
from miningcat.interfaces.game_page.address import DEFAULT_HOST, DEFAULT_PORT, page_url

DEFAULT_INTERVAL_S = 0.5

PAGE_FILE = Path(__file__).parent / "page.html"
STYLE_FILE = Path(__file__).parent / "page.css"
# Bootstrap, its icons and MiningCat's colours are the web GUI's own files.
WEB_STATIC_DIR = Path(__file__).parent.parent / "web" / "static"

_HISTORY_MAX = 200
_HISTORY_REPLAY = 20
# Retina captures are huge: the page only needs a readable screenshot.
_SCREENSHOT_MAX_DIM = 1600
# After a capture error (window closed, permission revoked...), wait longer before retrying, to avoid flooding the log.
_ERROR_BACKOFF_S = 3.0
# How often the clips of the lines that are over are cut (see CaptureAudio.due()).
_AUDIO_CUT_INTERVAL_S = 1.0
SILENT_REASON = "the line's recording is silent (is the sound input muted?)"


def encode_screenshot(image: Image.Image) -> str:
    image = image.copy()
    image.thumbnail((_SCREENSHOT_MAX_DIM, _SCREENSHOT_MAX_DIM))
    buf = io.BytesIO()
    image.save(buf, format="webp", quality=88)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


# `audio`: the capture's line is being recorded; its clip is told later by an "audio" message (see Hub.audio()).
def build_payload(result: CaptureResult, capture_id: str = "", audio: bool = False) -> dict:
    return {
        "type": "capture",
        "id": capture_id,
        "audio": audio,
        "text": result.text,
        "image": encode_screenshot(result.screenshot),
        "ts": time.strftime("%H:%M:%S"),
        "ms": result.ms,
    }


class Hub:
    # `on_line` runs for each new line of the history (not a live line that went on).
    def __init__(self, on_line: Callable[[], None] = lambda: None):
        self.sockets: set = set()
        self.history: list[dict] = []
        self._on_line = on_line

    async def broadcast(self, payload: dict) -> None:
        # A live line that went on after a pause takes the place of its beginning.
        index = next(
            (
                position
                for position, sent in enumerate(self.history)
                if payload.get("live") and sent.get("id") == payload["id"]
            ),
            None,
        )
        if index is None:
            self.history = (self.history + [payload])[-_HISTORY_MAX:]
            await asyncio.to_thread(self._on_line)
        else:
            self.history = [*self.history[:index], payload, *self.history[index + 1 :]]
        await self._send_all(payload)

    # The clip of a capture's line, once cut: kept in the capture's payload too, for the tabs opened later.
    async def audio(self, info: dict) -> None:
        for payload in self.history:
            if payload.get("id") == info["id"]:
                payload["audio"] = info
        await self._send_all({"type": "audio", **info})

    # A message for the open tabs only, not replayed to the ones opened later (a capture asked for that gave nothing).
    async def notice(self, payload: dict) -> None:
        await self._send_all(payload)

    async def clear(self) -> None:
        self.history = []
        await self._send_all({"type": "clear"})

    async def _send_all(self, payload: dict) -> None:
        dead = []
        for ws in list(self.sockets):  # Tabs come and go meanwhile.
            try:
                await ws.send_json(payload)
            except ConnectionResetError:
                dead.append(ws)
        for ws in dead:
            self.sockets.discard(ws)


SESSION_KEY = web.AppKey("session", GameOcrSession)
LANGUAGE_KEY = web.AppKey("language", Language)
HUB_KEY = web.AppKey("hub", Hub)
EXECUTOR_KEY = web.AppKey("executor", ThreadPoolExecutor)
AUTO_KEY = web.AppKey("auto", bool)
HOTKEY_KEY = web.AppKey("hotkey", object)  # It holds a Hotkey or None.
PORT_KEY = web.AppKey("port", int)
INTERVAL_KEY = web.AppKey("interval", float)
AUDIO_KEY = web.AppKey("audio", object)  # It holds a CaptureAudio or None.
# The captures' ids: unique across runs too, as a page left open keeps the captures of the previous run.
IDS_KEY = web.AppKey("ids", object)


# Captures in the single-thread executor (backends and OCR engines aren't thread-safe), then pushes the result to every tab.
async def capture_and_broadcast(app: web.Application, force: bool) -> tuple[dict | None, str]:
    session: GameOcrSession = app[SESSION_KEY]
    loop = asyncio.get_running_loop()
    try:
        result, reason = await loop.run_in_executor(app[EXECUTOR_KEY], session.capture, force)
    except CaptureError as exc:
        if force:
            print(f"[capture] failed: {exc}", flush=True)
            await app[HUB_KEY].notice({"type": "failed", "reason": str(exc)})
        raise
    if result is None:
        # Asked for (the capture key, the page's button), or a screenshot that arrived: said in the log and the page, else it looks like nothing happened.
        # Continuous capture skips most looks at the text area, silently.
        if force or (session.takes_shots and reason != NO_NEW_SHOT):
            print(f"[capture] skipped: {reason}", flush=True)
            await app[HUB_KEY].notice({"type": "skipped", "reason": reason})
        return None, reason
    audio: CaptureAudio | None = app[AUDIO_KEY]
    payload = build_payload(result, next(app[IDS_KEY]), audio is not None)
    # Made by itself (continuous capture), not asked for: the page only shows it with a new word (as the live lines).
    # A folder's screenshots were chosen: all of them are shown.
    if not force and not session.takes_shots:
        payload["auto"] = True
    await app[HUB_KEY].broadcast(payload)
    if audio is not None:
        for info in audio.add(payload["id"], result.at, result.appeared):
            if info is not None:
                await tell_audio(app, info)
    print(f"[capture] {payload['ms']} ms - {result.text[:60]}", flush=True)
    return payload, ""


# This tells the clip of a capture's line once cut, and a silent clip like a skipped capture.
# Otherwise the cards would have no sound without anything telling why, since a muted microphone records zeros.
# The capture's id lets a page that doesn't show the capture (no new word in it) say nothing.
async def tell_audio(app: web.Application, info: dict) -> None:
    if info.pop("silent", False):
        print(f"[capture] no sound: {SILENT_REASON}", flush=True)
        await app[HUB_KEY].notice({"type": "silent", "id": info["id"], "reason": SILENT_REASON})
    await app[HUB_KEY].audio(info)


async def _auto_capture_loop(app: web.Application) -> None:
    interval = app[INTERVAL_KEY]
    last_error = None
    while True:
        delay = interval
        try:
            await capture_and_broadcast(app, force=False)
            last_error = None
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if str(exc) != last_error:
                print(f"[auto capture] failed: {exc}", flush=True)
                last_error = str(exc)
                # Screenshots that stop arriving (folder moved, disk unplugged) would otherwise go unnoticed.
                if app[SESSION_KEY].takes_shots:
                    await app[HUB_KEY].notice({"type": "failed", "reason": str(exc)})
            delay = max(interval, _ERROR_BACKOFF_S)
        await asyncio.sleep(delay)


async def _audio_cut_loop(app: web.Application) -> None:
    audio: CaptureAudio = app[AUDIO_KEY]
    while True:
        await asyncio.sleep(_AUDIO_CUT_INTERVAL_S)
        for clips in (audio, app[live.LIVE_KEY].audio):
            for capture_id in clips.due() if clips is not None else ():
                info = clips.cut(capture_id)
                if info is not None:
                    await tell_audio(app, info)


async def _audio_cut_ctx(app: web.Application):
    task = asyncio.create_task(_audio_cut_loop(app))
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def _auto_capture_ctx(app: web.Application):
    task = asyncio.create_task(_auto_capture_loop(app))
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


# This listens to a global key until the server stops.
# A key that can't be set up, such as for a missing permission, is explained in the log without stopping the capture.
# The page's buttons still work.
async def _key_ctx(app: web.Application, hotkey: Hotkey, action, path: str):
    loop = asyncio.get_running_loop()

    def report(future) -> None:
        exc = future.exception()
        if exc is not None and not isinstance(exc, CaptureError):  # A CaptureError was told already.
            print(f"[{path}] failed: {exc}", flush=True)

    # Called from the hotkey's own thread.
    def on_press() -> None:
        asyncio.run_coroutine_threadsafe(action(app), loop).add_done_callback(report)

    started = False
    try:
        hotkey.start(on_press, page_url(app[PORT_KEY]) + path)
        started = True
        print(f"Key:       press {hotkey.key} to {path}", flush=True)
    except Exception as exc:
        print(f"[{path} key] {hotkey.key} unavailable: {exc}", flush=True)
    yield
    if started:
        hotkey.stop()


async def handle_capture(request: web.Request) -> web.Response:
    try:
        payload, reason = await capture_and_broadcast(request.app, force=True)
    except CaptureError as exc:
        return web.json_response({"error": str(exc)}, status=500)
    if payload is None:
        return web.json_response({"skipped": reason})
    return web.json_response({"ok": True, "ms": payload["ms"]})


async def toggle_freeze(app: web.Application) -> bool:
    frozen = await app[live.LIVE_KEY].toggle_freeze()
    if not frozen:
        await app[HUB_KEY].notice({"type": "skipped", "reason": "open the Live view first, to freeze it"})
    return frozen


async def handle_freeze(request: web.Request) -> web.Response:
    return web.json_response({"ok": await toggle_freeze(request.app)})


async def handle_clear(request: web.Request) -> web.Response:
    request.app[SESSION_KEY].forget_last_text()
    request.app[live.LIVE_KEY].history_cleared()
    await request.app[HUB_KEY].clear()
    return web.json_response({"ok": True})


# The clip of a capture's line, cut now if its line isn't over yet (a word of it was looked up: a card is coming).
# Asked for by MiningCat's server (blueprints/game.py), not by the page.
async def handle_audio_info(request: web.Request) -> web.Response:
    capture_id = request.match_info["id"]
    if capture_id.startswith("live-"):
        info = request.app[live.LIVE_KEY].line_audio(capture_id)
    else:
        audio: CaptureAudio | None = request.app[AUDIO_KEY]
        info = audio.cut(capture_id) if audio is not None else None
    if info is None:
        return web.json_response({"error": "This capture has no sound (any more)."}, status=404)
    await tell_audio(request.app, info)
    return web.json_response(info)


# A span of a capture's clip as WAV: ?start=&end= in seconds from the clip's start.
async def handle_audio(request: web.Request) -> web.Response:
    audio: CaptureAudio | None = (
        request.app[live.LIVE_KEY].audio if request.match_info["id"].startswith("live-") else request.app[AUDIO_KEY]
    )
    try:
        start, end = float(request.query["start"]), float(request.query["end"])
    except KeyError, ValueError:
        return web.json_response({"error": "start and end are needed, in seconds."}, status=400)
    if not (math.isfinite(start) and math.isfinite(end)):
        return web.json_response({"error": "start and end are needed, in seconds."}, status=400)
    data = audio.wav(request.match_info["id"], start, end) if audio is not None else None
    if data is None:
        return web.json_response({"error": "This capture has no sound (any more)."}, status=404)
    return web.Response(body=data, content_type="audio/wav")


async def handle_ws(request: web.Request) -> web.WebSocketResponse:
    hub: Hub = request.app[HUB_KEY]
    ws = web.WebSocketResponse(max_msg_size=32 * 1024 * 1024)
    await ws.prepare(request)
    hub.sockets.add(ws)
    # A folder's screenshots: all of them (the last _HISTORY_MAX), they're the page's content (a window's captures: the last _HISTORY_REPLAY).
    replay = hub.history if request.app[SESSION_KEY].takes_shots else hub.history[-_HISTORY_REPLAY:]
    for item in replay:
        await ws.send_json(item)
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        hub.sockets.discard(ws)
    return ws


async def handle_index(request: web.Request) -> web.Response:
    language: Language = request.app[LANGUAGE_KEY]
    await asyncio.to_thread(activity.record, "game_page", language.profile.key, once=True)
    html = PAGE_FILE.read_text(encoding="utf-8")
    html = (
        html.replace("{{LANG}}", language.profile.ocr_lang_apple)
        .replace("{{AUTO}}", "true" if request.app[AUTO_KEY] else "false")
        .replace("{{HOTKEY}}", request.app[HOTKEY_KEY].key if request.app[HOTKEY_KEY] else "")
    )
    return web.Response(text=html, content_type="text/html")


async def handle_style(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(STYLE_FILE)


def create_app(
    session: GameOcrSession,
    language: Language,
    auto: bool = False,
    interval: float = DEFAULT_INTERVAL_S,
    hotkey: Hotkey | None = None,
    port: int = DEFAULT_PORT,
    audio: CaptureAudio | None = None,
    live_audio: CaptureAudio | None = None,
    freeze_hotkey: Hotkey | None = None,
) -> web.Application:
    app = web.Application(middlewares=[local_only])
    app[SESSION_KEY] = session
    app[LANGUAGE_KEY] = language
    app[HUB_KEY] = Hub(lambda: session.record_line())
    app[EXECUTOR_KEY] = ThreadPoolExecutor(max_workers=1, thread_name_prefix="game-ocr")
    app[AUTO_KEY] = auto
    app[INTERVAL_KEY] = interval
    app[HOTKEY_KEY] = hotkey
    app[PORT_KEY] = port
    app[AUDIO_KEY] = audio
    run = uuid.uuid4().hex[:8]
    app[IDS_KEY] = (f"{run}-{number}" for number in itertools.count(1))
    app.router.add_get("/", handle_index)
    app.router.add_get("/page.css", handle_style)
    app.router.add_static("/static/", WEB_STATIC_DIR)
    app.router.add_get("/ws", handle_ws)

    # A line of the live text, in the history like a capture.
    async def add_line(result: CaptureResult, line_id: str) -> None:
        payload = await asyncio.to_thread(build_payload, result, line_id, live_audio is not None)
        await app[HUB_KEY].broadcast({**payload, "live": True})

    app[live.LIVE_KEY] = live.LiveVideo(
        session,
        app[EXECUTOR_KEY],
        audio=live_audio,
        # Continuous capture fills the history already.
        on_line=None if auto else add_line,
    )
    app.router.add_get("/live", live.handle_live)
    app.router.add_post("/capture", handle_capture)
    app.router.add_post("/freeze", handle_freeze)
    app.router.add_post("/clear", handle_clear)
    app.router.add_post("/audio/{id}", handle_audio_info)
    app.router.add_get("/audio/{id}.wav", handle_audio)
    if audio is not None:
        app.cleanup_ctx.append(_audio_cut_ctx)
    if auto:
        app.cleanup_ctx.append(_auto_capture_ctx)
    if hotkey is not None:
        app.cleanup_ctx.append(
            lambda app: _key_ctx(app, hotkey, lambda app: capture_and_broadcast(app, force=True), "capture")
        )
    if freeze_hotkey is not None:
        app.cleanup_ctx.append(lambda app: _key_ctx(app, freeze_hotkey, toggle_freeze, "freeze"))

    async def shutdown_executor(app):
        app[EXECUTOR_KEY].shutdown(wait=False, cancel_futures=True)

    app.on_cleanup.append(shutdown_executor)
    return app


# Blocks until the server is stopped (Ctrl+C, or SIGTERM from the GUI's Stop button).
def run(app: web.Application, port: int = DEFAULT_PORT, open_browser: bool = True) -> None:
    if open_browser:
        # The on_startup hook runs just before the socket starts listening, so this waits a moment.
        async def open_page(_app):
            asyncio.get_running_loop().call_later(0.5, webbrowser.open, page_url(port))

        app.on_startup.append(open_page)
    web.run_app(app, host=DEFAULT_HOST, port=port, print=None)
