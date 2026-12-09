"""OpenAICompatProvider — LLMClient for any OpenAI-compatible endpoint."""
from __future__ import annotations

from typing import Optional

from ..profile import CredentialProfile


class OpenAICompatProvider:
    """LLMClient for OpenAI-compatible HTTP APIs (OpenRouter, LM Studio, etc.).

    Requires ``profile.base_url`` to be set.

    Raises:
        ImportError: If the ``openai`` package is not installed.
        ValueError: If ``profile.base_url`` is not set.
    """

    def __init__(self, profile: CredentialProfile) -> None:
        if not profile.base_url:
            raise ValueError(
                f"CredentialProfile '{profile.id}' must have base_url set for compat provider."
            )
        try:
            from openai import OpenAI  # noqa: PLC0415
        except ImportError as exc:
            raise ImportError(
                "openai package required. Install with: pip install 'nodus-llm[openai]'"
            ) from exc
        self._profile = profile
        self._client = OpenAI(api_key=profile.api_key, base_url=profile.base_url)

    def chat(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        kwargs = {
            "model": model or self._profile.model,
            "messages": messages,
            "temperature": 0.7 if temperature is None else temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        response = self._client.chat.completions.create(**kwargs)
        return response.choices[0].message.content or ""

    def is_available(self) -> bool:
        return True   # can't easily ping compat endpoints
