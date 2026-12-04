import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from miningcat.domain.languages import Language
from miningcat.interfaces.game_page import access, server


def test_other_websites_are_refused_everywhere():
    async def main():
        app = server.create_app(object(), Language.MANDARIN_TW, port=7012)
        async with TestClient(TestServer(app)) as client:
            evil = {"Origin": "https://example.com"}
            for path in ("/ws", "/live", "/"):
                assert (await client.get(path, headers=evil)).status == 403
            for path in ("/capture", "/clear", "/audio/1"):
                assert (await client.post(path, headers=evil)).status == 403
            assert (await client.get("/", headers={"Host": "example.com"})).status == 403
            assert (await client.get("/")).status == 200
            ws = await client.ws_connect("/ws", origin="http://127.0.0.1:5050")
            await ws.close()

    asyncio.run(main())


@pytest.mark.parametrize(
    "origin, allowed",
    [
        (None, True),
        ("http://127.0.0.1:5050", True),
        ("http://localhost:5050", True),
        ("https://example.com", False),
        ("null", False),
        ("http://[", False),
    ],
)
def test_allowed_origin(origin, allowed):
    assert access.allowed_origin(origin) is allowed
