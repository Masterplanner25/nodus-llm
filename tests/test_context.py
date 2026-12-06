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


# #8: the first prefix in dict order won, so "gpt-4" shadowed "gpt-4.1".

# closes: #8
def test_every_known_prefix_resolves_to_its_own_window():
    # A shorter key shadowing a longer one is exactly what this catches.
    for prefix, size in CONTEXT_WINDOWS.items():
        assert context_window_for(prefix) == size, prefix
        assert context_window_for(prefix + "-2026-01-01") == size, prefix


# closes: #8
def test_gpt_4_1_and_claude_3_5_3_7_families():
    assert context_window_for("gpt-4.1") == 1_047_576
    assert context_window_for("gpt-4.1-mini") == 1_047_576
    assert context_window_for("gpt-4.1-nano-2025-04-14") == 1_047_576
    assert context_window_for("gpt-4") == 8_192
    assert context_window_for("gpt-4-0613") == 8_192
    for model in ("claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022",
                  "claude-3-7-sonnet-20250219"):
        assert context_window_for(model) == 200_000, model


# closes: #8
def test_would_overflow_uses_the_right_window_for_gpt_4_1():
    medium = [{"role": "user", "content": "x" * 40_000}]  # ~10k tokens
    assert would_overflow(medium, "gpt-4.1") is False
    assert would_overflow(medium, "gpt-4") is True
