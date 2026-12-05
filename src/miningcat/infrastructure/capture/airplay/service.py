"""The AirPlay receiver as a local service (`python -m miningcat airplay`): it runs while MiningCat does, so that the
phone stays connected while the areas are picked and the capture is started and stopped. MiningCat's processes ask it
for the screen and the sound on 127.0.0.1 (see backend.py), with the API of mirroring/server.py.

It stops when its standard input closes: the process that started it ended (see backend.ensure_service())."""

import asyncio
import sys
import threading

import numpy as np
from aiohttp import web

from miningcat.config.paths import paths
from miningcat.infrastructure.capture.airplay import HOST, NAME, PORT, RECEIVER_PORT
from miningcat.infrastructure.capture.airplay.advertise import AdvertiseError, Advertiser
from miningcat.infrastructure.capture.airplay.pairing import Identity
from miningcat.infrastructure.capture.airplay.receiver import Receiver, StreamPorts
from miningcat.infrastructure.capture.airplay.streams import AUDIO_RATE
from miningcat.infrastructure.capture.audio import AudioRing
from miningcat.infrastructure.capture.mirroring import server
from miningcat.infrastructure.capture.mirroring.playback import Player


def log(message: str) -> None:
    print(f"[airplay] {message}", flush=True)


def api(receiver: Receiver, ring: AudioRing) -> web.Application:
    """The service's API (mirroring/server.py) on the phone mirroring to the receiver."""
    return server.api(receiver, ring)


async def serve() -> None:
    loop = asyncio.get_running_loop()
    ring = AudioRing(AUDIO_RATE)
    player = Player(AUDIO_RATE, log=log)

    def on_audio(samples: np.ndarray) -> None:
        ring.write(samples.mean(axis=0))
        player.play(samples)

    def on_volume(gain: float) -> None:
        player.gain = gain

    receiver = Receiver(
        Identity.load(paths.airplay_identity),
        NAME,
        on_audio=on_audio,
        on_volume=on_volume,
        log=log,
        ports=StreamPorts.after(RECEIVER_PORT),
    )
    try:
        port = await receiver.start(RECEIVER_PORT)
    except OSError:
        port = await receiver.start(0)
        log(f"Port {RECEIVER_PORT} is taken: on {port} instead (a firewall filtering by port would block it)")
    runner = web.AppRunner(api(receiver, ring), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, HOST, PORT).start()
    advertiser = Advertiser(NAME, port, receiver.identity)
    # In a thread: zeroconf's blocking calls, made from this loop, would wait on it (zeroconf joins the running loop).
    await asyncio.to_thread(advertiser.start)
    log(f"Ready: on the phone, Control Center > Screen Mirroring > {NAME} (port {port})")

    stopped = asyncio.Event()
    threading.Thread(target=lambda: (sys.stdin.read(), loop.call_soon_threadsafe(stopped.set)), daemon=True).start()
    try:
        await stopped.wait()
    finally:
        await asyncio.to_thread(advertiser.close)
        player.close()
        await receiver.close()
        await runner.cleanup()


def main() -> None:
    try:
        asyncio.run(serve())
    except AdvertiseError as exc:
        sys.exit(f"Error: {exc}")
    except OSError as exc:
        sys.exit(f"Error: the AirPlay receiver can't start ({exc}). Is it already running?")
