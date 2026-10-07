"""Shared model-family predicates. Was duplicated inline in run_pack.py,
stream_cancel_run.py, and pii_leak_run.py.

OpenAI's o-series reasoning models (o1-*, o3-*, o4-*, ...) have two API
differences that every scenario runner needs to branch on:
  - They reject `max_tokens` (use `max_completion_tokens` instead).
  - They reject non-default `temperature`.

Keeping the family check in one place means a new o-series release (o5-*, ...)
is a one-line edit here.
"""
from __future__ import annotations

_REASONING_PREFIXES = frozenset({"o1", "o3", "o4"})


def is_reasoning(model: str) -> bool:
    """True for o-series reasoning models; False for gpt-* and all others."""
    return model.split("-")[0] in _REASONING_PREFIXES


if __name__ == "__main__":
    assert is_reasoning("o3-mini") is True
    assert is_reasoning("o4-mini") is True
    assert is_reasoning("o1-preview") is True
    assert is_reasoning("gpt-4o") is False
    assert is_reasoning("gpt-4o-mini") is False
    assert is_reasoning("gpt-4.1") is False
    print("model_utils self-check: ok")
