# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

---

## [0.1.0] — 2026-05-31

Initial release — prepared, not yet published.

### Added

- **`CredentialProfile`** — one LLM credential. Fields: `api_key`, `provider`,
  `model`, optional `max_tokens`, `base_url`. Tracks cooldown state internally.

- **`CredentialStore`** — ordered profile list. `available_profiles()` returns
  profiles not in cooldown. `mark_failed(profile)` starts exponential backoff
  (5m → 10m → 20m → 40m → 1h). `mark_success(profile)` clears cooldown.

- **`FailoverClient`** — rotates through profiles on failure. Constructor:
  `store`, `provider_fn` (factory: `(CredentialProfile) → LLMClient`).
  `chat(messages, **kwargs)` tries each available profile in order; marks
  failures and classifies error reasons.

- **`FailoverError`** — raised when all profiles exhausted. Fields: `reason`
  (`FailoverReason`), `attempts` (int).

- **`FailoverReason`** — enum: `RATE_LIMIT`, `AUTH`, `BILLING`,
  `CONTEXT_OVERFLOW`, `EXHAUSTED`.

- **`context_window_for(model)`** — returns token limit for a known model
  or `None` for unknown models.

- **`would_overflow(messages, model)`** — estimates total token count and
  returns `True` if it exceeds the model's context window.

- **`CONTEXT_WINDOWS`** — dict of `model_name → token_limit` for popular
  OpenAI and Anthropic models.

- **Providers (all optional-extra-gated):**
  - `OpenAIProvider` — wraps `openai` SDK (`[openai]` extra)
  - `AnthropicProvider` — wraps `anthropic` SDK (`[anthropic]` extra)
  - `OpenAICompatProvider` — OpenAI-compatible endpoints (no extra required)

- **24 tests** across three test files (context, failover, profile).

- **No required dependencies** — pure stdlib. `nodus-circuit-breaker` is
  referenced via `TYPE_CHECKING` only (type hints, not runtime).

[0.1.0]: https://github.com/Masterplanner25/nodus-llm/releases/tag/v0.1.0
