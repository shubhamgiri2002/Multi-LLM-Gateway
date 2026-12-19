"""In-memory request tracking. Nothing is persisted: data resets on restart."""
import threading
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field


@dataclass
class Attempt:
    provider: str
    status: str  # success | failed | skipped
    latency_ms: int = 0
    error: str | None = None
    error_kind: str | None = None


@dataclass
class RequestRecord:
    prompt_preview: str
    success: bool
    provider_used: str | None
    fallback_used: bool
    total_latency_ms: int
    attempts: list[Attempt]
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    timestamp: float = field(default_factory=time.time)


class MetricsStore:
    def __init__(self, provider_names: list[str], log_size: int = 50):
        self._lock = threading.Lock()
        self._started = time.time()
        self._names = provider_names
        self._log: deque[RequestRecord] = deque(maxlen=log_size)
        self._reset_counters()

    def _reset_counters(self) -> None:
        self.total = 0
        self.successes = 0
        self.failures = 0
        self.fallbacks = 0
        self.success_latency_sum = 0
        self.providers = {
            n: {"requests": 0, "successes": 0, "failures": 0, "latency_sum": 0}
            for n in self._names
        }

    def record(self, rec: RequestRecord) -> None:
        with self._lock:
            self._log.appendleft(rec)
            self.total += 1
            if rec.success:
                self.successes += 1
                self.success_latency_sum += rec.total_latency_ms
                if rec.fallback_used:
                    self.fallbacks += 1
            else:
                self.failures += 1
            for a in rec.attempts:
                if a.status == "skipped":
                    continue
                p = self.providers[a.provider]
                p["requests"] += 1
                if a.status == "success":
                    p["successes"] += 1
                    p["latency_sum"] += a.latency_ms
                else:
                    p["failures"] += 1

    def reset(self) -> None:
        with self._lock:
            self._log.clear()
            self._reset_counters()

    def snapshot(self) -> dict:
        with self._lock:
            providers = {}
            for name, p in self.providers.items():
                providers[name] = {
                    "requests": p["requests"],
                    "successes": p["successes"],
                    "failures": p["failures"],
                    "avg_latency_ms": round(p["latency_sum"] / p["successes"]) if p["successes"] else None,
                }
            return {
                "uptime_seconds": int(time.time() - self._started),
                "total_requests": self.total,
                "successful_requests": self.successes,
                "failed_requests": self.failures,
                "fallback_requests": self.fallbacks,
                "success_rate": round(100 * self.successes / self.total, 1) if self.total else None,
                "avg_latency_ms": round(self.success_latency_sum / self.successes) if self.successes else None,
                "providers": providers,
                "recent": [asdict(r) for r in self._log],
            }
