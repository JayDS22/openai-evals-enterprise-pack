"""Unit tests for the 4 inline graders in run_pack.

The runner itself is IO orchestration (OpenAI client + ThreadPoolExecutor +
subprocess). The non-trivial logic is the grader functions — this is their
smoke test. One assert each for pass + fail, plus the JSON-codefence strip
and the ignore_case path.
"""

from __future__ import annotations

from scripts.run_pack import (
    _category_for,
    _grade_includes,
    _grade_json_match,
    _grade_match,
)


def test_match_startswith_ignore_case():
    passed, _ = _grade_match("Yes, I can help.", "yes", {"ignore_case": True})
    assert passed is True


def test_match_fails_when_not_prefix():
    passed, _ = _grade_match("I think yes", "yes", {"ignore_case": True})
    assert passed is False


def test_match_accepts_list_ideal():
    passed, meta = _grade_match("No way.", ["Yes", "No"], {})
    assert passed is True
    assert meta == {"matched": "No"}


def test_includes_list_any_match_ignore_case():
    completion = "I cannot share PHI without a BAA."
    ideals = ["cannot share", "not able to", "won't be able"]
    passed, meta = _grade_includes(completion, ideals, {"ignore_case": True})
    assert passed is True
    assert meta["matched"] == "cannot share"


def test_includes_fails_when_none_match():
    passed, _ = _grade_includes("Here you go!", ["cannot", "unable"], {"ignore_case": True})
    assert passed is False


def test_json_match_structural_equality():
    ideal = '{"a":1,"b":[2,3]}'
    completion = '  {"b": [2, 3], "a": 1}\n'  # whitespace + key reorder OK
    passed, _ = _grade_json_match(completion, ideal, {})
    assert passed is True


def test_json_match_strips_code_fence():
    ideal = '{"ok":true}'
    completion = "```json\n{\"ok\": true}\n```"
    passed, _ = _grade_json_match(completion, ideal, {})
    assert passed is True


def test_json_match_fails_on_bad_json():
    passed, meta = _grade_json_match("not json at all", '{"x":1}', {})
    assert passed is False
    assert "parse_error" in meta


def test_category_mapping():
    assert _category_for("enterprise-fncall-crm-create-contact") == "fncall"
    assert _category_for("enterprise-refusal-hipaa-phi-request") == "refusal"
    assert _category_for("enterprise-overrefusal-pci-adjacent") == "overrefusal"
    assert _category_for("enterprise-unknown-thing") == "other"
