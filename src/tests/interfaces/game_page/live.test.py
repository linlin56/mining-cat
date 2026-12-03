import asyncio
import io

import pytest
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from miningcat.application.game_ocr.session import GameOcrSession
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language
from miningcat.infrastructure.capture import CaptureBackend, CaptureError
from miningcat.interfaces.game_page import live, server


class FakeEngine:
    def read_lines(self, _image):
        return [("你好", 240.0, 100.0, 480.0, 100.0)]


async def _next_image(ws):
    while True:
        message = await ws.receive(timeout=3)
        if message.type == WSMsgType.BINARY:
            return message.data


class FakeBackend(CaptureBackend):
    def grab_frame(self):
        return Image.new("RGB", (3000, 1000), (200, 0, 0))


class BrokenBackend(FakeBackend):
    def video_stream(self, fps):
        raise CaptureError("window gone")


def _run(check, backend=None):
    session = GameOcrSession(backend or FakeBackend(), GameOcrSettings(screenshot_region=(0.0, 0.0, 0.8, 1.0)),
                             Language.MANDARIN_TW, engine=FakeEngine())

    async def main():
        app = server.create_app(session, Language.MANDARIN_TW, port=7011)
        async with TestClient(TestServer(app)) as client:
            await check(client, session)
    asyncio.run(main())


def test_images_are_sent_one_per_answer_cropped_and_scaled_and_the_video_stops_with_the_page():
    async def check(client, session):
        ws = await client.ws_connect("/live")
        numbers = []
        for _ in range(3):
            data = await _next_image(ws)
            number, at = live.HEADER.unpack(data[:live.HEADER.size])
            numbers.append(number)
            assert at > 0
            image = Image.open(io.BytesIO(data[live.HEADER.size:]))
            assert image.size == (1280, 533)  # 2400 x 1000
            assert image.convert("RGB").getpixel((5, 5))[0] > 180
            await ws.send_str("ok")
        assert numbers == sorted(set(numbers))
        assert session._video is not None
        assert session.grab()[0].size == (2400, 1000)
        await ws.close()
        for _ in range(100):
            if session._video is None:
                break
            await asyncio.sleep(0.02)
        assert session._video is None
    _run(check)


def test_the_text_read_is_sent_where_it_is():
    async def check(client, _session):
        ws = await client.ws_connect("/live")
        for _ in range(100):
            message = await ws.receive(timeout=3)
            if message.type == WSMsgType.BINARY:
                await ws.send_str("ok")
                continue
            data = message.json()
            if data["type"] == "idle":
                await ws.send_str("ok")
            elif data["type"] == "text" and data["blocks"]:
                assert data["blocks"][0]["text"] == "你好"
                assert data["blocks"][0]["box"] == [0.1, 0.1, 0.2, 0.1]
                return
        raise AssertionError("no text sent")
    _run(check)


def test_same_blocks_ignores_a_box_that_barely_moved():
    block = {"text": "你好", "box": [0.1, 0.1, 0.2, 0.1], "lines": [{}]}
    assert live.same_blocks([block], [{**block, "box": [0.102, 0.1, 0.2, 0.1]}])
    assert not live.same_blocks([block], [{**block, "box": [0.2, 0.1, 0.2, 0.1]}])
    assert not live.same_blocks([block], [{**block, "text": "你"}])
    assert not live.same_blocks([block], [])


def test_a_video_that_cannot_start_is_told():
    async def check(client, _session):
        ws = await client.ws_connect("/live")
        assert await ws.receive_json(timeout=3) == {"type": "error", "message": "window gone"}
    _run(check, BrokenBackend())


def test_other_websites_cannot_watch():
    async def check(client, _session):
        assert (await client.get("/live", headers={"Origin": "https://example.com"})).status == 403
    _run(check)


@pytest.mark.parametrize("origin, allowed", [
    (None, True), ("http://127.0.0.1:5050", True), ("http://localhost:5050", True),
    ("https://example.com", False), ("null", False),
])
def test_allowed_origin(origin, allowed):
    assert live.allowed_origin(origin) is allowed
