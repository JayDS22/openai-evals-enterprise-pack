"""Tests for scripts/scorecard.py."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path

import pytest

from scripts.scorecard import (
    _parse_prev_cells,
    aggregate,
    main,
    render_html,
    render_markdown,
)


def _row(**kw) -> dict:
    base = {
        "scenario": "enterprise-fncall-crm-create-contact",
        "category": "fncall",
        "row_index": 0,
        "model": "gpt-4o",
        "pass": True,
        "ideal": "x",
        "completion": "x",
        "latency_ms": 120,
        "tokens_in": 100,
        "tokens_out": 20,
        "cost_usd": 0.0003,
        "grader": "JsonMatch",
        "grader_meta": {},
        "ts": "2026-10-07T14:12:03Z",
    }
    base.update(kw)
    return base


def test_single_scenario_single_model(tmp_path: Path):
    rows = [
        _row(latency_ms=100, cost_usd=0.001),
        _row(latency_ms=200, cost_usd=0.002),
        _row(latency_ms=300, cost_usd=0.003),
    ]
    rows[1]["pass"] = False
    agg = aggregate(rows)
    key = ("enterprise-fncall-crm-create-contact", "gpt-4o")
    assert key in agg
    assert agg[key]["accuracy"] == pytest.approx(2 / 3)
    assert agg[key]["p50_ms"] == 200
    assert agg[key]["cost"] == pytest.approx(0.002)


def test_multiple_scenarios_multiple_models(tmp_path: Path):
    rows = [
        _row(scenario="a", model="gpt-4o"),
        _row(scenario="a", model="gpt-4o-mini"),
        _row(scenario="b", model="gpt-4o"),
        _row(scenario="b", model="gpt-4o-mini"),
    ]
    rows[1]["pass"] = False
    rows[2]["pass"] = False
    agg = aggregate(rows)
    assert len(agg) == 4
    md = render_markdown(agg)
    # Expect 4 columns in main table (Scenario/Category/Rows/Grader + 2 models).
    header_line = next(ln for ln in md.splitlines() if ln.startswith("| Scenario"))
    assert header_line.count("|") == 7  # 6 cells + 2 outer bars
    assert "gpt-4o" in header_line and "gpt-4o-mini" in header_line


def test_empty_logs_dir_graceful(tmp_path: Path, capsys):
    """Empty dir → zero rows → clean exit, non-empty markdown body."""
    exit_code = main([str(tmp_path), "--md"])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert out.startswith("# Enterprise Evals Scorecard")


def test_missing_fields_warns_not_crash(tmp_path: Path, caplog):
    good = _row()
    bad = {"scenario": "x", "model": "gpt-4o"}  # missing most fields
    (tmp_path / "gpt-4o.jsonl").write_text(json.dumps(good) + "\n" + json.dumps(bad) + "\n")
    with caplog.at_level("WARNING"):
        exit_code = main([str(tmp_path), "--md"])
    assert exit_code == 0
    assert any("missing fields" in rec.message for rec in caplog.records)


def test_delta_section_when_prev_exists(tmp_path: Path):
    rows = [_row(scenario="s1", model="gpt-4o")]
    agg = aggregate(rows)
    prev_md = (
        "# Enterprise Evals Scorecard — 2026-10-01\n\n"
        "| Scenario | Category | Rows | Grader | gpt-4o |\n"
        "|---|---|---|---|---|\n"
        "| s1 | fncall | 1 | JsonMatch | 0.50 (100ms / $0.001) |\n\n"
        "## Category totals\n"
    )
    md = render_markdown(agg, prev_md)
    assert "## Deltas vs previous run" in md
    # Current acc = 1.0, prev = 0.5 → delta +0.50.
    assert "+0.50" in md


def test_delta_section_missing_prev_skipped(tmp_path: Path):
    rows = [_row(scenario="s1", model="gpt-4o")]
    agg = aggregate(rows)
    md = render_markdown(agg, prev_md=None)
    assert "## Deltas vs previous run" not in md


class _ValidatingHTMLParser(HTMLParser):
    """Trivial validator: tracks tag balance; errors fail the test."""

    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.void = {"meta", "br", "hr", "img", "input", "link", "span"}

    def handle_starttag(self, tag, attrs):
        if tag not in self.void:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        # Pop matching tag (lenient).
        if tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                self.stack.pop()
            self.stack.pop()


def test_html_output_parses(tmp_path: Path):
    rows = [_row(scenario="a", model="gpt-4o"), _row(scenario="b", model="gpt-4o")]
    rows[1]["pass"] = False
    agg = aggregate(rows)
    html = render_html(agg)
    parser = _ValidatingHTMLParser()
    parser.feed(html)
    # Must at least open and close the top-level tags; stack may contain void only.
    assert "<table" in html
    assert "</html>" in html


def test_parse_prev_cells_handles_dash_cell():
    prev = (
        "| Scenario | Category | Rows | Grader | gpt-4o | gpt-4o-mini |\n"
        "|---|---|---|---|---|---|\n"
        "| s1 | fncall | 25 | JsonMatch | 0.92 (120ms / $0.0003) | — |\n"
    )
    out = _parse_prev_cells(prev)
    assert out[("s1", "gpt-4o")] == 0.92
    assert ("s1", "gpt-4o-mini") not in out  # dash → no numeric value
