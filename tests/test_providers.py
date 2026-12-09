"""Provider request shapes, with the SDK client replaced by a recorder.

The providers had no tests. Each is built without running `__init__` (which
imports its SDK) and given a stand-in client that records the keyword
arguments of the create call, so these run with no SDK, key or network.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nodus_llm.failover import FailoverClient
from nodus_llm.profile import CredentialProfile, CredentialStore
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
    rec = _Recorder(SimpleNamespace(content=[SimpleNamespace(type="text", text="hi")]))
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
@pytest.mark.parametrize("asked", [0.7, 0.2, 0.0])
def test_every_provider_sends_the_temperature_asked_for(name, asked):
    # Anthropic omitted it at 0.7, then the default, so Anthropic's own default of
    # 1.0 applied to a caller who had asked for 0.7.
    provider, rec = PROVIDERS[name]()
    assert provider.chat(MESSAGES, temperature=asked) == "hi"
    assert rec.calls[0]["temperature"] == asked


# closes: #20
@pytest.mark.parametrize("name, sent", [("anthropic", None), ("openai", 0.7), ("compat", 0.7)])
@pytest.mark.parametrize("through_failover", [False, True])
def test_the_temperature_when_none_is_asked_for(name, sent, through_failover):
    provider, rec = PROVIDERS[name]()
    client = (FailoverClient(CredentialStore(profiles=[PROFILE]), lambda _: provider)
              if through_failover else provider)
    assert client.chat(MESSAGES) == "hi"
    assert rec.calls[0].get("temperature") == sent


# closes: #20
def test_a_temperature_the_sdk_cannot_take_is_dropped_with_a_warning():
    # anthropic 1.x: messages.create has no temperature, and no **kwargs either.
    provider, rec = _anthropic()

    class NoTemperature:
        def create(self, *, model, max_tokens, messages, system=None):
            return rec.create(model=model, max_tokens=max_tokens, messages=messages)

    provider._client = SimpleNamespace(messages=NoTemperature())
    with pytest.warns(UserWarning, match="temperature=0.2 was not sent"):
        assert provider.chat(MESSAGES, temperature=0.2) == "hi"
    assert len(rec.calls) == 1


# closes: #20
@pytest.mark.parametrize("blocks, text", [
    ([("thinking", "hmm"), ("text", "hello")], "hello"),
    ([("text", "hello "), ("text", "there")], "hello there"),
    ([("thinking", "hmm")], ""),
    ([], ""),
])
def test_the_anthropic_reply_is_every_text_block(blocks, text):
    provider, rec = _anthropic()
    rec._response = SimpleNamespace(content=[
        SimpleNamespace(type=kind, **{kind: value}) for kind, value in blocks])
    assert provider.chat(MESSAGES) == text


def test_anthropic_still_separates_the_system_message():
    provider, rec = _anthropic()
    provider.chat(MESSAGES)
    sent = rec.calls[0]
    assert sent["system"] == "be brief"
    assert sent["messages"] == [{"role": "user", "content": "hello"}]
    assert sent["model"] == "default-model"
