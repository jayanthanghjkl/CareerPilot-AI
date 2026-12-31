"""Pick the single LLM provider from settings (SRS §6: one integration)."""

from __future__ import annotations

from app.config import Settings
from app.llm.base import LLMProvider, ProviderUnavailableError
from app.llm.mock import MockLLMProvider


def get_llm_provider(settings: Settings) -> LLMProvider:
    provider = (settings.llm_provider or "mock").strip().lower()
    if provider == "mock":
        return MockLLMProvider()
    # Real providers (openai / gemini / anthropic / groq) are wired here in
    # the Hour 1-2 step once the key in .env is verified (§10 "before the
    # clock"). Failing loudly beats silently falling back to the mock.
    raise ProviderUnavailableError(
        f"LLM provider {provider!r} is selected but not wired yet. "
        "Implement it in app/llm/factory.py with an API key from .env, "
        "or set LLM_PROVIDER=mock for the skeleton."
    )
