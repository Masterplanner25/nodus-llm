import time
from nodus_llm import CredentialProfile, CredentialStore


def _profile(id="p1", priority=0):
    return CredentialProfile(id=id, provider="openai", api_key="sk-test", model="gpt-4o", priority=priority)


def test_profile_available_by_default():
    p = _profile()
    assert p.is_available is True


def test_mark_cooldown_makes_unavailable():
    p = _profile()
    p.mark_cooldown(3600)
    assert p.is_available is False


def test_mark_success_clears_cooldown():
    p = _profile()
    p.mark_cooldown(3600)
    p.mark_success()
    assert p.is_available is True
    assert p._failure_count == 0


def test_store_available_returns_sorted_by_priority():
    s = CredentialStore([_profile("p2", priority=2), _profile("p1", priority=0)])
    avail = s.available()
    assert avail[0].id == "p1"   # lower priority first


def test_store_available_excludes_cooldown():
    s = CredentialStore([_profile("p1"), _profile("p2")])
    s.mark_cooldown("p1", "rate_limit")
    avail = s.available()
    assert len(avail) == 1
    assert avail[0].id == "p2"


def test_store_mark_cooldown_applies_backoff():
    s = CredentialStore([_profile("p1")])
    seconds = s.mark_cooldown("p1", "rate_limit")
    assert seconds == 300.0   # first failure = 5 min


def test_store_backoff_increases():
    p = _profile("p1")
    s = CredentialStore([p])
    # Each mark_cooldown increments failure_count → backoff grows.
    # Clear only _cooldown_until between calls so the profile is available
    # again without resetting the failure count.
    for expected in [300, 600, 1200, 2400, 3600]:
        p._cooldown_until = None   # make available again; keep failure_count
        seconds = s.mark_cooldown("p1", "rate_limit")
        assert seconds == float(expected)


def test_store_mark_success_restores():
    s = CredentialStore([_profile("p1")])
    s.mark_cooldown("p1", "auth")
    s.mark_success("p1")
    assert len(s.available()) == 1


def test_store_get():
    s = CredentialStore([_profile("p1")])
    p = s.get("p1")
    assert p is not None and p.id == "p1"
    assert s.get("missing") is None


def test_store_all():
    s = CredentialStore([_profile("a"), _profile("b")])
    assert len(s.all()) == 2
