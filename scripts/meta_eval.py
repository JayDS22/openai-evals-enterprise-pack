"""Grader meta-eval: compare grader labels to human labels on a gold set.

Reads a gold JSONL (with `human_label`) and a log JSONL (with `pass`), joins
rows by `row_index` (chosen over input-hash: the runner is in-repo and already
writes `row_index`; hashing lossy `input` arrays risks mismatches on invisible
whitespace), reports:

  - Confusion matrix
  - Accuracy with Wilson 95% CI
  - Precision / recall / F1
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from pathlib import Path

logger = logging.getLogger("meta_eval")


def _load_jsonl(path: Path) -> list[dict]:
    out: list[dict] = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                logger.warning("skipping %s:%d: %s", path, lineno, exc)
    return out


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion. Returns (lo, hi) in [0, 1].

    Chosen over normal-approx (which underflows at the extremes with N=20).
    """
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    halfwidth = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return max(0.0, center - halfwidth), min(1.0, center + halfwidth)


def confusion(
    gold: list[dict], logs: list[dict], scenario: str
) -> tuple[dict[str, int], int]:
    """Join gold rows to log rows by `row_index`, return `(cm, matched_count)`.

    `cm` keys: tp/fp/fn/tn with Y treated as the positive class.
    """
    logs_by_idx = {
        r["row_index"]: r
        for r in logs
        if r.get("scenario") == scenario and "row_index" in r
    }
    cm = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    matched = 0
    for g in gold:
        idx = g.get("row_index")
        if idx is None or idx not in logs_by_idx:
            continue
        human = g.get("human_label")
        grader_pass = bool(logs_by_idx[idx].get("pass"))
        # Grader label: pass=True ⇒ "Y", pass=False ⇒ "N".
        grader = "Y" if grader_pass else "N"
        if human == "Y" and grader == "Y":
            cm["tp"] += 1
        elif human == "N" and grader == "Y":
            cm["fp"] += 1
        elif human == "Y" and grader == "N":
            cm["fn"] += 1
        elif human == "N" and grader == "N":
            cm["tn"] += 1
        else:
            continue  # unknown human_label; skip
        matched += 1
    return cm, matched


def metrics(cm: dict[str, int]) -> dict[str, float]:
    """Accuracy / precision / recall / F1 from a confusion-matrix dict."""
    tp, fp, fn, tn = cm["tp"], cm["fp"], cm["fn"], cm["tn"]
    n = tp + fp + fn + tn
    acc = (tp + tn) / n if n else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"accuracy": acc, "precision": prec, "recall": rec, "f1": f1, "n": n}


def _print_report(scenario: str, cm: dict[str, int], m: dict[str, float]) -> None:
    print(f"Grader meta-eval: scenario={scenario}")
    print(f"Matched rows: {int(m['n'])}")
    print("")
    print("Confusion matrix (grader vs human; Y = positive):")
    print(f"                human=Y   human=N")
    print(f"  grader=Y      {cm['tp']:>7d}   {cm['fp']:>7d}")
    print(f"  grader=N      {cm['fn']:>7d}   {cm['tn']:>7d}")
    print("")
    lo, hi = wilson_ci(cm["tp"] + cm["tn"], int(m["n"]))
    print(f"Accuracy:  {m['accuracy']:.3f}  (Wilson 95% CI: [{lo:.3f}, {hi:.3f}])")
    print(f"Precision: {m['precision']:.3f}")
    print(f"Recall:    {m['recall']:.3f}")
    print(f"F1:        {m['f1']:.3f}")
    print("")
    print("Note: N=20 gives a Wilson CI of roughly ±0.18. Treat small deltas with care.")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint. Returns 0 on success, 1 on structural error."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Compare grader to human on a gold set.")
    ap.add_argument("--gold", type=Path, required=True)
    ap.add_argument("--logs", type=Path, required=True)
    ap.add_argument("--scenario", required=True)
    args = ap.parse_args(argv)

    if not args.gold.exists() or not args.logs.exists():
        logger.error("gold or logs path missing")
        return 1

    gold = _load_jsonl(args.gold)
    logs = _load_jsonl(args.logs)
    cm, matched = confusion(gold, logs, args.scenario)
    if matched == 0:
        logger.error("no rows joined between gold and logs for scenario %s", args.scenario)
        return 1
    m = metrics(cm)
    _print_report(args.scenario, cm, m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
