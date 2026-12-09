"""OpenAIProvider — LLMClient backed by the openai SDK."""
from __future__ import annotations

from typing import Optional

from ..profile import CredentialProfile


class OpenAIProvider:
    """LLMClient implementation backed by the OpenAI Python SDK.

    Satisfies the ``LLMClient`` protocol from ``nodus-circuit-breaker``.

    Raises:
        ImportError: If the ``openai`` package is not installed.
    """

    def __init__(self, profile: CredentialProfile) -> None:
        try:
            from openai import OpenAI  # noqa: PLC0415
        except ImportError as exc:
            raise ImportError(
                "openai package required. Install with: pip install 'nodus-llm[openai]'"
            ) from exc
        self._profile = profile
        self._client = OpenAI(
            api_key=profile.api_key,
            **({"base_url": profile.base_url} if profile.base_url else {}),
        )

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
        try:
            self._client.models.list()
            return True
        except Exception:
            return False
