"""nodus-llm — multi-credential LLM client with automatic failover.

Wraps nodus-circuit-breaker's LLMClient protocol and adds credential rotation:
ordered profiles, per-credential exponential backoff (5m→10m→20m→40m→1h),
context window validation, and typed failure reasons.

Credential management:
    CredentialProfile  — one api_key + provider + model with cooldown state
    CredentialStore    — ordered profile list with availability tracking

Failover:
    FailoverClient     — LLMClient that rotates profiles on failure
    FailoverError      — raised when all profiles exhausted
    FailoverReason     — RATE_LIMIT | AUTH | BILLING | CONTEXT_OVERFLOW | EXHAUSTED

Context utilities:
    context_window_for(model) → int | None
    would_overflow(messages, model) → bool
    CONTEXT_WINDOWS             — dict of known model → token limit

Providers (require optional extras):
    OpenAIProvider     — openai SDK (pip install 'nodus-llm[openai]')
    AnthropicProvider  — anthropic SDK (pip install 'nodus-llm[anthropic]')
    OpenAICompatProvider — OpenAI-compatible endpoints
"""
from .context import CONTEXT_WINDOWS, context_window_for, would_overflow
from .failover import FailoverClient, FailoverError, FailoverReason
from .profile import CredentialProfile, CredentialStore

__all__ = [
    # Credentials
    "CredentialProfile",
    "CredentialStore",
    # Failover
    "FailoverClient",
    "FailoverError",
    "FailoverReason",
    # Context
    "CONTEXT_WINDOWS",
    "context_window_for",
    "would_overflow",
]
