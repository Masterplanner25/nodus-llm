"""FailoverClient — LLMClient with multi-credential rotation."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from nodus_circuit_breaker import LLMClient

from .profile import CredentialProfile, CredentialStore

logger = logging.getLogger(__name__)


class FailoverReason:
    """Typed failure reason constants."""

    RATE_LIMIT       = "rate_limit"
    AUTH             = "auth"
    BILLING          = "billing"
    CONTEXT_OVERFLOW = "context_overflow"
    EXHAUSTED        = "exhausted"


class FailoverError(Exception):
    """Raised when all credential profiles have been exhausted.

    Attributes
    ----------
    reason:     One of the ``FailoverReason`` constants.
    last_error: The most recent underlying provider exception.
    """

    def __init__(
        self,
        reason: str,
        last_error: Optional[Exception] = None,
    ) -> None:
        super().__init__(f"All profiles exhausted (reason={reason})")
        self._reason = reason
        self.last_error = last_error

    @property
    def reason(self) -> str:
        return self._reason


# Map provider error message substrings → FailoverReason
_REASON_MAP: list[tuple[str, str]] = [
    ("rate limit", FailoverReason.RATE_LIMIT),
    ("rate_limit", FailoverReason.RATE_LIMIT),
    ("429", FailoverReason.RATE_LIMIT),
    ("billing", FailoverReason.BILLING),
    ("payment", FailoverReason.BILLING),
    ("unauthorized", FailoverReason.AUTH),
    ("auth", FailoverReason.AUTH),
    ("401", FailoverReason.AUTH),
    ("403", FailoverReason.AUTH),
    ("context_length", FailoverReason.CONTEXT_OVERFLOW),
    ("context length", FailoverReason.CONTEXT_OVERFLOW),
    ("maximum context", FailoverReason.CONTEXT_OVERFLOW),
]


def _classify_error(exc: Exception) -> str:
    """Map a provider exception to a FailoverReason constant."""
    msg = str(exc).lower()
    for substr, reason in _REASON_MAP:
        if substr in msg:
            return reason
    return FailoverReason.AUTH  # default: treat unknown errors as auth issues


class FailoverClient:
    """LLMClient that rotates through ``CredentialProfiles`` on failure.

    A failed profile is put in cooldown by ``CredentialStore.mark_cooldown`` (5 min,
    doubling to a 1 hour cap, reset by a success) and the next available profile
    is tried. That cooldown is the only per-profile protection: no
    ``CircuitBreaker`` is created, and nodus-circuit-breaker is used only for the
    ``LLMClient`` protocol type (#3).

    Args:
        store:         ``CredentialStore`` with the ordered profile list.
        provider_fn:   Factory: ``(profile) → LLMClient``. The returned client
                       must satisfy the ``LLMClient`` protocol from
                       ``nodus-circuit-breaker``.
        max_attempts:  Maximum total attempts across all profiles (default: 16).
    """

    def __init__(
        self,
        store: CredentialStore,
        provider_fn: Callable[[CredentialProfile], "LLMClient"],
        *,
        max_attempts: int = 16,
    ) -> None:
        self._store = store
        self._provider_fn = provider_fn
        self._max_attempts = max_attempts
        self._clients: dict[str, "LLMClient"] = {}

    def _client_for(self, profile: CredentialProfile) -> "LLMClient":
        if profile.id not in self._clients:
            self._clients[profile.id] = self._provider_fn(profile)
        return self._clients[profile.id]

    def chat(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Run a chat completion with automatic profile rotation on failure.

        Raises:
            FailoverError: When all profiles have been tried and exhausted.
        """
        last_exc: Optional[Exception] = None
        last_reason = FailoverReason.EXHAUSTED

        for attempt in range(self._max_attempts):
            profiles = self._store.available()
            if not profiles:
                raise FailoverError(FailoverReason.EXHAUSTED, last_exc)

            profile = profiles[0]
            client = self._client_for(profile)

            try:
                result = client.chat(messages, model=model or profile.model,
                                     temperature=temperature, max_tokens=max_tokens)
                self._store.mark_success(profile.id)
                return result
            except Exception as exc:
                last_exc = exc
                last_reason = _classify_error(exc)
                backoff = self._store.mark_cooldown(profile.id, last_reason)
                logger.warning(
                    "[FailoverClient] profile=%s failed (%s), backoff=%.0fs, attempt=%d/%d",
                    profile.id, last_reason, backoff, attempt + 1, self._max_attempts,
                )

        raise FailoverError(last_reason, last_exc)

    def is_available(self) -> bool:
        """True if at least one profile is not in cooldown."""
        return len(self._store.available()) > 0
