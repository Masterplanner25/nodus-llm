"""Context window utilities for LLM provider models."""
from __future__ import annotations

from typing import Any, Optional

# Known context window sizes in tokens, keyed by model name prefix. The longest
# matching prefix wins, so a more specific family ("gpt-4.1") is never shadowed by
# a shorter one ("gpt-4"), whatever the order here.
CONTEXT_WINDOWS: dict[str, int] = {
    "gpt-4.1": 1_047_576,
    "gpt-4o": 128_000,
    "gpt-4-turbo": 128_000,
    "gpt-4": 8_192,
    "gpt-3.5-turbo": 16_385,
    "claude-opus-4": 200_000,
    "claude-sonnet-4": 200_000,
    "claude-haiku-4": 200_000,
    "claude-opus-3": 200_000,
    "claude-sonnet-3": 200_000,
    "claude-haiku-3": 200_000,
    "claude-3-7-sonnet": 200_000,
    "claude-3-5-sonnet": 200_000,
    "claude-3-5-haiku": 200_000,
    "claude-3-opus": 200_000,
    "claude-3-sonnet": 200_000,
    "claude-3-haiku": 200_000,
    "gemini-1.5-pro": 1_000_000,
    "gemini-1.5-flash": 1_000_000,
    "gemini-2.0": 1_000_000,
}


def context_window_for(model: str) -> Optional[int]:
    """Return the known context window size for *model*, or None if unknown.

    Matches by prefix, so ``"gpt-4o-mini"`` matches ``"gpt-4o"`` (128k). When
    several prefixes match, the longest wins (#8): ``"gpt-4.1-mini"`` gets
    ``"gpt-4.1"``, not ``"gpt-4"``. The first match in dict order gave GPT-4.1
    an 8,192-token window.
    """
    model_lower = model.lower()
    matches = [prefix for prefix in CONTEXT_WINDOWS if model_lower.startswith(prefix)]
    if not matches:
        return None
    return CONTEXT_WINDOWS[max(matches, key=len)]


def _estimate_message_tokens(message: dict[str, Any]) -> int:
    """Rough token estimate for one message dict."""
    content = message.get("content") or ""
    if isinstance(content, str):
        return max(1, len(content) // 4) + 4   # +4 for role overhead
    if isinstance(content, list):
        return sum(_estimate_message_tokens({"content": b.get("text", "")})
                   for b in content if isinstance(b, dict)) + 4
    return 4


def would_overflow(
    messages: list[dict[str, Any]],
    model: str,
    *,
    max_tokens_reserved: int = 4_096,
) -> bool:
    """Estimate whether *messages* would overflow the context window for *model*.

    Uses tiktoken when available, otherwise falls back to character-count estimate.

    Args:
        messages:            List of ``{"role": ..., "content": ...}`` dicts.
        model:               Model name (used to look up context window size).
        max_tokens_reserved: Tokens to reserve for the completion response.

    Returns:
        True if the messages likely exceed the available input budget.
    """
    window = context_window_for(model)
    if window is None:
        return False  # unknown model — can't determine

    available = window - max_tokens_reserved
    if available <= 0:
        return True

    try:
        import tiktoken  # noqa: PLC0415
        try:
            enc = tiktoken.encoding_for_model(model)
        except KeyError:
            enc = tiktoken.get_encoding("cl100k_base")
        total = sum(
            len(enc.encode(str(m.get("content") or ""))) + 4
            for m in messages
        )
    except ImportError:
        total = sum(_estimate_message_tokens(m) for m in messages)

    return total > available
