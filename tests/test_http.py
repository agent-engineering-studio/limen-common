from __future__ import annotations

import asyncio

import httpx
import pytest

from limen_common.http import RetryPolicy, send, send_sync


def _flaky(codes: list[int], headers: dict[str, str] | None = None) -> httpx.MockTransport:
    """Answer each request with the next code of ``codes``, then 200."""
    queue = list(codes)

    def handler(request: httpx.Request) -> httpx.Response:
        code = queue.pop(0) if queue else 200
        return httpx.Response(code, headers=headers or {}, text=str(code))

    return httpx.MockTransport(handler)


def test_policy_waits() -> None:
    rules = RetryPolicy(backoff_s=1.0, max_backoff_s=5.0)
    assert [rules.wait(n) for n in range(4)] == [1.0, 2.0, 4.0, 5.0]
    after = httpx.Response(429, headers={"Retry-After": "3"})
    assert rules.wait(0, after) == 3.0
    late = httpx.Response(429, headers={"Retry-After": "120"})
    assert rules.wait(0, late) == 5.0
    dated = httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    assert rules.wait(1, dated) == 2.0
    negative = httpx.Response(429, headers={"Retry-After": "-4"})
    assert rules.wait(0, negative) == 0.0
    with pytest.raises(ValueError):
        RetryPolicy(retries=-1)
    with pytest.raises(ValueError):
        RetryPolicy(backoff_s=-1)


def test_sync_retries_then_succeeds() -> None:
    waits: list[float] = []
    with httpx.Client(transport=_flaky([503, 500])) as client:
        response = send_sync(client, "GET", "https://example.org/", sleep=waits.append)
    assert response.status_code == 200
    assert waits == [1.0, 2.0]


def test_sync_does_not_retry_an_answer() -> None:
    waits: list[float] = []
    with httpx.Client(transport=_flaky([404])) as client:
        response = send_sync(client, "GET", "https://example.org/", sleep=waits.append)
    assert response.status_code == 404
    assert waits == []


def test_sync_returns_the_last_response_when_out_of_tries() -> None:
    waits: list[float] = []
    rules = RetryPolicy(retries=2)
    with httpx.Client(transport=_flaky([503, 503, 503, 503])) as client:
        response = send_sync(
            client, "GET", "https://example.org/", policy=rules, sleep=waits.append
        )
    assert response.status_code == 503
    assert len(waits) == 2


def test_sync_transport_errors() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200)

    waits: list[float] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert send_sync(client, "GET", "https://example.org/", sleep=waits.append).is_success
    assert waits == [1.0, 2.0]

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with (
        httpx.Client(transport=httpx.MockTransport(down)) as client,
        pytest.raises(httpx.ConnectError),
    ):
        send_sync(client, "GET", "https://example.org/", sleep=waits.append)


def test_async_retries_and_honours_retry_after() -> None:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    async def run() -> int:
        transport = _flaky([429], headers={"Retry-After": "7"})
        async with httpx.AsyncClient(transport=transport) as client:
            response = await send(client, "GET", "https://example.org/", sleep=sleep)
        return response.status_code

    assert asyncio.run(run()) == 200
    assert waits == [7.0]


def test_async_transport_errors() -> None:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as client:
            await send(
                client, "GET", "https://example.org/", policy=RetryPolicy(retries=1), sleep=sleep
            )

    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(run())
    assert waits == [1.0]


def test_async_does_not_retry_an_answer() -> None:
    async def sleep(seconds: float) -> None:
        raise AssertionError("no wait expected")

    async def run() -> int:
        async with httpx.AsyncClient(transport=_flaky([400])) as client:
            return (await send(client, "GET", "https://example.org/", sleep=sleep)).status_code

    assert asyncio.run(run()) == 400
