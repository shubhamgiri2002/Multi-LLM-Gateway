"""Primary provider: Google Gemini (REST API)."""
import httpx

from .base import LLMProvider, ProviderError

API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    name = "gemini"
    label = "Gemini"

    def __init__(self, api_key: str, model: str, timeout: float):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def generate(self, messages: list[dict]) -> str:
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set", kind="not_configured")

        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages
        ]
        url = f"{API_BASE}/models/{self.model}:generateContent"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key},
                    json={"contents": contents},
                )
        except httpx.TimeoutException:
            raise ProviderError("Gemini timed out", kind="timeout")
        except httpx.HTTPError as exc:
            raise ProviderError(f"Gemini network error: {exc.__class__.__name__}", kind="network")

        if resp.status_code == 429:
            raise ProviderError("Gemini rate limit reached", kind="rate_limit", status=429)
        if resp.status_code >= 400:
            raise ProviderError(
                f"Gemini error {resp.status_code}: {self._error_message(resp)}",
                kind="http_error",
                status=resp.status_code,
            )

        try:
            parts = resp.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip()
        except (KeyError, IndexError, ValueError):
            raise ProviderError("Gemini returned no content (possibly blocked)", kind="empty")

        if not text:
            raise ProviderError("Gemini returned an empty response", kind="empty")
        return text

    async def health(self) -> dict:
        # No network call: checking health must not spend free-tier quota.
        if not self.api_key:
            return {"ok": False, "detail": "API key not set"}
        return {"ok": True, "detail": f"Key set, model {self.model}"}

    @staticmethod
    def _error_message(resp: httpx.Response) -> str:
        try:
            return resp.json()["error"]["message"][:160]
        except (KeyError, ValueError, TypeError):
            return resp.text[:160]
