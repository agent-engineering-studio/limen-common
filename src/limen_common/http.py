"""One retry policy for HTTP, sync and async (extra ``[http]``).

Six libraries had six retry loops: dpc-radar retried 500, egms-client did not;
copernicus-ems retried 429/502/503/504; effis-client did not retry at all.
:class:`RetryPolicy` is one answer, and :func:`send` / :func:`send_sync` apply
it around an ``httpx`` client the caller owns.

What is retried: a transport error (connection refused, reset, timeout) and
the status codes in ``RetryPolicy.statuses`` (by default 429, 500, 502, 503,
504). Everything else is returned as it is: a 404 is an answer, not a failure
to retry. The wait doubles each time from ``backoff_s``, up to
``max_backoff_s``; a ``Retry-After`` header in seconds is honoured, within the
same cap. After the last try the last response is returned (or the last
transport error raised), so the caller still decides what a 503 means.

The sleep is a parameter, so tests do not wait.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

__all__ = ["DEFAULT_STATUSES", "RetryPolicy", "send", "send_sync"]

DEFAULT_STATUSES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How many times to try again, and how long to wait."""

    retries: int = 3
    backoff_s: float = 1.0
    max_backoff_s: float = 30.0
    statuses: frozenset[int] = field(default=DEFAULT_STATUSES)

    def __post_init__(self) -> None:
        if self.retries < 0:
            raise ValueError(f"retries is from 0 up, got {self.retries}")
        if self.backoff_s < 0 or self.max_backoff_s < 0:
            raise ValueError("waits are from 0 up")

    def wait(self, attempt: int, response: httpx.Response | None = None) -> float:
        """Seconds to wait before try ``attempt + 1`` (``attempt`` counts from 0)."""
        wait = float(self.backoff_s * 2**attempt)
        if response is not None:
            after = _retry_after(response)
            if after is not None:
                wait = after
        return min(wait, self.max_backoff_s)

    def should_retry(self, response: httpx.Response) -> bool:
        """Whether ``response`` is worth another try."""
        return response.status_code in self.statuses


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None  # an HTTP date: rare in these services, fall back to the backoff
    return max(0.0, seconds)


async def send(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    policy: RetryPolicy | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    **kwargs: Any,
) -> httpx.Response:
    """``client.request(method, url, **kwargs)`` with ``policy`` around it."""
    rules = policy or RetryPolicy()
    for attempt in range(rules.retries + 1):
        last = attempt == rules.retries
        try:
            response = await client.request(method, url, **kwargs)
        except httpx.TransportError:
            if last:
                raise
            await sleep(rules.wait(attempt))
            continue
        if last or not rules.should_retry(response):
            return response
        await response.aclose()
        await sleep(rules.wait(attempt, response))
    raise AssertionError("unreachable")  # pragma: no cover


def send_sync(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    policy: RetryPolicy | None = None,
    sleep: Callable[[float], None] = time.sleep,
    **kwargs: Any,
) -> httpx.Response:
    """The same as :func:`send`, for a synchronous ``httpx.Client``."""
    rules = policy or RetryPolicy()
    for attempt in range(rules.retries + 1):
        last = attempt == rules.retries
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TransportError:
            if last:
                raise
            sleep(rules.wait(attempt))
            continue
        if last or not rules.should_retry(response):
            return response
        response.close()
        sleep(rules.wait(attempt, response))
    raise AssertionError("unreachable")  # pragma: no cover
