"""FailoverClient — LLMClient with multi-credential rotation."""
from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, Callable, Optional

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


# #4: context overflow is decided first, from the message, because it is the
# request's fault whatever status accompanies it (usually 400). Then structured
# data, then whole-word message patterns. The old table matched substrings in
# order, so "401"/"429" hit any number containing them (a token count) and "auth"
# hit "author", ahead of the context phrases.
_CONTEXT_OVERFLOW = re.compile(
    r"context[_ ]length|maximum context|context window|prompt is too long"
    r"|too many tokens|exceeds? the (?:model'?s? )?(?:maximum )?context"
)

_STATUS_REASONS: dict[int, str] = {
    429: FailoverReason.RATE_LIMIT,
    402: FailoverReason.BILLING,
    401: FailoverReason.AUTH,
    403: FailoverReason.AUTH,
}

# Exception class names the openai and anthropic SDKs use, matched by name so no
# SDK has to be importable here.
_CLASS_REASONS: dict[str, str] = {
    "RateLimitError": FailoverReason.RATE_LIMIT,
    "AuthenticationError": FailoverReason.AUTH,
    "PermissionDeniedError": FailoverReason.AUTH,
}

# Message fallback, whole words only. A status code counts only next to a word
# that says it is one ("status 429", "error code: 401", "HTTP 403").
_MESSAGE_REASONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\brate[ _]limit|\btoo many requests\b"), FailoverReason.RATE_LIMIT),
    (re.compile(r"\bbilling\b|\bpayment\b|\binsufficient[_ ]quota\b|\bcredit balance\b"),
     FailoverReason.BILLING),
    (re.compile(r"\bunauthori[sz]ed\b|\bauthentication\b|\b(?:invalid|incorrect) (?:x-)?api[ -]key\b"
                r"|\bpermission denied\b|\bforbidden\b"), FailoverReason.AUTH),
]
_STATUS_IN_MESSAGE = re.compile(r"\b(?:status(?: code)?|error code|code|http)\b\W{0,3}(\d{3})\b")


def _status_code(exc: Exception) -> Optional[int]:
    for source in (exc, getattr(exc, "response", None)):
        code = getattr(source, "status_code", None)
        if isinstance(code, int):
            return code
    return None


def _classify_error(exc: Exception) -> str:
    """Map a provider exception to a FailoverReason constant.

    In order: a context-overflow message; the exception's ``status_code`` (or its
    ``response``'s); the SDK exception class name; whole-word message patterns,
    including a status code written next to "status", "code" or "HTTP". An error
    none of these recognise is treated as ``AUTH``, which cools the credential down.
    """
    msg = str(exc).lower()
    if _CONTEXT_OVERFLOW.search(msg):
        return FailoverReason.CONTEXT_OVERFLOW

    status = _status_code(exc)
    if status in _STATUS_REASONS:
        return _STATUS_REASONS[status]
    for cls in type(exc).__mro__:
        if cls.__name__ in _CLASS_REASONS:
            return _CLASS_REASONS[cls.__name__]

    for pattern, reason in _MESSAGE_REASONS:
        if pattern.search(msg):
            return reason
    written = _STATUS_IN_MESSAGE.search(msg)
    if written and int(written.group(1)) in _STATUS_REASONS:
        return _STATUS_REASONS[int(written.group(1))]
    return FailoverReason.AUTH  # default: treat unknown errors as auth issues


class FailoverClient:
    """LLMClient that rotates through ``CredentialProfiles`` on failure.

    A failed profile is put in cooldown by ``CredentialStore.mark_cooldown``, for a
    length that depends on the failure reason (30 s for a rate limit, up to 24 h for
    billing; reset by a success), and the next available profile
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
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Run a chat completion with automatic profile rotation on failure.

        *temperature* reaches the provider only when given; otherwise the
        provider's own default applies.

        Raises:
            FailoverError: When no profile is left to try, or after
                *max_attempts*. Its ``reason`` is the classified reason of the last
                failure; ``EXHAUSTED`` only when nothing was tried (every profile
                was already in cooldown).
        """
        sampling: dict[str, Any] = {} if temperature is None else {"temperature": temperature}
        last_exc: Optional[Exception] = None
        # Stays EXHAUSTED only if no attempt is made.
        last_reason = FailoverReason.EXHAUSTED

        for attempt in range(self._max_attempts):
            profiles = self._store.available()
            if not profiles:
                break

            profile = profiles[0]
            client = self._client_for(profile)

            try:
                result = client.chat(messages, model=model or profile.model,
                                     max_tokens=max_tokens, **sampling)
                self._store.mark_success(profile.id)
                return result
            except Exception as exc:
                last_exc = exc
                last_reason = _classify_error(exc)
                if last_reason == FailoverReason.CONTEXT_OVERFLOW:
                    # #6: the request is at fault, not the credential. It would fail
                    # on every profile, so stop here, and cool nothing down: each
                    # rotation used to put another profile in cooldown, so one
                    # oversized request took every credential offline.
                    logger.warning(
                        "[FailoverClient] profile=%s: context overflow; not retried, "
                        "no cooldown", profile.id,
                    )
                    break
                backoff = self._store.mark_cooldown(profile.id, last_reason)
                logger.warning(
                    "[FailoverClient] profile=%s failed (%s), backoff=%.0fs, attempt=%d/%d",
                    profile.id, last_reason, backoff, attempt + 1, self._max_attempts,
                )

        # #5: one raise for both exits. Running out of profiles raised EXHAUSTED and
        # dropped the classified reason, and with fewer than max_attempts profiles
        # that was nearly always the exit taken.
        raise FailoverError(last_reason, last_exc)

    def is_available(self) -> bool:
        """True if at least one profile is not in cooldown."""
        return len(self._store.available()) > 0
