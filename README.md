# nodus-llm

**Multi-credential LLM client with automatic failover and provider abstraction.**

Rotates through ordered credential profiles when an LLM call fails, putting
each failed credential into an exponential cooldown whose length depends on why
it failed (30s for a rate limit, up to 24h for billing). No
required external dependencies; provider SDKs are optional extras.

> **Status:** v0.3.0 — published on [PyPI](https://pypi.org/project/nodus-llm/).

---

## Install

```bash
pip install nodus-llm

# With OpenAI support (also needed for OpenAI-compatible endpoints):
pip install "nodus-llm[openai]"

# With Anthropic support:
pip install "nodus-llm[anthropic]"

# Both:
pip install "nodus-llm[all]"
```

---

## What it provides

| Component | Purpose |
|---|---|
| `CredentialProfile` | One API key + provider + model, with cooldown state |
| `CredentialStore` | Profiles ordered by priority, with availability tracking |
| `FailoverClient` | Rotates profiles on failure; each failure starts a cooldown |
| `FailoverError` | Raised when no profile succeeds |
| `FailoverReason` | String constants: `RATE_LIMIT`, `AUTH`, `BILLING`, `CONTEXT_OVERFLOW`, `EXHAUSTED` |
| `context_window_for(model)` | Token limit for a known model, by name prefix |
| `would_overflow(messages, model)` | Context window check before sending |
| `CONTEXT_WINDOWS` | Dict of model-name prefix → token limit |

The providers live in `nodus_llm.providers.openai`, `.anthropic` and
`.compat`; they are not exported from the package root.

---

## Quick start

```python
from nodus_llm import CredentialProfile, CredentialStore, FailoverClient
from nodus_llm.providers.openai import OpenAIProvider

store = CredentialStore([
    CredentialProfile("primary", "openai", "sk-primary", "gpt-4o", priority=0),
    CredentialProfile("backup",  "openai", "sk-backup",  "gpt-4o-mini", priority=1),
])

client = FailoverClient(store, provider_fn=OpenAIProvider)
reply = client.chat([{"role": "user", "content": "Hello!"}])
```

---

## CredentialProfile and CredentialStore

```python
from nodus_llm import CredentialProfile, CredentialStore

profile = CredentialProfile(
    id="main",             # unique within a store
    provider="openai",     # a label: "openai" | "anthropic" | "compat" | ...
    api_key="sk-abc123",
    model="gpt-4o",        # default model for this profile
    base_url=None,         # required by OpenAICompatProvider
    context_window=128_000,
    priority=0,            # lower is tried first
)

store = CredentialStore([profile])

available = store.available()                  # profiles not in cooldown, by priority
seconds = store.mark_cooldown("main", "auth")  # starts cooldown; returns its length
print(seconds, profile.is_available)
store.mark_success("main")                     # clears cooldown and failure count
print(profile.is_available)
```

Output:

```
900.0 False
True
```

The cooldown depends on `reason` (since #17), stepping up with consecutive
failures and reset by a success:

| `reason` | Schedule |
|---|---|
| `"rate_limit"` | 30s → 1m → 2m → 5m (cap) |
| `"auth"` | 15m → 30m → 1h → 2h → 6h (cap) |
| `"billing"` | 1h → 4h → 24h (cap) |
| anything else | 5m → 10m → 20m → 40m → 1h (cap) |

`auth` is shorter than `billing` because an error nobody recognises is
classified as `auth` too. `provider` is a label only; the `provider_fn` you pass to
`FailoverClient` decides which SDK is used.

---

## FailoverClient

```python
from nodus_llm import FailoverClient, FailoverError, FailoverReason

store = CredentialStore([
    CredentialProfile("first",  "openai", "sk-bad-key", "gpt-4o", priority=0),
    CredentialProfile("second", "openai", "sk-good",    "gpt-4o", priority=1),
])
client = FailoverClient(store, provider_fn=OpenAIProvider)

reply = client.chat(
    messages=[{"role": "user", "content": "Hello!"}],
    max_tokens=256,
)
print(reply, [p.id for p in store.available()])

store.mark_cooldown("second", "rate_limit")   # now nothing is available
try:
    client.chat([{"role": "user", "content": "Hello again"}])
except FailoverError as exc:
    print(exc.reason, exc.last_error)
```

Output (against a stand-in provider that rejects `sk-bad-key` with
`Error code: 401 - unauthorized`):

```
stub reply ['second']
exhausted None
```

`chat(messages, model=None, temperature=None, max_tokens=None)` returns the
reply text. `temperature` reaches the provider only when you pass it. On each call it takes the first available profile, and on an
exception it:

1. Classifies the error into a `FailoverReason`: a context-length message first
   (`"maximum context length"`, `"prompt is too long"`, …), then the exception's
   `status_code` (`429`, `402`, `401`/`403`) or SDK class (`RateLimitError`,
   `AuthenticationError`), then whole words in the message (`"rate limit"`,
   `"billing"`, `"unauthorized"`, a code written as `"Error code: 429"`).
   **An error matching none of them is classified as `AUTH`.**
2. If the reason is `CONTEXT_OVERFLOW`, stops: the request is at fault and would
   fail on every profile, so it raises `FailoverError(reason="context_overflow")`
   at once and puts no profile in cooldown (since #6).
3. Otherwise puts that profile into cooldown, for a length that depends on the
   reason (see the schedule table above), and moves to the next available
   profile.
4. Raises `FailoverError` when no profile is left to try, or after
   `max_attempts` attempts (default 16). Either way its `reason` is the
   classified reason of the last failure; it is `EXHAUSTED` only when no attempt
   was made, because every profile was already in cooldown.

`FailoverError` has `reason` (a `FailoverReason` string) and `last_error` (the
last provider exception, or `None` when nothing was tried). Before #5, running
out of profiles reported `EXHAUSTED` and dropped the classified reason, so a
store whose profiles all failed nearly always ended with `EXHAUSTED`.

The client for each profile is built once by `provider_fn` and reused.
`FailoverClient` does not use a circuit breaker; its only protection is the
per-profile cooldown. Exceptions raised by `provider_fn` itself (for example
`ImportError` when an SDK is missing) are not caught.

---

## Providers

### OpenAI

```python
from nodus_llm.providers.openai import OpenAIProvider

client = FailoverClient(store, provider_fn=OpenAIProvider)
```

Requires `pip install "nodus-llm[openai]"`. Uses `profile.base_url` when set.
`temperature` defaults to 0.7.

### Anthropic

```python
from nodus_llm.providers.anthropic import AnthropicProvider

client = FailoverClient(store, provider_fn=AnthropicProvider)
```

Requires `pip install "nodus-llm[anthropic]"`. `system` messages are passed as
Anthropic's `system` parameter (the last one wins), `max_tokens` defaults to
1024, and the reply is the text of every text block. `temperature` is sent only
when you pass it. The `anthropic` SDK removed it in 1.x: there it is dropped
with a `UserWarning`. Older SDKs send it, and Anthropic refuses it for models
that no longer take it.

### OpenAI-compatible endpoints

```python
from nodus_llm.providers.compat import OpenAICompatProvider

local = CredentialStore([
    CredentialProfile(
        "local", "compat", "local-key", "llama-3.1-8b",
        base_url="http://localhost:11434/v1",
    ),
])
client = FailoverClient(local, provider_fn=OpenAICompatProvider)
```

Uses the `openai` SDK, so it also requires `pip install "nodus-llm[openai]"`.
`temperature` defaults to 0.7. It raises `ValueError` for a profile without `base_url`.

---

## Context window utilities

```python
from nodus_llm import context_window_for, would_overflow, CONTEXT_WINDOWS

print(context_window_for("gpt-4o-mini"))   # matched by prefix "gpt-4o"
print(context_window_for("my-model"))      # unknown

messages = [{"role": "user", "content": "..." * 10000}]
if would_overflow(messages, "gpt-4", max_tokens_reserved=4_096):
    print("truncate or summarise before sending")

print(CONTEXT_WINDOWS["claude-sonnet-4"])
```

Output:

```
128000
None
truncate or summarise before sending
200000
```

`context_window_for` matches the model name by prefix, in the order of
`CONTEXT_WINDOWS`. `would_overflow` returns `False` for an unknown model. It
counts tokens with `tiktoken` when that is installed, and otherwise estimates
about four characters per token, plus 4 per message. It looks the window up
by model name; it does not read `CredentialProfile.context_window`.

---

## Custom provider

Any callable `(CredentialProfile) -> client` works as `provider_fn`. The
client needs a `chat` method that accepts `model`, `temperature` and
`max_tokens` keywords, with a default for `temperature`: `FailoverClient` always
passes the other two, and `temperature` only when its caller gave one.

```python
class MyProvider:
    def __init__(self, profile):
        self.profile = profile

    def chat(self, messages, model=None, temperature=0.7, max_tokens=None):
        return f"custom response from {model}"

client = FailoverClient(
    CredentialStore([CredentialProfile("mine", "custom", "key", "my-model")]),
    provider_fn=MyProvider,
)
print(client.chat([{"role": "user", "content": "hi"}]))
```

Output:

```
custom response from my-model
```

---

## Design

- **No required dependencies.** Core credential management and failover are
  pure stdlib. Provider SDKs are opt-in extras.
- **`nodus-circuit-breaker` is type-check only.** Its `LLMClient` protocol is
  referenced under `TYPE_CHECKING` for annotations; there is no runtime
  import, and no circuit breaker is created.
- **Exponential backoff per credential.** Each profile has independent
  cooldown state; a profile in cooldown is skipped until it expires. Cooldown
  state lives in memory and is lost on restart.

---

## Development

```bash
pip install -e ".[dev]"
pytest tests/ -q
```

---

## License

MIT — see [LICENSE](LICENSE).
