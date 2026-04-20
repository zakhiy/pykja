import asyncio

import httpx

from pykja.api import _request


def test_request_returns_empty_dict_for_empty_success_body():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(204, content=b"")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = asyncio.run(_request(client, "DELETE", "/tasks/1"))
    finally:
        asyncio.run(client.aclose())

    assert result == {}
