# Contributing to nodus-llm

## Setup

```bash
git clone https://github.com/Masterplanner25/nodus-llm.git
cd nodus-llm
pip install -e ".[dev]"
```

## Running tests

```bash
pytest tests/ -q
```

Tests use stand-in provider objects (`unittest.mock` in `test_failover.py`) — no
API keys or provider SDKs needed.

## Code style

- Python 3.11+
- No required external dependencies (pure stdlib for core logic)
- Provider SDKs are always optional extras (`[openai]`, `[anthropic]`)
- `nodus-circuit-breaker` is `TYPE_CHECKING`-only — keep it that way
- New providers go in `nodus_llm/providers/` and should guard the SDK
  import with a helpful `ImportError` message

## Submitting changes

1. Fork the repo and create a branch from `main`
2. Add tests for any new behaviour
3. Ensure `pytest tests/ -q` passes
4. Open a pull request with a description of what changes and why
