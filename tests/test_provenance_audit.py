"""Tests for scripts/provenance_audit.py."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.provenance_audit import audit, main


def _row(provenance: str, text: str, edited_at: str = "2026-10-07") -> dict:
    return {
        "input": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": text},
        ],
        "ideal": "x",
        "_meta": {"provenance": provenance, "edited_at": edited_at},
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in rows))


# Varied one-liners so parallelism heuristic doesn't trip on shared boilerplate.
_VARIED = [
    "quarterly budget review needed",
    "schedule the maintenance window tonight",
    "escalate critical incident to on-call",
    "renew expiring certificate next week",
    "approve the pending merger request",
    "deploy hotfix to staging environment",
    "audit the compliance log monthly",
    "rotate database credentials quarterly",
    "throttle the webhook queue aggressively",
    "archive legacy records before migration",
    "triage inbound security reports",
    "charter a brand new workstream",
    "disable orphan feature flags",
    "patch outdated dependencies",
    "run the chaos drill now",
    "pilot a redesigned onboarding flow",
    "sunset the deprecated endpoint",
    "benchmark cold-start latency",
    "profile memory on the search tier",
    "defragment index shards weekly",
]


def test_clean_distribution_passes(tmp_path: Path):
    """80% agent, 15% llm-edited, 5% public → all gated targets met → exit 0."""
    rows = (
        [_row("agent_authored", _VARIED[i]) for i in range(16)]
        + [_row("llm_drafted_edited", _VARIED[16 + i]) for i in range(3)]
        + [_row("public_corpus_adapted", _VARIED[19])]
    )
    _write_jsonl(tmp_path / "a.jsonl", rows)
    result = audit(tmp_path)
    assert result["violations"] == []
    assert main([str(tmp_path)]) == 0


def test_llm_drafted_above_cap_fails(tmp_path: Path):
    """50% llm_drafted_edited → above 20% cap → exit 1."""
    rows = [_row("llm_drafted_edited", _VARIED[i]) for i in range(10)] + [
        _row("agent_authored", _VARIED[10 + i]) for i in range(10)
    ]
    _write_jsonl(tmp_path / "a.jsonl", rows)
    result = audit(tmp_path)
    assert any("llm_drafted_edited" in v for v in result["violations"])
    assert main([str(tmp_path)]) == 1


def test_parallelism_flag_fires(tmp_path: Path):
    """Crafted rows sharing a long substring → flag."""
    shared = "please process this urgent customer request immediately"
    rows = [
        _row("hand_written", f"{shared} id={i}") for i in range(10)
    ]
    _write_jsonl(tmp_path / "parallel.jsonl", rows)
    result = audit(tmp_path)
    assert any(name == "parallel" for name, _ in result["parallelism_flags"])


def test_edited_at_cluster_flag_fires(tmp_path: Path):
    """>80% rows share one edited_at → flag."""
    # Varied vocabulary per row so parallelism flag is irrelevant to this test.
    varied = [
        "quarterly budget review",
        "schedule the maintenance window",
        "escalate critical incident",
        "renew expiring certificate",
        "approve the pending merger",
        "deploy hotfix to staging",
        "audit the compliance log",
        "rotate database credentials",
        "throttle the webhook queue",
        "archive legacy records",
    ]
    rows = [_row("hand_written", v, "2026-10-07") for v in varied]
    # One row with a different date to prove it's a ratio, not an equality check.
    rows[0]["_meta"]["edited_at"] = "2026-01-01"
    _write_jsonl(tmp_path / "mono.jsonl", rows)
    result = audit(tmp_path)
    assert any(name == "mono" for name, _, _ in result["edited_at_flags"])
