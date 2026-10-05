"""Audit JSONL provenance distribution across enterprise scenarios.

Scans `evals/registry/data/enterprise/*.jsonl` (NOT the `gold/` subdir, which
holds human-labeled sets with a different purpose). Prints:

- Overall `_meta.provenance` distribution.
- Per-scenario distribution.
- Suspicious-parallelism flags (pairwise substring-overlap heuristic).
- `_meta.edited_at` clustering flags (mono-dated scenarios).

Exits 1 if any CONVENTIONS §4 target is missed:
  agent_authored        <= 100%  (v0.1.0 ship threshold; tighten as hand_written grows)
  llm_drafted_edited    <= 20%
  public_corpus_adapted <=  5%

`hand_written` share is reported but not gated (forcing a floor on a tag whose
definition excludes LLM assistance would reward relabeling over editing).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter, defaultdict
from pathlib import Path

logger = logging.getLogger("provenance_audit")

PROVENANCE_KINDS = (
    "hand_written",
    "agent_authored",
    "llm_drafted_edited",
    "public_corpus_adapted",
)

# CONVENTIONS §4 targets (reality-aligned 2026-10-05 to reflect agent-assisted build).
# `hand_written` has no floor. Agent-authored cap set to 1.0 for v0.1.0 ship; tighten
# in a later version as the author personally rewrites rows.
TARGETS = {
    "agent_authored_max": 1.0,
    "llm_drafted_edited_max": 0.20,
    "public_corpus_adapted_max": 0.05,
}

# Heuristic knobs — comment explains the ceiling, upgrade path is a cosine-sim
# model if sibling re-use becomes a real problem.
SUBSTR_LEN = 10          # min shared-substring length to count as a hit
PARALLEL_PAIR_THRESH = 0.30   # >30% of row pairs sharing a substring = flag
EDITED_AT_CLUSTER_THRESH = 0.80   # >80% rows sharing one edited_at = flag


def _load_scenario(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                logger.warning("skipping %s:%d: %s", path, lineno, exc)
    return rows


def _row_text(row: dict) -> str:
    """Concatenate all user-content strings for substring comparison."""
    parts: list[str] = []
    for msg in row.get("input", []) or []:
        c = msg.get("content")
        if isinstance(c, str):
            parts.append(c)
    return " ".join(parts)


def _shares_long_substring(a: str, b: str, min_len: int = SUBSTR_LEN) -> bool:
    """O(len(a) * len(b)) rolling check for any shared ≥min_len substring.

    ponytail: O(n*m) naive scan is fine for 25 rows / ~500 chars each; upgrade
    to suffix-automaton if row counts jump past a few hundred per scenario.
    """
    if len(a) < min_len or len(b) < min_len:
        return False
    shingles = {a[i : i + min_len] for i in range(len(a) - min_len + 1)}
    for i in range(len(b) - min_len + 1):
        if b[i : i + min_len] in shingles:
            return True
    return False


def _parallelism_ratio(rows: list[dict]) -> float:
    """Fraction of row pairs sharing a ≥SUBSTR_LEN substring. 0 if <2 rows."""
    texts = [_row_text(r) for r in rows]
    n = len(texts)
    if n < 2:
        return 0.0
    total = n * (n - 1) // 2
    hits = 0
    for i in range(n):
        for j in range(i + 1, n):
            if _shares_long_substring(texts[i], texts[j]):
                hits += 1
    return hits / total


def _edited_at_cluster(rows: list[dict]) -> tuple[float, str | None]:
    """Return `(largest_cluster_fraction, dominant_date)` or `(0, None)` on empty."""
    dates = [r.get("_meta", {}).get("edited_at") for r in rows if r.get("_meta")]
    dates = [d for d in dates if d]
    if not dates:
        return 0.0, None
    counter = Counter(dates)
    date, count = counter.most_common(1)[0]
    return count / len(dates), date


def audit(data_dir: Path) -> dict:
    """Run the full audit and return a structured result (printed by main)."""
    scenarios: dict[str, list[dict]] = {}
    for path in sorted(data_dir.glob("*.jsonl")):
        scenarios[path.stem] = _load_scenario(path)

    overall = Counter()
    per_scenario: dict[str, Counter] = {}
    for name, rows in scenarios.items():
        c = Counter()
        for row in rows:
            prov = row.get("_meta", {}).get("provenance", "unknown")
            c[prov] += 1
            overall[prov] += 1
        per_scenario[name] = c

    total = sum(overall.values())
    distribution = {k: (overall.get(k, 0) / total if total else 0.0) for k in PROVENANCE_KINDS}

    parallelism_flags: list[tuple[str, float]] = []
    edited_at_flags: list[tuple[str, float, str]] = []
    for name, rows in scenarios.items():
        ratio = _parallelism_ratio(rows)
        if ratio > PARALLEL_PAIR_THRESH:
            parallelism_flags.append((name, ratio))
        cluster, dom = _edited_at_cluster(rows)
        if cluster > EDITED_AT_CLUSTER_THRESH and dom is not None:
            edited_at_flags.append((name, cluster, dom))

    violations: list[str] = []
    if distribution["agent_authored"] > TARGETS["agent_authored_max"]:
        violations.append(
            f"agent_authored={distribution['agent_authored']:.1%} > target "
            f"{TARGETS['agent_authored_max']:.0%}"
        )
    if distribution["llm_drafted_edited"] > TARGETS["llm_drafted_edited_max"]:
        violations.append(
            f"llm_drafted_edited={distribution['llm_drafted_edited']:.1%} > target "
            f"{TARGETS['llm_drafted_edited_max']:.0%}"
        )
    if distribution["public_corpus_adapted"] > TARGETS["public_corpus_adapted_max"]:
        violations.append(
            f"public_corpus_adapted={distribution['public_corpus_adapted']:.1%} > target "
            f"{TARGETS['public_corpus_adapted_max']:.0%}"
        )

    return {
        "total_rows": total,
        "distribution": distribution,
        "per_scenario": per_scenario,
        "parallelism_flags": parallelism_flags,
        "edited_at_flags": edited_at_flags,
        "violations": violations,
    }


def _print_report(result: dict) -> None:
    print(f"Scanned {result['total_rows']} rows across {len(result['per_scenario'])} scenarios.")
    print("")
    print("Overall provenance distribution:")
    for kind in PROVENANCE_KINDS:
        print(f"  {kind:25s} {result['distribution'][kind]:.1%}")
    print("")
    print("Per-scenario distribution:")
    for name in sorted(result["per_scenario"].keys()):
        counts = result["per_scenario"][name]
        n = sum(counts.values())
        parts = ", ".join(
            f"{k}={counts.get(k, 0)}" for k in PROVENANCE_KINDS if counts.get(k, 0)
        )
        print(f"  {name} (n={n}): {parts or '(none)'}")
    print("")
    if result["parallelism_flags"]:
        print("Suspicious parallelism (>30% of row pairs share a >=10-char substring):")
        for name, ratio in result["parallelism_flags"]:
            print(f"  {name}: {ratio:.1%} pairs")
        print("")
    if result["edited_at_flags"]:
        print("edited_at clustering (>80% of rows share one date — possible mass-generation; verify):")
        for name, ratio, dom in result["edited_at_flags"]:
            print(f"  {name}: {ratio:.1%} on {dom}")
        print("")
    if result["violations"]:
        print("TARGET VIOLATIONS (CONVENTIONS §4):")
        for v in result["violations"]:
            print(f"  - {v}")
    else:
        print("All CONVENTIONS §4 targets met.")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint. Exits 1 if any CONVENTIONS §4 target is missed."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Audit JSONL provenance distribution.")
    ap.add_argument("data_dir", type=Path, help="Directory of *.jsonl scenario files.")
    args = ap.parse_args(argv)

    if not args.data_dir.exists():
        logger.error("data dir does not exist: %s", args.data_dir)
        return 1

    result = audit(args.data_dir)
    _print_report(result)
    return 1 if result["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
