import asyncio

import pytest

from app.providers import LLMProvider, ProviderError
from app.router import AllProvidersFailed, LLMRouter


class Fake(LLMProvider):
    def __init__(self, name, error=None, reply="ok"):
        self.name, self.label = name, name.title()
        self.error, self.reply, self.calls = error, reply, 0

    async def generate(self, messages):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reply

    async def health(self):
        return {"ok": True, "detail": ""}


MSG = [{"role": "user", "content": "hi"}]


def run(coro):
    return asyncio.run(coro)


def test_primary_answers_without_fallback():
    r = LLMRouter([Fake("gemini", reply="A"), Fake("ollama", reply="B")])
    out = run(r.route(MSG))
    assert out.text == "A" and out.provider == "gemini" and not out.fallback_used


def test_falls_back_on_rate_limit():
    r = LLMRouter([Fake("gemini", ProviderError("429", "rate_limit")), Fake("ollama", reply="B")])
    out = run(r.route(MSG))
    assert out.provider == "ollama" and out.fallback_used
    assert [a.status for a in out.attempts] == ["failed", "success"]


def test_all_fail_raises():
    r = LLMRouter([Fake("gemini", ProviderError("x", "timeout")), Fake("ollama", ProviderError("y", "network"))])
    with pytest.raises(AllProvidersFailed) as exc:
        run(r.route(MSG))
    assert len(exc.value.attempts) == 2


def test_circuit_breaker_skips_failing_provider():
    g = Fake("gemini", ProviderError("x", "http_error"))
    r = LLMRouter([g, Fake("ollama")], breaker_threshold=2, breaker_cooldown=60)
    run(r.route(MSG)); run(r.route(MSG))
    out = run(r.route(MSG))
    assert g.calls == 2  # third request skipped Gemini entirely
    assert out.attempts[0].status == "skipped"


def test_simulated_outage_does_not_trip_breaker():
    g = Fake("gemini")
    r = LLMRouter([g, Fake("ollama")], breaker_threshold=1)
    r.set_simulated("gemini", True)
    out = run(r.route(MSG))
    assert out.provider == "ollama" and g.calls == 0
    r.set_simulated("gemini", False)
    assert run(r.route(MSG)).provider == "gemini"
