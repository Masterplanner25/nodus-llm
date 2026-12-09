# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

---

## [0.3.0] — 2026-12-09

**Claude works again** (#20). 0.2.0's `AnthropicProvider` raised `TypeError` on every
call with a current `anthropic` SDK. **A minor, because callers can notice:**
`temperature` is passed to a provider only when the caller gives one.

### Changed

- **`temperature` defaults to `None`, meaning the provider's own default** (#20). The
  OpenAI providers still use 0.7. `AnthropicProvider` sends nothing, so with an
  `anthropic` SDK older than 1.x a caller who passed no temperature now gets
  Anthropic's 1.0 where 0.2.0 sent 0.7; pass `temperature=0.7` to keep it. **Not
  additive:** `FailoverClient` no longer passes `temperature` to a provider when its
  caller gave none, so a custom provider's `chat` needs a default for it.

### Fixed

- **`AnthropicProvider.chat` raised `TypeError` on every call with anthropic 1.x or
  2.x** (#20). Those SDKs removed `temperature`, which 0.2.0 always passed, and a fresh
  `pip install "nodus-llm[anthropic]"` gets one of them. A temperature the caller does
  ask for is now dropped with a `UserWarning` when the SDK cannot send it.
- **A reply that began with a thinking block came back as `""`** (#20).
  `AnthropicProvider.chat` read only the first content block. It now returns the text
  of every text block.

### Tooling

- CI runs each provider's `chat` through its real SDK against a local server
  (`tests/test_real_sdks.py`), on the newest SDKs and on anthropic 0.x. It used to only
  construct them.

---

## [0.2.0] — 2026-12-06

**A minor, because failover behaves differently for callers** (#5, #6, #17):
`FailoverError.reason` reports why the profiles failed instead of `exhausted`, a
context-overflow error is raised at once instead of being retried on every
credential, and cooldown lengths depend on the failure reason. Also #4 (errors are
classified by status and whole words), #7, #8, #3, `py.typed` and packaging
metadata. The first release with a git tag and a GitHub release; 0.1.0 was
published to PyPI only.

### Added

- **`py.typed`**: the package's annotations are visible to type checkers. Every
  public function is annotated and mypy is clean; the wheel ships the marker, and
  CI checks that it does.

### Changed

- **The cooldown depends on why a credential failed** (#17). `mark_cooldown`
  ignored its `reason`, so every failure got 5 min doubling to 1 h. Now
  `rate_limit` is 30 s → 1 min → 2 min → 5 min, `auth` 15 min → 30 min → 1 h → 2 h
  → 6 h, and `billing` 1 h → 4 h → 24 h; any other reason keeps the old schedule,
  and a success still resets it. A rate-limited key comes back far sooner, and a
  key with no credit is retried far less often. `auth` stops short of `billing`
  because unrecognised errors are classified as `auth`. **Not additive:** cooldown
  lengths change for those three reasons.
- **`FailoverClient`'s docstring no longer promises a `CircuitBreaker` per profile**
  (#3). None was ever created; the only per-profile protection is the cooldown in
  `CredentialStore.mark_cooldown`. The docstring now says so, as the README does.
- **`context_window_for` picks the longest matching prefix, and knows GPT-4.1 and
  Claude 3.5/3.7** (#8). It returned the first prefix in dict order, so `gpt-4.1*`
  got `gpt-4`'s 8,192 tokens and `would_overflow` fired on any prompt over ~4k
  tokens; and `claude-3-5-*` / `claude-3-7-*` matched nothing, so `would_overflow`
  was always False for them. Added `gpt-4.1` (1,047,576), `claude-3-5-sonnet`,
  `claude-3-5-haiku` and `claude-3-7-sonnet` (200,000).
- Packaging metadata: an SPDX `license = "MIT"` expression with `license-files`,
  keywords, classifiers (Python 3.11 to 3.13, which CI tests; `Typing :: Typed`), and
  Changelog and Issues links on PyPI. 0.1.0 declared no classifiers.

### Fixed

- **`AnthropicProvider` sends the temperature asked for** (#7). It omitted
  `temperature` when it was 0.7, the method's default, so Anthropic's own default of
  1.0 applied, and the same `FailoverClient.chat` sampled at 0.7 on OpenAI and 1.0 on
  Anthropic. It is always sent now, as the OpenAI providers do. A caller who relied on
  Anthropic's 1.0 passes `temperature=1.0`. `tests/test_providers.py` is the first
  test of the providers.

- **Context-length errors were classified as `auth` or `rate_limit`** (#4).
  `_classify_error` matched substrings in list order, so `"401"` / `"429"` were found
  inside token counts (`14013`, `34290`) and `"auth"` inside `author`, ahead of the
  context-length phrases. It now checks context overflow first (including Anthropic's
  "prompt is too long"), then the exception's `status_code` and SDK class name, then
  whole-word message patterns; a status code in a message counts only next to
  "status", "code" or "HTTP". Unknown errors are still classified as `auth`. Some
  errors now get a different reason than before, which changes which credentials cool
  down.

- **`FailoverError.reason` says why the profiles failed** (#5). `chat` had two exits:
  running out of available profiles raised `EXHAUSTED` and dropped the classified
  reason, and `max_attempts` raised the real one. With fewer profiles than
  `max_attempts` (16 by default) the first was nearly always taken, so callers saw
  `exhausted` whatever went wrong. Both exits now raise the last classified reason;
  `EXHAUSTED` means nothing was tried. **Not additive:** code that matched
  `reason == "exhausted"` to mean "everything failed" now sees `rate_limit`,
  `auth`, `billing` or `context_overflow`; catch `FailoverError` itself for that.

- **One oversized request no longer takes every credential offline** (#6). A
  context-overflow error put the profile in cooldown and rotated, so the same request
  failed on, and cooled down, each profile in turn; well-formed requests then failed
  until the cooldowns expired. `chat` now raises `FailoverError(reason=
  "context_overflow")` on the first one, without retrying it or cooling anything
  down. Other reasons keep the same cooldown schedule as before. **Not additive:**
  the request is no longer retried on other profiles.

---

## [0.1.0] — 2026-05-31

Initial release.

### Added

- **`CredentialProfile`** — one LLM credential. Fields: `id`, `provider`,
  `api_key`, `model`, optional `base_url`, `context_window` (default 128 000),
  `priority` (default 0). Tracks cooldown state internally.

- **`CredentialStore`** — profile list sorted by `priority`. `available()`
  returns profiles not in cooldown. `mark_cooldown(profile_id, reason)`
  starts exponential backoff (5m → 10m → 20m → 40m → 1h).
  `mark_success(profile_id)` clears cooldown. Also `get(profile_id)`, `all()`.

- **`FailoverClient`** — rotates through profiles on failure. Constructor:
  `store`, `provider_fn` (factory: `(CredentialProfile) → LLMClient`),
  keyword `max_attempts` (default 16).
  `chat(messages, model?, temperature?, max_tokens?)` tries the first
  available profile, puts it in cooldown on failure, and classifies the
  error reason.

- **`FailoverError`** — raised when no profile succeeds. Attributes: `reason`
  (a `FailoverReason` string), `last_error` (the last provider exception).

- **`FailoverReason`** — class of string constants: `RATE_LIMIT`, `AUTH`,
  `BILLING`, `CONTEXT_OVERFLOW`, `EXHAUSTED`.

- **`context_window_for(model)`** — returns token limit for a known model
  or `None` for unknown models.

- **`would_overflow(messages, model)`** — estimates total token count and
  returns `True` if it exceeds the model's context window.

- **`CONTEXT_WINDOWS`** — dict of model-name prefix → token limit for
  popular OpenAI, Anthropic and Gemini models.

- **Providers (all optional-extra-gated):**
  - `OpenAIProvider` — wraps `openai` SDK (`[openai]` extra)
  - `AnthropicProvider` — wraps `anthropic` SDK (`[anthropic]` extra)
  - `OpenAICompatProvider` — OpenAI-compatible endpoints (uses the `openai`
    SDK, so it also needs the `[openai]` extra)

- **24 tests** across three test files (context, failover, profile).

- **No required dependencies** — pure stdlib. `nodus-circuit-breaker` is
  referenced via `TYPE_CHECKING` only (type hints, not runtime).

0.1.0 has no git tag or GitHub release, so it links to PyPI.

[0.3.0]: https://github.com/Masterplanner25/nodus-llm/releases/tag/v0.3.0
[0.2.0]: https://github.com/Masterplanner25/nodus-llm/releases/tag/v0.2.0
[0.1.0]: https://pypi.org/project/nodus-llm/0.1.0/
