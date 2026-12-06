"""Provider request shapes, with the SDK client replaced by a recorder.

The providers had no tests. Each is built without running `__init__` (which
imports its SDK) and given a stand-in client that records the keyword
arguments of the create call, so these run with no SDK, key or network.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nodus_llm.profile import CredentialProfile
from nodus_llm.providers.anthropic import AnthropicProvider
from nodus_llm.providers.compat import OpenAICompatProvider
from nodus_llm.providers.openai import OpenAIProvider

PROFILE = CredentialProfile(id="p", provider="x", api_key="k", model="default-model",
                            base_url="http://localhost:9")


class _Recorder:
    def __init__(self, response):
        self.calls = []
        self._response = response

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._response


def _anthropic():
    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider._profile = PROFILE
    rec = _Recorder(SimpleNamespace(content=[SimpleNamespace(text="hi")]))
    provider._client = SimpleNamespace(messages=rec)
    return provider, rec


def _openai_like(cls):
    provider = cls.__new__(cls)
    provider._profile = PROFILE
    rec = _Recorder(SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="hi"))]))
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=rec))
    return provider, rec


PROVIDERS = {
    "anthropic": _anthropic,
    "openai": lambda: _openai_like(OpenAIProvider),
    "compat": lambda: _openai_like(OpenAICompatProvider),
}

MESSAGES = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hello"}]


# closes: #7
@pytest.mark.parametrize("name", sorted(PROVIDERS))
@pytest.mark.parametrize("call, expected", [
    ({}, 0.7),                       # the method's default
    ({"temperature": 0.7}, 0.7),     # the default, passed explicitly
    ({"temperature": 0.2}, 0.2),
    ({"temperature": 0.0}, 0.0),
])
def test_every_provider_sends_the_temperature_asked_for(name, call, expected):
    # Anthropic omitted it at 0.7, so Anthropic's own default of 1.0 applied and
    # the same FailoverClient.chat sampled differently by provider.
    provider, rec = PROVIDERS[name]()
    assert provider.chat(MESSAGES, **call) == "hi"
    assert rec.calls[0]["temperature"] == expected


def test_anthropic_still_separates_the_system_message():
    provider, rec = _anthropic()
    provider.chat(MESSAGES)
    sent = rec.calls[0]
    assert sent["system"] == "be brief"
    assert sent["messages"] == [{"role": "user", "content": "hello"}]
    assert sent["model"] == "default-model"
