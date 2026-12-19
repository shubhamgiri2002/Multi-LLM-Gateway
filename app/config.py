"""Application settings, loaded from environment variables / .env file."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    gemini_timeout: float = float(os.getenv("GEMINI_TIMEOUT", "20"))

    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2")
    ollama_timeout: float = float(os.getenv("OLLAMA_TIMEOUT", "120"))

    breaker_threshold: int = int(os.getenv("BREAKER_THRESHOLD", "3"))
    breaker_cooldown: float = float(os.getenv("BREAKER_COOLDOWN", "30"))

    max_history: int = int(os.getenv("MAX_HISTORY", "10"))


settings = Settings()
