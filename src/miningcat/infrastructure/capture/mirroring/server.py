"""The API of a mirroring service, on 127.0.0.1 (see client.py for the other side):

GET /status                 {"device": the device's name or null, "idle": it went quiet, "width", "height", "frames"}
GET /frame                  the latest image: raw RGB, its size in the X-Width and X-Height headers, X-Frame its
                            number (404: none, 410: the device went quiet). Raw, as it's local: encoding it would
                            take longer than sending it. ?after=number waits for another image (204: none came)
GET /audio?start=&end=      the sound between two time.monotonic() times: mono float32 at X-Rate Hz, X-Start being
                            the time of its first sample (the clock is the system's, shared by MiningCat's processes)
"""

import asyncio
import time
from typing import Protocol

from aiohttp import web

from miningcat.infrastructure.capture.audio import AudioRing

# How long /frame?after= waits for a new image.
FRAME_WAIT_S = 1.0


class Screen(Protocol):
    """The decoded screen of a mirroring: its latest image (a PyAV VideoFrame), and how many came."""

    frame: object
    frames: int


class Mirrored(Protocol):
    """What the service receives: the device mirroring now, if any."""

    @property
    def device(self) -> str | None: ...

    @property
    def video(self) -> Screen | None: ...

    @property
    def idle(self) -> bool: ...

    async def wait_frame(self, timeout: float) -> None: ...


def api(source: Mirrored, ring: AudioRing, app: web.Application | None = None) -> web.Application:
    """The routes of the API, added to `app` (a new one by default)."""
    app = app if app is not None else web.Application()  # An empty Application is falsy because it is a mapping.
    # The latest image is converted once, however often it's asked for, since the screen often stays the same.
    # Continuous capture asks for it twice a second.
    # "number" goes on from one mirroring to the next, while "frames" starts over.
    converted = {"video": None, "frames": -1, "number": 0, "body": b"", "size": (0, 0)}
    converting = asyncio.Lock()

    async def status(_request):
        video = source.video
        frame = video.frame if video else None
        return web.json_response(
            {
                "device": source.device,
                "frames": video.frames if video else 0,
                "idle": source.idle,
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
            video = source.video
            if video is None or video.frame is None:
                return web.json_response({"error": "Nothing is mirrored to MiningCat."}, status=404)
            if source.idle:
                return web.json_response({"error": "The device went quiet."}, status=410)
            if not after or not is_converted(video) or converted["number"] != after:
                break
            left = deadline - time.monotonic()
            if left <= 0:
                return web.Response(status=204)
            await source.wait_frame(left)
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
