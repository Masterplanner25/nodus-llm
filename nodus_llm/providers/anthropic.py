"""AnthropicProvider — LLMClient backed by the anthropic SDK."""
from __future__ import annotations

import inspect
import warnings
from typing import Any, Callable, Optional

from ..profile import CredentialProfile


def _accepts(fn: Callable[..., Any], name: str) -> bool:
    params = inspect.signature(fn).parameters
    return name in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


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
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Run one chat completion and return the reply's text.

        *temperature* is sent only when given. anthropic 1.x removed it from the
        SDK, so there it is dropped with a ``UserWarning``. With an older SDK it is
        sent, and Anthropic refuses it for models that no longer take it.
        """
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
        create = self._client.messages.create
        if temperature is not None:
            # #20: passing it to an SDK without it raised TypeError on every call.
            # Warn rather than raise: a FailoverClient may be moving a request from
            # a provider that does take it.
            if _accepts(create, "temperature"):
                kwargs["temperature"] = temperature
            else:
                warnings.warn(
                    "the installed anthropic SDK does not accept temperature; "
                    f"temperature={temperature} was not sent",
                    stacklevel=2,
                )

        response = create(**kwargs)
        # #20: the first block can be thinking, with the text after it.
        return "".join(b.text for b in response.content if b.type == "text")

    def is_available(self) -> bool:
        try:
            self._client.models.list()
            return True
        except Exception:
            return False
