from nodus_llm import CONTEXT_WINDOWS, context_window_for, would_overflow


def test_context_window_for_known_model():
    assert context_window_for("gpt-4o") == 128_000


def test_context_window_for_prefix_match():
    assert context_window_for("gpt-4o-mini") == 128_000   # prefix match


def test_context_window_for_claude():
    assert context_window_for("claude-sonnet-4-6") == 200_000


def test_context_window_for_unknown():
    assert context_window_for("unknown-model-xyz") is None


def test_context_windows_not_empty():
    assert len(CONTEXT_WINDOWS) > 5


def test_would_overflow_false_for_short_messages():
    msgs = [{"role": "user", "content": "hi"}]
    assert would_overflow(msgs, "gpt-4o") is False


def test_would_overflow_true_for_very_long_content():
    # ~200k tokens of content should overflow gpt-4o's 128k window
    big = "word " * 200_000
    msgs = [{"role": "user", "content": big}]
    assert would_overflow(msgs, "gpt-4o") is True


def test_would_overflow_false_for_unknown_model():
    # Unknown model returns False (can't determine)
    assert would_overflow([{"role": "user", "content": "x"}], "unknown-xyz") is False
