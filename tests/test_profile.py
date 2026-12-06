import pytest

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
    # A reason with no schedule of its own keeps the default: first failure = 5 min.
    s = CredentialStore([_profile("p1")])
    seconds = s.mark_cooldown("p1", "something_else")
    assert seconds == 300.0


def test_store_backoff_increases():
    p = _profile("p1")
    s = CredentialStore([p])
    # Each mark_cooldown increments failure_count → backoff grows.
    # Clear only _cooldown_until between calls so the profile is available
    # again without resetting the failure count.
    for expected in [300, 600, 1200, 2400, 3600, 3600]:
        p._cooldown_until = None   # make available again; keep failure_count
        seconds = s.mark_cooldown("p1", "something_else")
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


# #17: mark_cooldown ignored its reason; every failure got 5 min doubling to 1 h.

def _walk(reason, steps):
    p = _profile("p1")
    s = CredentialStore([p])
    out = []
    for _ in range(steps):
        p._cooldown_until = None   # available again; failure count kept
        out.append(s.mark_cooldown("p1", reason))
    return out


# closes: #17
@pytest.mark.parametrize("reason, expected", [
    ("rate_limit", [30, 60, 120, 300, 300]),
    ("auth", [900, 1800, 3600, 7200, 21600, 21600]),
    ("billing", [3600, 14400, 86400, 86400]),
])
def test_each_reason_has_its_own_schedule_and_cap(reason, expected):
    assert _walk(reason, len(expected)) == [float(x) for x in expected]


# closes: #17
def test_schedules_are_keyed_by_real_failover_reasons():
    # profile.py spells the reasons out (failover.py imports it); a typo here
    # would silently send that reason to the default schedule.
    from nodus_llm import FailoverReason
    from nodus_llm.profile import _COOLDOWN_SCHEDULES

    known = {FailoverReason.RATE_LIMIT, FailoverReason.AUTH, FailoverReason.BILLING}
    assert set(_COOLDOWN_SCHEDULES) == known


# closes: #17
def test_a_success_resets_the_schedule():
    p = _profile("p1")
    s = CredentialStore([p])
    for _ in range(3):
        p._cooldown_until = None
        s.mark_cooldown("p1", "rate_limit")
    s.mark_success("p1")
    assert s.mark_cooldown("p1", "rate_limit") == 30.0
