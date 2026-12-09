# nodus-llm — Claude instructions

## What this is, and where it sits

A multi-credential LLM client with failover: `CredentialProfile`/`CredentialStore` hold an
ordered list of credentials with per-credential cooldown, `FailoverClient` rotates through
them on failure and raises `FailoverError` with a `FailoverReason`, and `context.py` has
model context-window helpers. Optional providers in `nodus_llm/providers/` (`openai`,
`anthropic`, `compat`). No required dependencies. Published to **PyPI** as `nodus-llm`
(module `nodus_llm`).

- It does **not** depend on `nodus-lang` and is **not** a registered dependent (not in
  `tools/nodus_lang_dependents.json` in the language repo, `C:\dev\Coding Language`).
- `nodus-circuit-breaker` appears only under `TYPE_CHECKING` (the `LLMClient` protocol
  type). It is not a runtime dependency, despite the language repo's
  `docs/ecosystem/PACKAGE_QUICK_REF.md` listing it as one. Keep it that way: importing it
  at module level would make it required without declaring it.
- **nodus-sdk depends on it** (`nodus-sdk[llm]`). `C:\dev\nodus-sdk\nodus_sdk\bridges\llm.py`
  does `from nodus_llm import FailoverClient, CredentialStore`, then
  `CredentialStore(profiles=...)` and `FailoverClient(store, provider_fn)`. So
  **`FailoverClient` and `CredentialStore` must stay exported from the package root,
  `CredentialStore` must keep its `profiles` keyword, and `FailoverClient` must keep
  `(store, provider_fn)` as its first two positional arguments.** Renaming or removing
  one breaks nodus-sdk.
- Other local consumers import deeper paths: `C:\dev\claw` imports
  `nodus_llm.profile.CredentialProfile`/`CredentialStore` and the **private**
  `nodus_llm.failover._classify_error`; `C:\dev\claudecodenodus` imports
  `nodus_llm.providers.anthropic.AnthropicProvider`, `.openai.OpenAIProvider` and
  `.compat.OpenAICompatProvider`. Moving or renaming those breaks them, underscore or not.

## Running and testing

```powershell
cd C:\dev\nodus-llm
& "C:/dev/Coding Language/.venv/Scripts/python.exe" -m pytest -q
```

No API keys or network: providers are mocked. `tests/test_providers.py` (since #7)
checks what each provider sends, by giving it a recording stand-in for the SDK client;
it accepts any argument, so it cannot notice an SDK changing (#20). `tests/test_real_sdks.py`
runs each provider's `chat` through its real SDK against a local server; it **skips**
for an SDK that is not installed, so a local pass may have skipped it.

**CI** (`.github/workflows/ci.yml`, since 2026-12-06) runs one job, `test`, on every push
and PR. It installs `.[dev]` on Python 3.11 (the floor), runs ruff (pinned in CI; its
rules are stated in `pyproject.toml`) and pytest, and runs pytest again on 3.12 and
3.13. It builds the wheel and sdist, runs `twine check`, and installs the wheel outside
the checkout: with no extras, every name the consumers above import must resolve, no
provider SDK or `nodus-circuit-breaker` may be installed, and constructing a provider
must name its extra; with `[all]`, `tests/test_real_sdks.py` must pass on the newest
SDKs and on `anthropic<1`. `test` is the required
status check on `main`, and the branch must be up to date with `main`. The protection
applies to admins too. Renaming the job means changing the protection rule in the same
change.

## Gotchas

- `_classify_error` (#4) decides, in order: a context-overflow phrase in the message;
  the exception's `status_code` (or its `response`'s); the SDK class name
  (`RateLimitError`, `AuthenticationError`, `PermissionDeniedError`); whole-word message
  patterns, with a status code counted only next to "status"/"code"/"HTTP". Never
  match a bare number or a short word inside the message: "401" was found in token
  counts and "auth" in "author". An **unrecognised error is still classified as
  `AUTH`**, which puts that credential into cooldown. claw imports this private
  function, so a change to what it returns reaches claw.
- **Trust the code over prose.** `FailoverClient`'s docstring once said each profile gets
  its own `CircuitBreaker`; `failover.py` never constructs one, and the docstring now
  says so (#3). `FailoverReason` is a class of string
  constants, not an enum; `FailoverError` has `reason` and `last_error`.

## Version: one place

`pyproject.toml` (`version =`). No `__version__`, no test pins it. The status lines in
`README.md` and `llms.txt` name it as prose.

## Release

1. `CHANGELOG.md` `[Unreleased]` → `[X.Y.Z] — date`; bump `pyproject.toml` and the status
   lines.
2. Run the suite. PR to `main` and merge it (`main` requires a PR).
3. Clear `dist/` (it holds older builds), then from a clean tree `python -m build` →
   `python -m twine check dist/*`.
4. `python -m twine upload dist/nodus_llm-X.Y.Z*` (account-scoped token in
   `~/.pypirc`). **Never write a token into any file in any repo.**
5. Tag `vX.Y.Z` and create the GitHub release **only after** the upload succeeds
   (0.2.0 was the first with a tag and a GitHub release; 0.1.0 was PyPI-only).
6. `pip install nodus-llm==X.Y.Z` in a fresh venv to confirm. PyPI's JSON API and simple
   index lag for minutes after an upload; that is not a failed upload.
7. If a root export or constructor changed, run `C:\dev\nodus-sdk`'s suite against it.

## Repo mechanics

- Default branch `main`. Branch, PR, the user merges. Commit with the
  `Co-Authored-By: Claude <model you are running> <noreply@anthropic.com>` trailer.
- A commit or PR body with `fix`/`close`/`resolve` before `#N` closes issue N on merge,
  even after "not". Only use them for issues the change resolves.
- `CHANGELOG.md` entries go in `[Unreleased]` in the same PR as the change.
- `Session Handoff Summary.md` at the root is gitignored: local notes on where work
  stopped, never committed.
- Write files containing backslashes with the editor tools, not shell heredocs.
