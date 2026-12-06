"""CredentialProfile and CredentialStore — multi-credential LLM profile rotation."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional

# Exponential backoff schedule (seconds) keyed by consecutive failure count. The
# default, for a reason not in _COOLDOWN_SCHEDULES.
_BACKOFF_SCHEDULE = [300, 600, 1200, 2400, 3600]  # 5m → 10m → 20m → 40m → 1h cap

# #17: cooldown schedules by failure reason (the FailoverReason values; spelled
# out here because failover.py imports this module). A rate limit clears in
# seconds to a minute; billing does not clear by itself; auth sits between,
# because an error the classifier does not recognise is classified as auth too.
_COOLDOWN_SCHEDULES: dict[str, list[int]] = {
    "rate_limit": [30, 60, 120, 300],               # 30s → 1m → 2m → 5m cap
    "auth": [900, 1800, 3600, 7200, 21600],         # 15m → 30m → 1h → 2h → 6h cap
    "billing": [3600, 14400, 86400],                # 1h → 4h → 24h cap
}


def cooldown_schedule(reason: str) -> list[int]:
    """The backoff schedule, in seconds, for a failure of *reason*."""
    return _COOLDOWN_SCHEDULES.get(reason, _BACKOFF_SCHEDULE)


@dataclass
class CredentialProfile:
    """One set of credentials for one LLM provider + model.

    Attributes
    ----------
    id:             Unique identifier within a ``CredentialStore``.
    provider:       Provider name: ``"openai"``, ``"anthropic"``, ``"compat"``.
    api_key:        API key (or access token) for this profile.
    model:          Default model to use (e.g. ``"gpt-4o"``).
    base_url:       Base URL for OpenAI-compatible endpoints.
    context_window: Max tokens this model accepts (default 128 000).
    priority:       Sort order — lower is tried first.
    """

    id: str
    provider: str
    api_key: str
    model: str
    base_url: Optional[str] = None
    context_window: int = 128_000
    priority: int = 0

    # Runtime state — not persisted, not in __repr__
    _cooldown_until: Optional[datetime] = field(default=None, repr=False, compare=False)
    _failure_count: int = field(default=0, repr=False, compare=False)

    @property
    def is_available(self) -> bool:
        """True if the profile is not currently in cooldown."""
        if self._cooldown_until is None:
            return True
        return datetime.now(timezone.utc) >= self._cooldown_until

    def mark_cooldown(self, duration_seconds: float) -> None:
        """Put this profile in cooldown for *duration_seconds*."""
        self._failure_count += 1
        self._cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=duration_seconds)

    def mark_success(self) -> None:
        """Clear cooldown and failure count."""
        self._failure_count = 0
        self._cooldown_until = None


class CredentialStore:
    """Ordered list of ``CredentialProfile`` objects with availability tracking.

    Profiles are sorted by ``priority`` (ascending); the lowest-priority profile
    is tried first.  Profiles in cooldown are skipped.

    Usage::

        store = CredentialStore([
            CredentialProfile("p1", "openai", "sk-key-1", "gpt-4o", priority=0),
            CredentialProfile("p2", "openai", "sk-key-2", "gpt-4o", priority=1),
        ])
        available = store.available()   # returns p1 first
    """

    def __init__(self, profiles: list[CredentialProfile]) -> None:
        self._profiles = sorted(profiles, key=lambda p: p.priority)
        self._lock = threading.Lock()

    def available(self) -> list[CredentialProfile]:
        """Return profiles not in cooldown, sorted by priority."""
        with self._lock:
            return [p for p in self._profiles if p.is_available]

    def mark_cooldown(self, profile_id: str, reason: str) -> float:
        """Apply exponential backoff to the profile. Returns seconds until available.

        The schedule depends on *reason* (#17), indexed by the profile's
        consecutive failures and reset by a success:

        - ``rate_limit``: 30 s → 1 min → 2 min → 5 min (cap)
        - ``auth``: 15 min → 30 min → 1 h → 2 h → 6 h (cap)
        - ``billing``: 1 h → 4 h → 24 h (cap)
        - any other reason: 5 min → 10 min → 20 min → 40 min → 1 h (cap)
        """
        with self._lock:
            profile = self._get_locked(profile_id)
            if profile is None:
                return 0.0
            schedule = cooldown_schedule(reason)
            idx = min(profile._failure_count, len(schedule) - 1)
            seconds = float(schedule[idx])
            profile.mark_cooldown(seconds)
            return seconds

    def mark_success(self, profile_id: str) -> None:
        with self._lock:
            profile = self._get_locked(profile_id)
            if profile is not None:
                profile.mark_success()

    def get(self, profile_id: str) -> Optional[CredentialProfile]:
        with self._lock:
            return self._get_locked(profile_id)

    def all(self) -> list[CredentialProfile]:
        with self._lock:
            return list(self._profiles)

    def _get_locked(self, profile_id: str) -> Optional[CredentialProfile]:
        for p in self._profiles:
            if p.id == profile_id:
                return p
        return None

    def __len__(self) -> int:
        return len(self._profiles)
