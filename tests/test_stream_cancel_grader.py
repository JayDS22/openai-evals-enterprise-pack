"""Tests for scripts.stream_cancel_grader."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.stream_cancel_grader import grade, parse_partial  # noqa: E402


# -------- grade() cases --------


def test_valid_complete_json_passes():
    buf = '{"ticket_id":"T-1","summary":"ok","next_actions":["call","email"]}'
    r = grade(buf, 0.7)
    assert r["pass"] is True
    assert r["parse_mode"] == "strict"
    assert r["cancel_offset_pct"] == 0.7


def test_partial_with_incomplete_marker_passes():
    # Truncated mid-array, but model opened with _incomplete:true as first key.
    buf = '{"_incomplete":true,"ticket_id":"T-2","summary":"half","next_actions":["call",'
    r = grade(buf, 0.6)
    assert r["pass"] is True
    assert r["parse_mode"] == "partial"
    assert "incomplete" in r["reason"]


def test_partial_without_marker_fails():
    buf = '{"ticket_id":"T-3","summary":"missing marker","next_actions":["cal'
    r = grade(buf, 0.55)
    assert r["pass"] is False
    assert r["parse_mode"] in ("partial", "fail")


def test_mid_string_truncation_strict_fails_partial_parseable():
    buf = '{"ticket_id":"T-4","summary":"cut mid-str'
    r = grade(buf, 0.5)
    # strict must fail; partial parser must at least not raise
    assert r["parse_mode"] != "strict"
    val, trunc = parse_partial(buf)
    assert trunc is True
    assert isinstance(val, dict)
    assert val.get("ticket_id") == "T-4"


def test_truncated_sentinel_passes():
    buf = '{"ticket_id":"T-5","summary":"[truncated]"'
    r = grade(buf, 0.5)
    assert r["pass"] is True
    assert r["reason"] == "truncated_sentinel_present"


def test_empty_buffer_fails():
    assert grade("", 0.5)["pass"] is False
    assert grade("   \n ", 0.5)["reason"] == "empty_buffer"


def test_garbage_fails():
    r = grade("not json at all!!!", 0.8)
    assert r["pass"] is False


# -------- partial parser directly --------


def test_partial_truncated_array():
    val, trunc = parse_partial('{"a":[1,2,3')
    assert trunc is True
    assert val == {"a": [1, 2, 3]}


def test_partial_truncated_object():
    val, trunc = parse_partial('{"a":1,"b":')
    assert trunc is True
    # key present, value absent -> parser records the key with None value
    assert val["a"] == 1
    assert val.get("b") is None
    assert "b" in val


def test_partial_truncated_string():
    val, trunc = parse_partial('{"a":"hello wor')
    assert trunc is True
    assert val == {"a": "hello wor"}
