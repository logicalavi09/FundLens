"""Provider registry – selects the configured provider from settings."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.core.exceptions import AINotConfiguredError
from app.providers.base import BaseAIProvider, GroqProvider, OpenAIProvider

_REGISTRY: dict[str, type[BaseAIProvider]] = {
    GroqProvider.name: GroqProvider,
    OpenAIProvider.name: OpenAIProvider,
}


def available_providers() -> list[str]:
    return sorted(_REGISTRY)


def build_provider(name: str, settings: Settings | None = None) -> BaseAIProvider:
    settings = settings or get_settings()
    key = name.strip().lower()
    provider_cls = _REGISTRY.get(key)
    if provider_cls is None:
        raise AINotConfiguredError(
            f"Unknown AI provider '{name}'. Supported providers: {', '.join(available_providers())}.",
            details={"provider": name, "supported": available_providers()},
        )
    return provider_cls.from_settings(settings)  # type: ignore[attr-defined]


def get_configured_provider(settings: Settings | None = None) -> BaseAIProvider:
    settings = settings or get_settings()
    return build_provider(settings.ai_provider, settings)
