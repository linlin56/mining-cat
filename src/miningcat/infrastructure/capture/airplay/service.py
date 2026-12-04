"""The AirPlay receiver as a local service (`python -m miningcat airplay`): it runs while MiningCat does, so that the
phone stays connected while the areas are picked and the capture is started and stopped. MiningCat's processes ask it
for the screen and the sound on 127.0.0.1 (see backend.py):

    GET /status                 {"device": the phone's name or null, "idle": it went quiet, "width", "height", "frames"}
    GET /frame                  the latest image: raw RGB, its size in the X-Width and X-Height headers, X-Frame its
                                number (404: none, 410: the phone went quiet). Raw, as it's local: encoding it would
                                take longer than sending it. ?after=number waits for another image (204: none came)
    GET /audio?start=&end=      the sound between two time.monotonic() times: mono float32 at X-Rate Hz, X-Start being
                                the time of its first sample (the clock is the system's, shared by MiningCat's processes)

It stops when its standard input closes: the process that started it ended (see backend.ensure_service())."""

import asyncio
import sys
import threading
import time

import numpy as np
from aiohttp import web

from miningcat.config.paths import paths
from miningcat.infrastructure.capture.airplay import HOST, NAME, PORT, RECEIVER_PORT
from miningcat.infrastructure.capture.airplay.advertise import AdvertiseError, Advertiser
from miningcat.infrastructure.capture.airplay.pairing import Identity
from miningcat.infrastructure.capture.airplay.playback import Player
from miningcat.infrastructure.capture.airplay.receiver import Receiver, StreamPorts
from miningcat.infrastructure.capture.airplay.streams import AUDIO_RATE
from miningcat.infrastructure.capture.audio import AudioRing

# How long /frame?after= waits for a new image.
FRAME_WAIT_S = 1.0


def log(message: str) -> None:
    print(f"[airplay] {message}", flush=True)


def api(receiver: Receiver, ring: AudioRing) -> web.Application:
    app = web.Application()
    # The latest image as sent: converted once, however often it's asked for (continuous capture asks twice a second,
    # the phone's screen often stays the same).
    # "number" goes on from one mirroring to the next, when "frames" starts over.
    converted = {"video": None, "frames": -1, "number": 0, "body": b"", "size": (0, 0)}
    converting = asyncio.Lock()

    async def status(_request):
        video = receiver.video
        frame = video.frame if video else None
        return web.json_response(
            {
                "device": receiver.device,
                "frames": video.frames if video else 0,
                "idle": receiver.mirroring is not None and receiver.mirroring.idle,
                "width": frame.width if frame else 0,
                "height": frame.height if frame else 0,
            }
        )

    def is_converted(video) -> bool:
        return converted["video"] is video and converted["frames"] == video.frames

    async def frame(request):
        try:
            after = int(request.query.get("after", 0))
        except ValueError:
            return web.json_response({"error": "after is an image's number."}, status=400)
        deadline = time.monotonic() + FRAME_WAIT_S
        while True:
            video = receiver.video
            if video is None or video.frame is None:
                return web.json_response({"error": "Nothing is mirrored to MiningCat."}, status=404)
            if receiver.mirroring.idle:
                return web.json_response({"error": "The phone went quiet."}, status=410)
            if not after or not is_converted(video) or converted["number"] != after:
                break
            left = deadline - time.monotonic()
            if left <= 0:
                return web.Response(status=204)
            await receiver.wait_frame(left)
        async with converting:
            if not is_converted(video):
                image, frames = video.frame, video.frames
                rgb = await asyncio.to_thread(image.to_ndarray, format="rgb24")
                converted.update(
                    video=video,
                    frames=frames,
                    number=converted["number"] + 1,
                    body=rgb.tobytes(),
                    size=(rgb.shape[1], rgb.shape[0]),
                )
            (width, height), number, body = converted["size"], converted["number"], converted["body"]
        return web.Response(
            body=body,
            content_type="application/octet-stream",
            headers={"X-Width": str(width), "X-Height": str(height), "X-Frame": str(number)},
        )

    async def audio(request):
        try:
            start, end = float(request.query["start"]), float(request.query["end"])
        except KeyError, ValueError:
            return web.json_response({"error": "start and end are needed."}, status=400)
        first, samples = ring.read(start, end)
        return web.Response(
            body=samples.astype("<f4").tobytes(),
            content_type="application/octet-stream",
            headers={"X-Start": repr(first), "X-Rate": str(ring.rate)},
        )

    app.router.add_get("/status", status)
    app.router.add_get("/frame", frame)
    app.router.add_get("/audio", audio)
    return app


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
