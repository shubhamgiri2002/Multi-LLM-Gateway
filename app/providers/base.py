"""Common interface that every LLM provider implements."""
from abc import ABC, abstractmethod


class ProviderError(Exception):
    """Raised when a provider cannot produce a response.

    kind is one of: not_configured, timeout, network, rate_limit,
    http_error, empty, simulated, unexpected.
    """

    def __init__(self, message: str, kind: str = "http_error", status: int | None = None):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status = status


class LLMProvider(ABC):
    name: str = "provider"
    label: str = "Provider"

    @abstractmethod
    async def generate(self, messages: list[dict]) -> str:
        """Return the model's reply for a chat history.

        messages: [{"role": "user" | "assistant", "content": "..."}]
        Raises ProviderError on any failure.
        """

    @abstractmethod
    async def health(self) -> dict:
        """Return {"ok": bool, "detail": str} without consuming API quota."""
