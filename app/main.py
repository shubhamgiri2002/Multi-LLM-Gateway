"""FastAPI entry point for Multi-LLm Gateway."""
import asyncio
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .config import settings
from .metrics import MetricsStore, RequestRecord
from .providers import GeminiProvider, OllamaProvider
from .router import AllProvidersFailed, LLMRouter

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

providers = [
    GeminiProvider(settings.gemini_api_key, settings.gemini_model, settings.gemini_timeout),
    OllamaProvider(settings.ollama_base_url, settings.ollama_model, settings.ollama_timeout),
]
router = LLMRouter(providers, settings.breaker_threshold, settings.breaker_cooldown)
metrics = MetricsStore([p.name for p in providers])

app = FastAPI(title="Multi-LLm Gateway", version="1.0.0")


# ---------- schemas ----------
class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    history: list[HistoryItem] = Field(default_factory=list, max_length=100)

    @field_validator("message")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message cannot be empty")
        return v.strip()


class SimulateRequest(BaseModel):
    provider: str
    down: bool


# ---------- API ----------
@app.post("/api/chat")
async def chat(req: ChatRequest):
    history = [m.model_dump() for m in req.history[-settings.max_history:]]
    messages = history + [{"role": "user", "content": req.message}]
    preview = req.message[:80]

    try:
        outcome = await router.route(messages)
    except AllProvidersFailed as exc:
        metrics.record(RequestRecord(preview, False, None, False, exc.total_latency_ms, exc.attempts))
        return JSONResponse(
            status_code=503,
            content={
                "error": "No provider could answer right now.",
                "attempts": [asdict(a) for a in exc.attempts],
                "total_latency_ms": exc.total_latency_ms,
            },
        )

    metrics.record(
        RequestRecord(preview, True, outcome.provider, outcome.fallback_used, outcome.total_latency_ms, outcome.attempts)
    )
    return {
        "reply": outcome.text,
        "provider": outcome.provider,
        "fallback_used": outcome.fallback_used,
        "total_latency_ms": outcome.total_latency_ms,
        "attempts": [asdict(a) for a in outcome.attempts],
    }


@app.get("/api/stats")
async def stats():
    data = metrics.snapshot()
    states = router.states()
    for name, info in data["providers"].items():
        info.update(states[name])
    return data


@app.get("/api/health")
async def health():
    results = await asyncio.gather(*(p.health() for p in providers))
    return {p.name: {"label": p.label, **r} for p, r in zip(providers, results)}


@app.post("/api/simulate")
async def simulate(req: SimulateRequest):
    try:
        router.set_simulated(req.provider, req.down)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{req.provider}'")
    return router.states()


@app.post("/api/stats/reset")
async def reset_stats():
    metrics.reset()
    return {"ok": True}


# ---------- frontend ----------
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC_DIR / "index.html")
