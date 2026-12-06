"""AnthropicProvider — LLMClient backed by the anthropic SDK."""
from __future__ import annotations

from typing import Optional

from ..profile import CredentialProfile


class AnthropicProvider:
    """LLMClient implementation backed by the Anthropic Python SDK.

    Satisfies the ``LLMClient`` protocol from ``nodus-circuit-breaker``.

    Raises:
        ImportError: If the ``anthropic`` package is not installed.
    """

    def __init__(self, profile: CredentialProfile) -> None:
        try:
            import anthropic as _anthropic  # noqa: PLC0415
        except ImportError as exc:
            raise ImportError(
                "anthropic package required. Install with: pip install 'nodus-llm[anthropic]'"
            ) from exc
        self._profile = profile
        self._client = _anthropic.Anthropic(api_key=profile.api_key)

    def chat(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ) -> str:
        # Anthropic separates system messages
        system = ""
        user_messages = []
        for m in messages:
            if m.get("role") == "system":
                system = str(m.get("content", ""))
            else:
                user_messages.append(m)

        kwargs: dict = {
            "model": model or self._profile.model,
            "max_tokens": max_tokens or 1024,
            "messages": user_messages,
        }
        if system:
            kwargs["system"] = system
        # #7: always sent, as the OpenAI providers do. It used to be omitted at
        # 0.7, this method's default, which left Anthropic's own default of 1.0.
        kwargs["temperature"] = temperature

        response = self._client.messages.create(**kwargs)
        block = response.content[0] if response.content else None
        if block and hasattr(block, "text"):
            return block.text
        return ""

    def is_available(self) -> bool:
        try:
            self._client.models.list()
            return True
        except Exception:
            return False
