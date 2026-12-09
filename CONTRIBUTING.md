# Contributing to nodus-llm

## Setup

```bash
git clone https://github.com/Masterplanner25/nodus-llm.git
cd nodus-llm
pip install -e ".[dev]" ruff==0.17.6
```

## Running tests and lint

```bash
pytest tests/ -q
ruff check .
```

Tests use stand-in provider objects (`unittest.mock` in `test_failover.py`), so they
need no API keys, no network and no provider SDK. `tests/test_providers.py` checks what
each provider sends, with a recording stand-in for the SDK client.
`tests/test_real_sdks.py` runs each provider through its real SDK against a local
server, and skips without it: `pip install -e ".[all]"` first. CI runs it.

## Code style

- Python 3.11+
- No required external dependencies (pure stdlib for core logic)
- Type hints on all public functions (the package ships `py.typed`)
- Provider SDKs are always optional extras (`[openai]`, `[anthropic]`)
- `nodus-circuit-breaker` is `TYPE_CHECKING`-only — keep it that way; importing it at
  module level would make it a dependency nobody declared
- New providers go in `nodus_llm/providers/` and import their SDK inside `__init__`,
  raising an `ImportError` that names the extra to install

## Names other packages import

Renaming or moving any of these breaks a consumer, underscore or not:

- `FailoverClient` and `CredentialStore` from the package root, with
  `CredentialStore(profiles=...)` and `FailoverClient(store, provider_fn)`;
- `nodus_llm.profile.CredentialProfile` / `CredentialStore`, and the private
  `nodus_llm.failover._classify_error`;
- `nodus_llm.providers.anthropic.AnthropicProvider`,
  `nodus_llm.providers.openai.OpenAIProvider` and
  `nodus_llm.providers.compat.OpenAICompatProvider`.

CI imports each of these from the installed wheel.

## Submitting changes

`main` is protected. Every change goes through a pull request, including the
maintainer's.

1. Fork the repo, or create a branch from `main`.
2. Add tests for any new behaviour, and run a new negative test against the unfixed
   code to see it fail.
3. Add an entry under `## [Unreleased]` in `CHANGELOG.md`, in the same PR.
4. Open a pull request saying what changes and why.
5. CI (`.github/workflows/ci.yml`) runs the `test` job. It runs ruff and pytest on
   Python 3.11 and pytest on 3.12 and 3.13. It then builds the wheel and sdist, checks
   them with `twine check`, imports the installed wheel without extras, and runs
   `tests/test_real_sdks.py` with `[all]`. The PR can merge only when `test` passes and the branch
   is up to date with `main`. Use "Update branch" on the PR if it falls behind.
