"""Fallback routing: try providers in priority order, switch on failure."""
import time
from dataclasses import dataclass

from .metrics import Attempt
from .providers import LLMProvider, ProviderError


class AllProvidersFailed(Exception):
    def __init__(self, attempts: list[Attempt], total_latency_ms: int):
        super().__init__("All providers failed")
        self.attempts = attempts
        self.total_latency_ms = total_latency_ms


@dataclass
class RouteOutcome:
    text: str
    provider: str
    fallback_used: bool
    attempts: list[Attempt]
    total_latency_ms: int


class CircuitBreaker:
    """Stops sending traffic to a provider that keeps failing.

    closed    -> normal
    open      -> skipped until the cooldown ends
    half-open -> after cooldown, one trial request; a failure re-opens it
    """

    def __init__(self, threshold: int, cooldown: float):
        self.threshold = threshold
        self.cooldown = cooldown
        self.failures = 0
        self.opened_at: float | None = None

    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.cooldown:
            self.opened_at = None
            self.failures = max(self.threshold - 1, 0)  # half-open
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()


class LLMRouter:
    def __init__(self, providers: list[LLMProvider], breaker_threshold: int = 3, breaker_cooldown: float = 30):
        self.providers = providers
        self.breakers = {p.name: CircuitBreaker(breaker_threshold, breaker_cooldown) for p in providers}
        self.simulated_down: set[str] = set()  # demo switch, see /api/simulate

    def set_simulated(self, name: str, down: bool) -> None:
        if name not in self.breakers:
            raise KeyError(name)
        (self.simulated_down.add if down else self.simulated_down.discard)(name)
        if not down:
            self.breakers[name].record_success()

    def states(self) -> dict:
        return {
            p.name: {
                "label": p.label,
                "circuit": "open" if self.breakers[p.name].is_open() else "closed",
                "simulated_down": p.name in self.simulated_down,
            }
            for p in self.providers
        }

    async def route(self, messages: list[dict]) -> RouteOutcome:
        started = time.perf_counter()
        attempts: list[Attempt] = []

        candidates = [p for p in self.providers if not self.breakers[p.name].is_open()]
        if not candidates:  # everything is cooling down: try anyway as a last resort
            candidates = list(self.providers)
        for p in self.providers:
            if p not in candidates:
                attempts.append(Attempt(p.name, "skipped", 0, "Skipped: repeated recent failures", "circuit_open"))

        for provider in candidates:
            t0 = time.perf_counter()
            simulated = provider.name in self.simulated_down
            try:
                if simulated:
                    raise ProviderError("Simulated outage", kind="simulated")
                text = await provider.generate(messages)
            except ProviderError as exc:
                err = exc
            except Exception as exc:  # never let one provider crash the request
                err = ProviderError(f"Unexpected error: {exc.__class__.__name__}", kind="unexpected")
            else:
                latency = int((time.perf_counter() - t0) * 1000)
                self.breakers[provider.name].record_success()
                attempts.append(Attempt(provider.name, "success", latency))
                return RouteOutcome(
                    text=text,
                    provider=provider.name,
                    fallback_used=provider is not self.providers[0],
                    attempts=self._ordered(attempts),
                    total_latency_ms=int((time.perf_counter() - started) * 1000),
                )

            latency = int((time.perf_counter() - t0) * 1000)
            if not simulated:  # simulated outages should not trip the real breaker
                self.breakers[provider.name].record_failure()
            attempts.append(Attempt(provider.name, "failed", latency, err.message, err.kind))

        raise AllProvidersFailed(self._ordered(attempts), int((time.perf_counter() - started) * 1000))

    def _ordered(self, attempts: list[Attempt]) -> list[Attempt]:
        order = {p.name: i for i, p in enumerate(self.providers)}
        return sorted(attempts, key=lambda a: order[a.provider])
