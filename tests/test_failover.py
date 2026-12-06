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
    # #5: the classified reason, not EXHAUSTED (accepting either hid the defect).
    assert exc_info.value.reason == FailoverReason.AUTH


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


# #4: substring matching in list order classified context-length errors as auth
# ("401" inside a token count, "auth" inside "author") or rate_limit ("429").

@pytest.mark.parametrize("message", [
    "Error code: 400 - This model's maximum context length is 8192 tokens. "
    "However, your messages resulted in 14013 tokens.",
    "Error code: 400 - maximum context length exceeded; request by author_id=7",
    "Error code: 400 - context_length_exceeded (prompt had 34290 tokens)",
    "prompt is too long: 210000 tokens > 200000 maximum",
])
# closes: #4
def test_context_length_errors_are_context_overflow(message):
    from nodus_llm.failover import _classify_error

    assert _classify_error(Exception(message)) == FailoverReason.CONTEXT_OVERFLOW


@pytest.mark.parametrize("message, reason", [
    ("Error code: 429 - Rate limit reached for gpt-4o", FailoverReason.RATE_LIMIT),
    ("Too Many Requests", FailoverReason.RATE_LIMIT),
    ("Error code: 401 - Incorrect API key provided", FailoverReason.AUTH),
    ("HTTP 403", FailoverReason.AUTH),
    ("Unauthorized", FailoverReason.AUTH),
    ("You exceeded your current quota, please check your plan and billing details",
     FailoverReason.BILLING),
    ("Your credit balance is too low to access the Anthropic API", FailoverReason.BILLING),
])
# closes: #4
def test_status_and_words_are_matched_as_such(message, reason):
    from nodus_llm.failover import _classify_error

    assert _classify_error(Exception(message)) == reason


# closes: #4
def test_a_number_or_word_that_merely_contains_a_code_is_not_one():
    from nodus_llm.failover import _classify_error

    # Neither "34290" nor "14290" is a 429; "author" is not "auth". The unknown-error
    # default (AUTH) still applies, so assert the specific misreads are gone instead.
    assert _classify_error(Exception("prompt had 34290 tokens; retry")) != FailoverReason.RATE_LIMIT
    assert _classify_error(Exception("billing for 14013 units")) == FailoverReason.BILLING


# closes: #4
def test_structured_status_and_sdk_class_names_win():
    from nodus_llm.failover import _classify_error

    class WithStatus(Exception):
        def __init__(self, message, status_code):
            super().__init__(message)
            self.status_code = status_code

    class WithResponse(Exception):
        def __init__(self, status_code):
            super().__init__("upstream error")
            self.response = type("R", (), {"status_code": status_code})()

    class RateLimitError(Exception):
        pass

    class AuthenticationError(Exception):
        pass

    assert _classify_error(WithStatus("slow down", 429)) == FailoverReason.RATE_LIMIT
    assert _classify_error(WithStatus("payment required", 402)) == FailoverReason.BILLING
    assert _classify_error(WithResponse(401)) == FailoverReason.AUTH
    assert _classify_error(RateLimitError("x")) == FailoverReason.RATE_LIMIT
    assert _classify_error(AuthenticationError("x")) == FailoverReason.AUTH
    # A context overflow is the request's fault whatever its status.
    assert _classify_error(WithStatus("maximum context length is 8192", 400)) == \
        FailoverReason.CONTEXT_OVERFLOW


# #5: running out of profiles raised EXHAUSTED and dropped the real reason.

def _failing_client(message):
    return _stub_client(raises=Exception(message))


# closes: #5
@pytest.mark.parametrize("max_attempts", [16, 1])
def test_failover_error_reports_why_profiles_failed_on_both_exits(max_attempts):
    # 16 > 2 profiles: the "none available" exit. 1: the max_attempts exit.
    store = CredentialStore([_profile("p1"), _profile("p2")])
    stub = _failing_client("Error code: 429 - Rate limit reached")
    client = FailoverClient(store, lambda _: stub, max_attempts=max_attempts)
    with pytest.raises(FailoverError) as exc_info:
        client.chat([{"role": "user", "content": "hi"}])
    assert exc_info.value.reason == FailoverReason.RATE_LIMIT
    assert "429" in str(exc_info.value.last_error)


# closes: #5
def test_exhausted_only_when_nothing_was_tried():
    store = CredentialStore([_profile("p1")])
    store.mark_cooldown("p1", FailoverReason.RATE_LIMIT)
    stub = _failing_client("never called")
    client = FailoverClient(store, lambda _: stub)
    with pytest.raises(FailoverError) as exc_info:
        client.chat([{"role": "user", "content": "hi"}])
    assert exc_info.value.reason == FailoverReason.EXHAUSTED
    assert exc_info.value.last_error is None


# closes: #5
def test_chat_has_one_raise_site():
    # Two raise sites reported the reason two ways; one cannot drift.
    import inspect
    import re

    source = re.sub(r'"""(.|\n)*?"""', "", inspect.getsource(FailoverClient.chat))
    assert source.count("raise FailoverError(") == 1


# #6: a context-overflow error cooled down each profile in turn, so one oversized
# request took every credential offline.

OVERFLOW = ("Error code: 400 - This model's maximum context length is 128000 tokens. "
            "However, your messages resulted in 150000 tokens.")


# closes: #6
def test_context_overflow_is_raised_at_once_and_cools_nothing_down():
    store = CredentialStore([_profile("p0", 0), _profile("p1", 1), _profile("p2", 2)])
    stub = _stub_client(raises=Exception(OVERFLOW))
    client = FailoverClient(store, lambda _: stub)
    with pytest.raises(FailoverError) as exc_info:
        client.chat([{"role": "user", "content": "x" * 600_000}])
    assert exc_info.value.reason == FailoverReason.CONTEXT_OVERFLOW
    assert stub.chat.call_count == 1, "the oversized request was retried on other profiles"
    assert [p.id for p in store.available()] == ["p0", "p1", "p2"]


# closes: #6
def test_a_good_request_still_works_after_an_oversized_one():
    store = CredentialStore([_profile("p0")])
    calls = []

    def chat(messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            raise Exception(OVERFLOW)
        return "fine"

    stub = _stub_client()
    stub.chat.side_effect = chat
    client = FailoverClient(store, lambda _: stub)
    with pytest.raises(FailoverError):
        client.chat([{"role": "user", "content": "x" * 600_000}])
    assert client.chat([{"role": "user", "content": "hi"}]) == "fine"


def test_other_failures_still_cool_down_and_rotate():
    # Control: only context overflow skips the cooldown.
    store = CredentialStore([_profile("p0", 0), _profile("p1", 1)])
    stub = _stub_client(raises=Exception("Error code: 429 - Rate limit reached"))
    client = FailoverClient(store, lambda _: stub)
    with pytest.raises(FailoverError) as exc_info:
        client.chat([{"role": "user", "content": "hi"}])
    assert exc_info.value.reason == FailoverReason.RATE_LIMIT
    assert stub.chat.call_count == 2
    assert store.available() == []
