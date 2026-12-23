"""Exercise transient model failures with simulated time."""

import asyncio

import httpx

from hackshield_agent.deepseek import fallback
from hackshield_agent.resilience import CircuitBreaker, ServiceUnavailable, post_model
from hackshield_agent.workflow import process


def test_circuit_retry_recovery():
    clock = [0]
    calls = []
    sleeps = []

    def reply(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return httpx.Response(200, json={})

    async def sleep(seconds):
        sleeps.append(seconds)

    async def scenario():
        breaker = CircuitBreaker(threshold=1, cooldown=5, clock=lambda: clock[0])
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            assert (
                await post_model(
                    client, "https://example.invalid", breaker=breaker, sleep=sleep
                )
            ).status_code == 200
            assert sleeps == [1, 1] and breaker.state == "CLOSED"

            def fail(request):
                return httpx.Response(503)

            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as failed:
                try:
                    await post_model(
                        failed, "https://example.invalid", breaker=breaker, attempts=1
                    )
                except ServiceUnavailable:
                    pass
                assert breaker.state == "OPEN"
                try:
                    await post_model(
                        failed, "https://example.invalid", breaker=breaker, attempts=1
                    )
                except ServiceUnavailable:
                    pass
            clock[0] = 6
            assert breaker.state == "HALF_OPEN"
            assert (
                await post_model(client, "https://example.invalid", breaker=breaker)
            ).status_code == 200
            assert breaker.state == "CLOSED"

    asyncio.run(scenario())


def test_structured_fallback_still_passes_policy():
    request = fallback(
        42, "Bonjour\nApplication: Inventaire\nÉquipe: Achats\nRégion: Italy North"
    )
    assert asyncio.run(process(request)).status == "SIMULATED"
    ambiguous = fallback(
        43, "Application: Inventaire\nRégion: Italy North\nRégion: France Central"
    )
    assert asyncio.run(process(ambiguous)).status == "WAITING_FOR_INFO"


def test_transient_failure_exhausts_retries():
    calls = []

    async def scenario():
        breaker = CircuitBreaker(threshold=1)

        def fail(request):
            calls.append(1)
            return httpx.Response(503)

        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:

            async def no_wait(_seconds):
                pass

            try:
                await post_model(
                    client,
                    "https://example.invalid",
                    breaker=breaker,
                    attempts=3,
                    sleep=no_wait,
                )
            except ServiceUnavailable:
                pass
            assert len(calls) == 3 and breaker.state == "OPEN"

    asyncio.run(scenario())


def test_fallback_invalid_region_rejected():
    request = fallback(
        42, "Application: Inventaire\nÉquipe: Achats\nRégion: France Central"
    )
    assert asyncio.run(process(request)).status == "REJECTED"


def test_outage_never_deploys_then_recovers(monkeypatch):
    """Even a labelled ticket waits for the model: without it nothing is deployed."""
    import json

    from hackshield_agent import deepseek

    monkeypatch.setenv("AZURE_FOUNDRY_API_KEY", "test-only")
    monkeypatch.setattr("hackshield_agent.resilience.retry_delay", lambda *_: 0)
    down = [True]
    calls = []

    def model(request):
        calls.append(1)
        if down[0]:
            return httpx.Response(503)
        fields = {
            "application": "Inventaire",
            "team": "Achats",
            "region": "Italy North",
        }
        message = {"content": json.dumps(fields)}
        choice = {"finish_reason": "stop", "message": message}
        return httpx.Response(200, json={"choices": [choice]})

    async def scenario():
        clock = [0]
        breaker = CircuitBreaker(clock=lambda: clock[0])
        text = "Application: Inventaire\nÉquipe: Achats\nRégion: Italy North"

        async def ask():
            return await deepseek.analyze(
                42, text, transport=httpx.MockTransport(model), breaker=breaker
            )

        for _ in range(4):
            source, _state = await ask()
            assert source == "Fallback (service indisponible)"
        # Three logical calls of three attempts, then the circuit stops calling.
        assert len(calls) == 9 and breaker.state == "OPEN"
        down[0] = False
        clock[0] = 31
        source, state = await ask()
        assert source == "DeepSeek" and state.parameters["teamSlug"] == "achats"
        assert breaker.state == "CLOSED"

    asyncio.run(scenario())
