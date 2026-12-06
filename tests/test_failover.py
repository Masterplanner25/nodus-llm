from unittest.mock import MagicMock

import pytest

from nodus_llm import CredentialProfile, CredentialStore, FailoverClient, FailoverError, FailoverReason


def _profile(id="p1", priority=0):
    return CredentialProfile(id=id, provider="openai", api_key="sk", model="gpt-4o", priority=priority)


def _stub_client(response="ok", raises=None):
    c = MagicMock()
    if raises:
        c.chat.side_effect = raises
    else:
        c.chat.return_value = response
    c.is_available.return_value = True
    return c


def test_successful_chat():
    store = CredentialStore([_profile("p1")])
    stub = _stub_client("hello")
    client = FailoverClient(store, lambda _: stub)
    result = client.chat([{"role": "user", "content": "hi"}])
    assert result == "hello"


def test_failover_to_second_profile():
    store = CredentialStore([_profile("p1", 0), _profile("p2", 1)])
    p1_stub = _stub_client(raises=Exception("rate limit exceeded"))
    p2_stub = _stub_client("fallback response")

    def factory(profile):
        return p1_stub if profile.id == "p1" else p2_stub

    client = FailoverClient(store, factory, max_attempts=4)
    result = client.chat([{"role": "user", "content": "hi"}])
    assert result == "fallback response"


def test_raises_failover_error_when_exhausted():
    store = CredentialStore([_profile("p1")])
    stub = _stub_client(raises=Exception("auth error"))
    client = FailoverClient(store, lambda _: stub, max_attempts=2)
    with pytest.raises(FailoverError) as exc_info:
        client.chat([])
    assert exc_info.value.reason in (FailoverReason.AUTH, FailoverReason.EXHAUSTED)


def test_is_available_true_when_profile_not_in_cooldown():
    store = CredentialStore([_profile("p1")])
    client = FailoverClient(store, lambda _: _stub_client())
    assert client.is_available() is True


def test_is_available_false_when_all_in_cooldown():
    store = CredentialStore([_profile("p1")])
    store.mark_cooldown("p1", "rate_limit")
    client = FailoverClient(store, lambda _: _stub_client())
    assert client.is_available() is False


def test_success_clears_profile_cooldown():
    store = CredentialStore([_profile("p1")])
    stub = _stub_client("ok")
    client = FailoverClient(store, lambda _: stub)
    client.chat([])
    # After success, profile should be available (failure_count=0)
    assert len(store.available()) == 1
    assert store.get("p1")._failure_count == 0


# closes: #3
def test_docstring_does_not_promise_a_circuit_breaker_it_does_not_build():
    # It said "Each profile gets its own CircuitBreaker"; nothing constructs one.
    import inspect
    import re

    import nodus_llm.failover as failover

    source = re.sub(r'"""(.|\n)*?"""', "", inspect.getsource(failover))
    builds_a_breaker = "CircuitBreaker(" in source
    doc = failover.FailoverClient.__doc__ or ""
    assert builds_a_breaker or "gets its own ``CircuitBreaker``" not in doc
    assert "cooldown" in doc
