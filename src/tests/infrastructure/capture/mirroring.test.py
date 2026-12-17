"""What the sources mirroring a device share (infrastructure/capture/mirroring/): the client side of a local service,
against a real one on a free port."""

import asyncio
import threading

import numpy as np
import pytest
from aiohttp import web

from miningcat.infrastructure.capture.base import CaptureError
from miningcat.infrastructure.capture.mirroring import client


class RunningService:
    """An aiohttp app answering on 127.0.0.1, in a thread, for the time of a test."""

    def __init__(self, app: web.Application):
        self.app, self.port = app, 0
        self._ready = threading.Event()
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(5)

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self.runner = web.AppRunner(self.app)
        self._loop.run_until_complete(self.runner.setup())
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        self._loop.run_until_complete(site.start())
        self.port = site._server.sockets[0].getsockname()[1]
        self._ready.set()
        self._loop.run_forever()

    def close(self):
        asyncio.run_coroutine_threadsafe(self.runner.cleanup(), self._loop).result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)


@pytest.fixture
def running():
    services = []

    def start(app):
        services.append(RunningService(app))
        return services[-1]

    yield start
    for service in services:
        service.close()


def fake_api() -> web.Application:
    app = web.Application()

    async def status(_request):
        return web.json_response({"device": "Xiaomi Pad 7 Pro"})

    async def frame(_request):
        return web.Response(body=bytes([255, 0, 0]) * 6, headers={"X-Width": "3", "X-Height": "2", "X-Frame": "1"})

    async def audio(_request):
        return web.Response(body=np.ones(10, "<f4").tobytes(), headers={"X-Start": "12.5", "X-Rate": "48000"})

    async def session(request):
        body = await request.json()
        if body.get("serial") == "gone":
            return web.json_response({"error": "The device isn't connected."}, status=400)
        if body.get("serial") == "broken":
            return web.Response(status=500)
        return web.json_response({"device": "Xiaomi Pad 7 Pro"})

    app.router.add_get("/status", status)
    app.router.add_get("/frame", frame)
    app.router.add_get("/audio", audio)
    app.router.add_post("/session", session)
    return app


def test_a_running_service_answers(running):
    service = running(fake_api())
    local = client.LocalService("android", service.port, "The Android service")
    assert local.ensure() == {"device": "Xiaomi Pad 7 Pro"}  # It is running already, so nothing is started.
    assert local.post("session", {"serial": "a64776ce"}) == {"device": "Xiaomi Pad 7 Pro"}
    with pytest.raises(CaptureError, match=r"^The device isn't connected\.$"):
        local.post("session", {"serial": "gone"})
    with pytest.raises(CaptureError, match="refused the request"):
        local.post("session", {"serial": "broken"})
    image = local.frame(lambda status: f"refused {status}", "stopped")
    assert image.size == (3, 2) and image.getpixel((0, 0)) == (255, 0, 0)

    recorder = client.RemoteAudioRecorder(local)
    recorder.start()
    start, samples = recorder.ring.read(12.5, 12.6)
    assert (start, len(samples), recorder.ring.rate) == (12.5, 10, 48000)


def test_a_missing_service_is_said_so(tmp_path):
    local = client.LocalService("android", 9, "The Android service")  # Nothing listens on port 9.
    assert local.status() is None
    with pytest.raises(CaptureError, match="stopped"):
        local.post("session", {})
    with pytest.raises(CaptureError, match=r"^gone$"):
        local.frame(lambda status: "refused", "gone")
    assert client.RemoteRing(local).read(1.0, 2.0)[1].size == 0
    with pytest.raises(CaptureError, match="isn't running"):
        client.RemoteAudioRecorder(local).start()


def test_a_service_not_installed_isnt_started():
    def not_installed():
        raise CaptureError("The Android component isn't installed")

    with pytest.raises(CaptureError, match="isn't installed"):
        client.LocalService("android", 9, "The Android service", not_installed).ensure()


def test_a_service_that_cant_start_says_where_its_log_is():
    # The command `python -m miningcat no-such-command` ends at once, as a service failing to start would.
    local = client.LocalService("no-such-command", 9, "The test service")
    with pytest.raises(CaptureError, match=r"couldn't start: see .+no-such-command\.log"):
        local.ensure()
    assert local.log_path.read_text(encoding="utf-8")  # This is argparse's error.


def test_the_api_goes_on_the_app_given_even_empty():
    from miningcat.infrastructure.capture.audio import AudioRing
    from miningcat.infrastructure.capture.mirroring import server

    app = web.Application()
    assert server.api(object(), AudioRing(1000), app) is app
    assert {route.resource.canonical for route in app.router.routes()} >= {"/status", "/frame", "/audio"}


def test_a_video_whose_service_is_gone_asks_for_it_again_now_and_then(monkeypatch):
    monkeypatch.setattr(client, "_RETRY_S", 0.05)
    monkeypatch.setattr(client, "_RENEW_S", 0.3)
    renewed = []

    def renew():
        renewed.append(True)
        raise CaptureError("The device isn't connected")

    video = client.RemoteVideoStream("127.0.0.1", 9, lambda status: "refused", "stopped", renew=renew)
    video.start()
    threading.Event().wait(0.8)
    video.close()
    assert 2 <= len(renewed) <= 4  # It renews every 0.3 s, not every 0.05 s.


def test_a_slow_answer_isnt_taken_for_a_stopped_service(running):
    app = web.Application()

    async def slow(_request):
        await asyncio.sleep(1)
        return web.json_response({})

    app.router.add_post("/session", slow)
    service = running(app)
    local = client.LocalService("android", service.port, "The Android service")
    with pytest.raises(CaptureError, match="didn't answer in time"):
        local.post("session", {}, timeout=0.2)
