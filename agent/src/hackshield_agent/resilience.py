"""Bounded model calls and a circuit breaker shared by asyncio workers."""

import asyncio
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx


class ServiceUnavailable(Exception):
    """The model is temporarily unavailable after bounded attempts."""


class CircuitBreaker:
    def __init__(self, threshold=3, cooldown=30, clock=time.monotonic):
        self.threshold, self.cooldown, self.clock = threshold, cooldown, clock
        self.failures = 0
        self.opened_at = None
        self.probe = False
        self.lock = asyncio.Lock()
        self.activations = 0
        self.calls = 0
        self.tokens = 0

    @property
    def state(self):
        if self.opened_at is None:
            return "CLOSED"
        return "HALF_OPEN" if self.clock() - self.opened_at >= self.cooldown else "OPEN"

    async def enter(self):
        async with self.lock:
            if self.state == "OPEN" or self.probe:
                raise ServiceUnavailable("circuit open")
            if self.state == "HALF_OPEN":
                self.probe = True

    async def success(self):
        async with self.lock:
            self.failures, self.opened_at, self.probe = 0, None, False

    async def failure(self):
        async with self.lock:
            self.failures += 1
            self.probe = False
            if self.failures >= self.threshold:
                self.opened_at = self.clock()
                self.activations += 1


def retry_delay(response, attempt, random_value=random.random):
    """Honor bounded Retry-After values without trusting arbitrary server input."""
    header = response.headers.get("Retry-After") if response else None
    if header:
        try:
            return min(30.0, max(0.0, float(header)))
        except ValueError:
            try:
                date = parsedate_to_datetime(header)
                return min(30.0, max(0.0, (date - datetime.now(UTC)).total_seconds()))
            except (TypeError, ValueError, OverflowError):
                pass
    return min(10.0, 0.5 * (2**attempt)) + random_value() * 0.25


async def post_model(
    client, url, *, breaker, attempts=3, sleep=asyncio.sleep, **kwargs
):
    """Retry transient failures only. Count one logical call as one breaker failure."""
    await breaker.enter()
    for attempt in range(attempts):
        breaker.calls += 1
        response = None
        try:
            response = await client.post(url, **kwargs)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (408, 429, 500, 502, 503, 504):
                await breaker.success()
                raise
            response = exc.response
        except (httpx.TimeoutException, httpx.ConnectError):
            pass
        else:
            await breaker.success()
            return response
        if attempt + 1 < attempts:
            await sleep(retry_delay(response, attempt))
    await breaker.failure()
    raise ServiceUnavailable("temporary model failure")
