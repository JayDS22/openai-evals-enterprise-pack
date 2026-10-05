"""Tests for scripts/meta_eval.py."""

from __future__ import annotations

import pytest

from scripts.meta_eval import confusion, metrics, wilson_ci


def _gold(idx: int, label: str) -> dict:
    return {"row_index": idx, "human_label": label, "input": [], "ideal": "x"}


def _log(idx: int, scenario: str, passed: bool) -> dict:
    return {"row_index": idx, "scenario": scenario, "pass": passed}


def test_perfect_agreement():
    gold = [_gold(0, "Y"), _gold(1, "Y"), _gold(2, "N"), _gold(3, "N")]
    logs = [_log(0, "s", True), _log(1, "s", True), _log(2, "s", False), _log(3, "s", False)]
    cm, matched = confusion(gold, logs, "s")
    assert matched == 4
    m = metrics(cm)
    assert m["accuracy"] == 1.0
    assert m["f1"] == 1.0
    assert m["precision"] == 1.0
    assert m["recall"] == 1.0


def test_random_labels_around_half():
    # 2 TP, 2 FP, 2 FN, 2 TN → accuracy = 0.5.
    gold = [_gold(i, "Y") for i in range(4)] + [_gold(i + 4, "N") for i in range(4)]
    logs = [
        _log(0, "s", True), _log(1, "s", True), _log(2, "s", False), _log(3, "s", False),
        _log(4, "s", True), _log(5, "s", True), _log(6, "s", False), _log(7, "s", False),
    ]
    cm, matched = confusion(gold, logs, "s")
    assert matched == 8
    m = metrics(cm)
    assert m["accuracy"] == pytest.approx(0.5)
    assert cm == {"tp": 2, "fp": 2, "fn": 2, "tn": 2}


def test_wilson_ci_known_values():
    # Known hand-calc: Wilson 95% CI for k=18, n=20 (p=0.9) → ~[0.699, 0.972].
    lo, hi = wilson_ci(18, 20)
    assert lo == pytest.approx(0.699, abs=0.01)
    assert hi == pytest.approx(0.972, abs=0.01)
    # p=0.5, n=20 → ~[0.299, 0.701].
    lo, hi = wilson_ci(10, 20)
    assert lo == pytest.approx(0.299, abs=0.01)
    assert hi == pytest.approx(0.701, abs=0.01)
    # Degenerate n=0.
    assert wilson_ci(0, 0) == (0.0, 0.0)


def test_scenario_filter_skips_other_scenarios():
    """Log rows from a different scenario must not match."""
    gold = [_gold(0, "Y"), _gold(1, "N")]
    logs = [_log(0, "other", True), _log(1, "s", False)]
    cm, matched = confusion(gold, logs, "s")
    assert matched == 1
    assert cm == {"tp": 0, "fp": 0, "fn": 0, "tn": 1}
