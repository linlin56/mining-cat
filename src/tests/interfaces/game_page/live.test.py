import asyncio
import io
import json
from unittest.mock import patch

import numpy as np
import pytest
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from miningcat.application.game_ocr.capture_audio import CaptureAudio
from miningcat.application.game_ocr.live_lines import LiveLine
from miningcat.application.game_ocr.session import GameOcrSession
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language
from miningcat.infrastructure.capture import CaptureBackend, CaptureError
from miningcat.infrastructure.capture.audio import AudioRing
from miningcat.infrastructure.capture.video import VideoFrame
from miningcat.interfaces.game_page import live, server


class FakeEngine:
    engine_name = "Fake OCR"

    def __init__(self, text):
        self.text = text

    def read_lines(self, _image):
        return [(self.text, 240.0, 100.0, 480.0, 100.0)]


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


def _run(check, backend=None, text="你好", live_audio=None):
    session = GameOcrSession(
        backend or FakeBackend(),
        GameOcrSettings(screenshot_region=(0.0, 0.0, 0.8, 1.0)),
        Language.MANDARIN_TW,
        engine=FakeEngine(text),
    )

    async def main():
        app = server.create_app(session, Language.MANDARIN_TW, port=7011, live_audio=live_audio)
        async with TestClient(TestServer(app)) as client:
            await check(client, session)

    asyncio.run(main())


def test_images_are_sent_one_per_answer_cropped_and_scaled_and_the_video_stops_with_the_page():
    async def check(client, session):
        ws = await client.ws_connect("/live")
        numbers = []
        for _ in range(3):
            data = await _next_image(ws)
            number, at = live.HEADER.unpack(data[: live.HEADER.size])
            numbers.append(number)
            assert at > 0
            image = Image.open(io.BytesIO(data[live.HEADER.size :]))
            assert image.size == (1920, 800)  # The image was 2400 x 1000.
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


def test_the_page_chooses_the_chinese_characters():
    async def check(client, _session):
        ws = await client.ws_connect("/live")
        assert await ws.receive_json(timeout=3) == {"type": "chinese", "target": ""}
        await ws.send_str('{"convert": "traditional"}')
        seen = []
        for _ in range(200):
            message = await ws.receive(timeout=3)
            data = {} if message.type == WSMsgType.BINARY else message.json()
            if data.get("type") == "text":
                seen += [block["text"] for block in data["blocks"]]
                if "頭髮" in seen:
                    return
            else:
                await ws.send_str("ok")
        raise AssertionError(seen)

    _run(check, text="头发")


@pytest.mark.parametrize(
    "message, choice",
    [
        ('{"convert": "simplified"}', "simplified"),
        ('{"convert": ""}', ""),
        ('{"convert": "x"}', None),
        ("[1]", None),
        ("?", None),
    ],
)
def test_chinese_choice(message, choice):
    assert live.chinese_choice(message) == choice


def test_a_changed_line_is_seen_in_a_big_area():
    before = Image.new("RGB", (3000, 2000), "white")
    after = before.copy()
    after.paste("black", (100, 100, 160, 160))
    assert not live.text_changed(after, before, [])
    assert live.text_changed(after, before, [(60, 80, 400, 180)])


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


def test_a_whole_image_is_read_on_demand():
    async def check(client, _session):
        ws = await client.ws_connect("/live")
        number, _at = live.HEADER.unpack((await _next_image(ws))[: live.HEADER.size])
        await ws.send_str(f'{{"read": {int(number)}}}')
        await ws.send_str("ok")
        for _ in range(100):
            message = await ws.receive(timeout=3)
            data = {} if message.type == WSMsgType.BINARY else message.json()
            if data.get("type") == "read":
                assert data["number"] == number
                assert data["blocks"][0]["text"] == "你好"
                assert "id" not in data["blocks"][0]
                return
            if data.get("type") in (None, "idle"):
                await ws.send_str("ok")
        raise AssertionError("not read")

    _run(check)


@pytest.mark.parametrize(
    "message, number", [('{"read": 3}', 3), ('{"read": true}', None), ('{"read": "3"}', None), ("?", None)]
)
def test_read_request(message, number):
    assert live.image_number(message, "read") == number


def test_the_voice_of_a_live_line():
    ring = AudioRing(1000)
    ring.write(np.ones(1000, dtype=np.float32))

    async def check(client, _session):
        ws = await client.ws_connect("/live")
        for _ in range(100):
            message = await ws.receive(timeout=3)
            data = {} if message.type == WSMsgType.BINARY else message.json()
            if data.get("type") == "text" and data["blocks"]:
                line_id = data["blocks"][0]["id"]
                info = await (await client.post(f"/audio/{line_id}")).json()
                assert info["id"] == line_id and info["duration"] > 0
                assert (await client.get(f"/audio/{line_id}.wav?start=0&end=0.5")).content_type == "audio/wav"
                assert (await client.post("/audio/live-unknown")).status == 404
                return
            if data.get("type") in (None, "idle"):
                await ws.send_str("ok")
        raise AssertionError("no line")

    _run(check, live_audio=CaptureAudio(ring))


def test_live_lines_go_in_the_history_in_the_characters_chosen():
    async def check(client, _session):
        history = await client.ws_connect("/ws")
        ws = await client.ws_connect("/live")
        await ws.send_str('{"convert": "traditional"}')

        async def watch():
            async for message in ws:
                data = {} if message.type == WSMsgType.BINARY else message.json()
                if data.get("type") in (None, "idle"):
                    await ws.send_str("ok")

        task = asyncio.create_task(watch())
        data = await history.receive_json(timeout=5)
        assert (data["type"], data["text"], data["live"]) == ("capture", "頭髮", True)
        assert data["id"].startswith("live-")
        task.cancel()

    _run(check, text="头发")


def test_larger_images_in_full_screen():
    frame = VideoFrame(1, np.zeros((1000, 3000, 3), dtype=np.uint8), 0.0)
    data = live.encode_frame(frame, None, live.FULLSCREEN_DIM)
    assert Image.open(io.BytesIO(data[live.HEADER.size :])).width == 2560
    assert live.boolean('{"fullscreen": true}', "fullscreen") is True
    assert live.boolean('{"fullscreen": 1}', "fullscreen") is None
    assert live.boolean("ok", "fullscreen") is None


async def _answer(ws, until):
    for _ in range(200):
        message = await ws.receive(timeout=3)
        data = {} if message.type == WSMsgType.BINARY else message.json()
        if data.get("type") in (None, "idle"):
            await ws.send_str("ok")
        if until(data):
            return data
    raise AssertionError("not told")


def test_the_freeze_key_goes_to_the_page_and_back_to_the_game():
    front, raised = ["browser"], []

    def activate(target):
        raised.append(target)
        front[0] = target
        return True

    async def check(client, _session):
        assert await (await client.post("/freeze")).json() == {"ok": False}  # There is no page.
        ws = await client.ws_connect("/live")
        await ws.send_str('{"focused": true}')
        for _ in range(3):
            await _answer(ws, lambda data: data.get("type") is None)
        front[0] = "game"
        assert await (await client.post("/freeze")).json() == {"ok": True}
        assert (await _answer(ws, lambda data: data.get("type") == "freeze"))["on"] is True
        assert raised == ["browser"]
        await client.post("/freeze")
        assert (await _answer(ws, lambda data: data.get("type") == "freeze"))["on"] is False
        assert raised == ["browser", "game"]
        # The page is in front already, so there is nothing to raise, now or after.
        front[0] = "browser"
        await client.post("/freeze")
        await client.post("/freeze")
        assert raised[2:] in ([], [None])

    with (
        patch.object(live.foreground, "foreground", lambda: front[0]),
        patch.object(live.foreground, "activate", activate),
    ):
        _run(check)


def test_a_line_that_cannot_be_told_does_not_lose_the_next_ones(capsys):
    told = []

    async def on_line(result, line_id):
        told.append(line_id)
        if len(told) == 1:
            raise RuntimeError("tab gone")

    async def main():
        session = GameOcrSession(FakeBackend(), GameOcrSettings(), Language.MANDARIN_TW, engine=FakeEngine("你好"))
        video = live.LiveVideo(session, on_line=on_line)
        lines = [
            LiveLine(str(index), "你好", [0, 0, 1, 1], 0.0, 0.0, block={"text": "你好"}, screenshot=object())
            for index in range(2)
        ]
        video._tell(lines)
        await video._teller

    asyncio.run(main())
    assert told == ["0", "1"]
    assert "tab gone" in capsys.readouterr().out


def test_the_image_kept_is_read_later_and_a_gone_one_is_not_replaced():
    async def check(client, session):
        seen = []

        def read(screenshot, region=None):
            seen.append(region)
            return []

        session.read_blocks = read
        ws = await client.ws_connect("/live")
        first = int(live.HEADER.unpack((await _next_image(ws))[: live.HEADER.size])[0])
        await ws.send_str(json.dumps({"hold": first}))
        await ws.send_str("ok")
        for _ in range(10):
            await _next_image(ws)
            await ws.send_str("ok")
        answers = {}
        for number in (first, first + 1):
            await ws.send_str(json.dumps({"read": number}))
            for _ in range(300):
                message = await ws.receive(timeout=3)
                data = {} if message.type == WSMsgType.BINARY else message.json()
                if data.get("type") == "read":
                    answers[data["number"]] = data["error"]
                    break
                if data.get("type") in (None, "idle"):
                    await ws.send_str("ok")
        assert answers[first] is None
        assert "gone" in answers[first + 1]

    _run(check)
