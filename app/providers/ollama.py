"""Fallback provider: Ollama running locally."""
import httpx

from .base import LLMProvider, ProviderError


class OllamaProvider(LLMProvider):
    name = "ollama"
    label = "Ollama"

    def __init__(self, base_url: str, model: str, timeout: float):
        self.base_url = base_url
        self.model = model
        self.timeout = timeout

    async def generate(self, messages: list[dict]) -> str:
        payload = {"model": self.model, "messages": messages, "stream": False}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.ConnectError:
            raise ProviderError(f"Ollama is not running at {self.base_url}", kind="network")
        except httpx.TimeoutException:
            raise ProviderError("Ollama timed out", kind="timeout")
        except httpx.HTTPError as exc:
            raise ProviderError(f"Ollama network error: {exc.__class__.__name__}", kind="network")

        if resp.status_code == 404:
            raise ProviderError(
                f"Model '{self.model}' not found. Run: ollama pull {self.model}",
                kind="http_error",
                status=404,
            )
        if resp.status_code >= 400:
            raise ProviderError(
                f"Ollama error {resp.status_code}: {resp.text[:160]}",
                kind="http_error",
                status=resp.status_code,
            )

        try:
            text = resp.json()["message"]["content"].strip()
        except (KeyError, ValueError, TypeError):
            raise ProviderError("Ollama returned an unexpected response", kind="empty")

        if not text:
            raise ProviderError("Ollama returned an empty response", kind="empty")
        return text

    async def health(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
            resp.raise_for_status()
            names = [m.get("name", "") for m in resp.json().get("models", [])]
        except Exception:
            return {"ok": False, "detail": "Not reachable"}
        if not any(n == self.model or n.startswith(f"{self.model}:") for n in names):
            return {"ok": False, "detail": f"Model {self.model} not pulled"}
        return {"ok": True, "detail": f"Running, model {self.model}"}
