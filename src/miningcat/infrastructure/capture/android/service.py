"""The Android mirroring as a local service (`python -m miningcat android`): it keeps the session with the device while
MiningCat runs, so that its screen is there at once while the areas are picked and the capture is started and stopped,
and connects to it again when it's lost (Wi-Fi, screen locked...). MiningCat's processes ask it for the screen and the
sound on 127.0.0.1 (see backend.py), with mirroring/server.py's API, and:

    POST /session {"serial", "sound"}   mirrors this device (see adb.Device), its sound playing on SOUND_DEVICE or
                                        SOUND_COMPUTER: {"device": its name}, or {"error"} (400)
    GET /session                        the device it mirrors, or connects to again: {"serial", "sound"}, or {} when
                                        none was asked for (it just started, or its session was ended)
    DELETE /session                     ends the session (another capture source was selected): the device's screen
                                        and sound are its own again, and it isn't connected to again: {}

It stops when its standard input closes: the process that started it ended (see backend.SERVICE, a
mirroring/client.LocalService)."""

import asyncio
import sys
import threading
import time

import numpy as np
from aiohttp import web

from miningcat.infrastructure.capture.android import HOST, PORT, SOUND_DEVICE, SOUNDS
from miningcat.infrastructure.capture.android.adb import Adb
from miningcat.infrastructure.capture.android.scrcpy import AUDIO_RATE, Session
from miningcat.infrastructure.capture.audio import AudioRing
from miningcat.infrastructure.capture.base import CaptureError
from miningcat.infrastructure.capture.mirroring import server
from miningcat.infrastructure.capture.mirroring.playback import Player

# After a lost session, this is the delay before connecting again (the Wi-Fi coming back, the device unlocked).
# The delay grows while the device stays away, so that adb isn't asked every few seconds for nothing.
RETRY_S = 2.0
MAX_RETRY_S = 30.0


def log(message: str) -> None:
    print(f"[android] {message}", flush=True)


class Mirror:
    """The session with the device asked for (mirroring/server.py's Mirrored), started again when it ends."""

    def __init__(self, adb: Adb, ring: AudioRing, player: Player, session_class=Session):
        self.adb, self.ring, self.player = adb, ring, player
        self._session_class = session_class
        self.session: Session | None = None
        self.target: tuple[str, str] | None = None  # It is (serial, sound).
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._new_frame: asyncio.Event | None = None
        self._retry_at, self._retry_s = (
            0.0,
            RETRY_S,
        )  # This is the time.monotonic() of the next attempt to connect again.
        self._last_error: str | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop, self._new_frame = loop, asyncio.Event()

    @property
    def device(self) -> str | None:
        return self.session.device_name if self.session and self.session.alive else None

    @property
    def video(self):
        return self.session.screen if self.session and self.session.alive else None

    @property
    def idle(self) -> bool:
        return False  # A still screen sends nothing, so only the session's end says it's gone.

    async def wait_frame(self, timeout: float) -> None:
        self._new_frame.clear()
        try:
            await asyncio.wait_for(self._new_frame.wait(), timeout)
        except TimeoutError:
            pass

    def _on_frame(self) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._new_frame.set)

    def _on_audio(self, samples: np.ndarray) -> None:
        self.ring.write(samples.mean(axis=0))
        session = self.session
        if session is not None and session.play_here:
            self.player.play(samples)

    def start(self, serial: str, sound: str) -> str:
        """Mirrors this device (the session of another one, or with another sound, is closed). Returns its name.
        Raises CaptureError, whatever went wrong (adb, the connection to the device...)."""
        try:
            return self._start(serial, sound)
        except CaptureError:
            raise
        except Exception as exc:
            raise CaptureError(f"The device couldn't be mirrored ({type(exc).__name__}: {exc}).") from exc

    def _start(self, serial: str, sound: str) -> str:
        with self._lock:
            current = self.session
            if current is not None and current.alive and self.target == (serial, sound):
                return current.device_name
            if self.target != (serial, sound):  # Another device's failures don't delay this one.
                self._retry_at, self._retry_s, self._last_error = 0.0, RETRY_S, None
            self.target = (serial, sound)
            self._close()
            device = self.adb.find(serial)
            if device is None:
                raise CaptureError(
                    "The device isn't connected: plug it in with USB, or turn on Wireless debugging on "
                    "it (Developer options), on the same Wi-Fi as this computer."
                )
            session = self._session_class(
                self.adb, device.transport.name, sound, on_frame=self._on_frame, on_audio=self._on_audio, log=log
            )
            session.start()
            session.device_name = device.model
            self.session = session
            log(
                f"Mirroring {session.device_name} over {'USB' if device.transport.usb else 'Wi-Fi'}"
                f"{', its sound on this computer' if session.play_here else ''}"
            )
            self._retry_s, self._last_error = RETRY_S, None
            return session.device_name

    def keep(self, now: float | None = None) -> None:
        """Starts the session again if it ended by itself (called every RETRY_S): at once the first time, then less
        and less often while it fails. Each new reason is logged once."""
        session, target = self.session, self.target
        if target is None or (session is not None and session.alive):
            return
        now = time.monotonic() if now is None else now
        if now < self._retry_at:
            return
        try:
            self.start(*target)
        except CaptureError as exc:
            if str(exc) != self._last_error:
                log(f"Not connected again yet: {exc}")
                self._last_error = str(exc)
            self._retry_at = now + self._retry_s
            self._retry_s = min(self._retry_s * 2, MAX_RETRY_S)

    def _close(self) -> None:
        if self.session is not None:
            self.session.close()
            self.session = None

    def close(self) -> None:
        with self._lock:
            self.target = None
            self._close()


def api(mirror: Mirror, ring: AudioRing) -> web.Application:
    app = server.api(mirror, ring)

    async def session(request):
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        serial, sound = str(body.get("serial") or ""), body.get("sound") or SOUND_DEVICE
        if not serial or sound not in SOUNDS:
            return web.json_response({"error": "A device's serial and where its sound plays are needed."}, status=400)
        try:
            name = await asyncio.to_thread(mirror.start, serial, sound)
        except CaptureError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"device": name})

    async def target(_request):
        serial_sound = mirror.target
        return web.json_response(dict(zip(("serial", "sound"), serial_sound)) if serial_sound else {})

    async def end(_request):
        await asyncio.to_thread(mirror.close)
        return web.json_response({})

    app.router.add_post("/session", session)
    app.router.add_get("/session", target)
    app.router.add_delete("/session", end)
    return app


async def serve() -> None:
    loop = asyncio.get_running_loop()
    ring = AudioRing(AUDIO_RATE)
    player = Player(AUDIO_RATE, log=log)
    mirror = Mirror(Adb(), ring, player)
    mirror.bind(loop)
    runner = web.AppRunner(api(mirror, ring), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, HOST, PORT).start()
    log(f"Ready on {HOST}:{PORT}")

    stopped = asyncio.Event()
    threading.Thread(target=lambda: (sys.stdin.read(), loop.call_soon_threadsafe(stopped.set)), daemon=True).start()
    try:
        while not stopped.is_set():
            try:
                await asyncio.wait_for(stopped.wait(), RETRY_S)
            except TimeoutError:
                try:
                    await asyncio.to_thread(mirror.keep)
                except (
                    Exception
                ) as exc:  # This never ends the service, because the capture goes on asking for the device.
                    log(f"{type(exc).__name__}: {exc}")
    finally:
        await asyncio.to_thread(mirror.close)
        player.close()
        await runner.cleanup()


def main() -> None:
    try:
        asyncio.run(serve())
    except OSError as exc:
        sys.exit(f"Error: the Android service can't start ({exc}). Is it already running?")
