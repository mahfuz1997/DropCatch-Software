import asyncio

import httpx
import pytest
import respx

from dropcatch import shelf

URL = "https://example.test/list.zip"


@respx.mock
def test_temporary_refusal_is_retried(tmp_path):
    route = respx.get(URL).mock(side_effect=[httpx.Response(403), httpx.Response(503),
                                             httpx.Response(200, content=b"abc")])
    n = asyncio.run(shelf.download(URL, str(tmp_path / "f")))
    assert n == 3 and route.call_count == 3
    assert (tmp_path / "f").read_bytes() == b"abc"


@respx.mock
def test_lasting_refusal_still_fails_after_retries(tmp_path):
    route = respx.get(URL).mock(return_value=httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(shelf.download(URL, str(tmp_path / "f")))
    assert route.call_count == 4


@respx.mock
def test_not_found_is_not_retried(tmp_path):
    route = respx.get(URL).mock(return_value=httpx.Response(404))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(shelf.download(URL, str(tmp_path / "f")))
    assert route.call_count == 1
