"""Aggregate per-row eval logs into markdown + HTML scorecards.

Reads `<logs_dir>/*.jsonl` where each line follows CONVENTIONS §7. Infers model
name from filename stem. Groups by `(scenario, model)` and emits either:

- `--md`: the markdown table from CONVENTIONS §6, plus category totals and (if
  the previous `scorecard.md` is reachable via `git show HEAD~1:scorecard.md`)
  a delta section.
- `--html`: a single self-contained HTML file with sortable columns and
  spark-bar deltas. No external assets, no CDN, no frameworks.

Entry point: `python scripts/scorecard.py <logs_dir> --md|--html`.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import date
from html import escape
from pathlib import Path
from typing import Iterable

logger = logging.getLogger("scorecard")

# CONVENTIONS §7 required fields on each row.
REQUIRED_FIELDS = ("scenario", "model", "pass", "latency_ms", "cost_usd")


def _iter_rows(path: Path) -> Iterable[dict]:
    """Yield parsed JSON rows from a JSONL file; skip blank + bad lines with a warning."""
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                logger.warning("skipping %s:%d: %s", path, lineno, exc)


def _load_logs(logs_dir: Path) -> list[dict]:
    """Load every row from every `*.jsonl` in `logs_dir`. Enforce model-from-filename."""
    rows: list[dict] = []
    for path in sorted(logs_dir.glob("*.jsonl")):
        model_from_name = path.stem
        for row in _iter_rows(path):
            missing = [f for f in REQUIRED_FIELDS if f not in row]
            if missing:
                logger.warning("skipping row in %s: missing fields %s", path.name, missing)
                continue
            # Trust the row's model field but fall back to filename if absent/mismatched.
            if row.get("model") != model_from_name:
                row = {**row, "model": model_from_name}
            rows.append(row)
    return rows


def aggregate(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """Group rows by `(scenario, model)` and compute accuracy, p50 latency, mean cost.

    Returns:
        `{(scenario, model): {"accuracy": float, "p50_ms": float, "cost": float,
                              "n": int, "category": str, "grader": str}}`.
    """
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        buckets[(row["scenario"], row["model"])].append(row)

    out: dict[tuple[str, str], dict] = {}
    for key, group in buckets.items():
        passes = [1 if r["pass"] else 0 for r in group]
        latencies = [float(r["latency_ms"]) for r in group]
        costs = [float(r["cost_usd"]) for r in group]
        out[key] = {
            "accuracy": sum(passes) / len(passes),
            "p50_ms": statistics.median(latencies),
            "cost": sum(costs) / len(costs),
            "n": len(group),
            "category": group[0].get("category", ""),
            "grader": group[0].get("grader", ""),
        }
    return out


def _models_and_scenarios(agg: dict[tuple[str, str], dict]) -> tuple[list[str], list[str]]:
    """Return sorted model + scenario lists for stable column/row order."""
    models = sorted({m for _, m in agg.keys()})
    scenarios = sorted({s for s, _ in agg.keys()})
    return models, scenarios


def _fmt_cell(entry: dict | None) -> str:
    if entry is None:
        return "—"
    return f"{entry['accuracy']:.2f} ({entry['p50_ms']:.0f}ms / ${entry['cost']:.4f})"


def render_markdown(agg: dict[tuple[str, str], dict], prev_md: str | None = None) -> str:
    """Render the full scorecard markdown.

    `prev_md` is the raw previous `scorecard.md` content (from
    `git show HEAD~1:scorecard.md`), used only for the delta section. When None,
    the delta section is skipped.
    """
    models, scenarios = _models_and_scenarios(agg)
    out: list[str] = []
    out.append(f"# Enterprise Evals Scorecard — {date.today().isoformat()}")
    out.append("")

    # Main scenario table.
    header = ["Scenario", "Category", "Rows", "Grader", *models]
    out.append("| " + " | ".join(header) + " |")
    out.append("|" + "|".join(["---"] * len(header)) + "|")
    for scenario in scenarios:
        # Find any entry to pull category/grader/rows from.
        meta_entry = next(
            (agg[(scenario, m)] for m in models if (scenario, m) in agg), None
        )
        if meta_entry is None:
            continue
        row = [
            scenario,
            meta_entry["category"] or "—",
            str(meta_entry["n"]),
            meta_entry["grader"] or "—",
        ]
        for m in models:
            row.append(_fmt_cell(agg.get((scenario, m))))
        out.append("| " + " | ".join(row) + " |")
    out.append("")

    # Category totals.
    out.append("## Category totals")
    out.append("")
    cat_header = ["Category", *models]
    out.append("| " + " | ".join(cat_header) + " |")
    out.append("|" + "|".join(["---"] * len(cat_header)) + "|")
    cat_totals = _category_totals(agg)
    for cat in sorted(cat_totals.keys()):
        row = [cat]
        for m in models:
            acc = cat_totals[cat].get(m)
            row.append(f"{acc:.2f}" if acc is not None else "—")
        out.append("| " + " | ".join(row) + " |")
    out.append("")

    # Deltas.
    if prev_md is not None:
        deltas = _compute_deltas(agg, prev_md)
        if deltas:
            out.append("## Deltas vs previous run")
            out.append("")
            out.append("| Scenario | Model | Δ accuracy |")
            out.append("|---|---|---|")
            for scenario, model, delta in deltas:
                sign = "+" if delta >= 0 else ""
                out.append(f"| {scenario} | {model} | {sign}{delta:+.2f} |".replace("++", "+"))
            out.append("")

    return "\n".join(out)


def _category_totals(agg: dict[tuple[str, str], dict]) -> dict[str, dict[str, float]]:
    """Mean accuracy per (category, model)."""
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for (_scenario, model), entry in agg.items():
        cat = entry["category"] or "uncategorized"
        buckets[(cat, model)].append(entry["accuracy"])
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for (cat, model), accs in buckets.items():
        out[cat][model] = sum(accs) / len(accs)
    return out


def _parse_prev_cells(prev_md: str) -> dict[tuple[str, str], float]:
    """Pull `(scenario, model) → accuracy` from a previous `scorecard.md`.

    Lenient parser: scans only the top table (before `## Category totals`),
    identifies model columns from the header, extracts the leading float in
    each cell. Returns empty dict on any structural mismatch — delta section is
    best-effort, not load-bearing.
    """
    out: dict[tuple[str, str], float] = {}
    top = prev_md.split("## Category totals", 1)[0]
    lines = [ln for ln in top.splitlines() if ln.startswith("|")]
    if len(lines) < 3:
        return out
    header_cells = [c.strip() for c in lines[0].strip("|").split("|")]
    # Columns 0..3 are Scenario/Category/Rows/Grader; rest are models.
    if len(header_cells) < 5:
        return out
    models = header_cells[4:]
    for line in lines[2:]:  # skip header + separator
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != len(header_cells):
            continue
        scenario = cells[0]
        for i, model in enumerate(models, start=4):
            cell = cells[i]
            # Cell format: "0.92 (120ms / $0.0003)" or "—".
            token = cell.split(" ", 1)[0]
            try:
                out[(scenario, model)] = float(token)
            except ValueError:
                continue
    return out


def _compute_deltas(
    agg: dict[tuple[str, str], dict], prev_md: str
) -> list[tuple[str, str, float]]:
    """Return a list of `(scenario, model, delta_accuracy)` where previous exists."""
    prev = _parse_prev_cells(prev_md)
    deltas: list[tuple[str, str, float]] = []
    for (scenario, model), entry in agg.items():
        if (scenario, model) in prev:
            deltas.append((scenario, model, entry["accuracy"] - prev[(scenario, model)]))
    return sorted(deltas, key=lambda t: (t[0], t[1]))


def _read_previous_scorecard() -> str | None:
    """Shell out to `git show HEAD~1:scorecard.md`. Return None on any failure."""
    try:
        result = subprocess.run(
            ["git", "show", "HEAD~1:scorecard.md"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


# ---------- HTML ----------

_HTML_CSS = """
body { font: 14px/1.5 -apple-system, system-ui, sans-serif; margin: 24px; color: #222; }
h1 { font-size: 22px; margin-bottom: 4px; }
h2 { font-size: 16px; margin-top: 28px; }
table { border-collapse: collapse; margin-top: 8px; }
th, td { border: 1px solid #ddd; padding: 6px 10px; text-align: left; }
th { background: #f6f6f6; cursor: pointer; user-select: none; }
th.sorted-asc::after { content: " \\25B2"; }
th.sorted-desc::after { content: " \\25BC"; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.spark { display: inline-block; height: 10px; background: #999; vertical-align: middle; margin-right: 6px; }
.spark.pos { background: #2a7a2a; }
.spark.neg { background: #a33; }
.delta-pos { color: #2a7a2a; }
.delta-neg { color: #a33; }
"""

_HTML_JS = """
// Click a header to sort by that column; click again to flip direction.
document.querySelectorAll('table.sortable').forEach(function (table) {
  var ths = table.querySelectorAll('thead th');
  ths.forEach(function (th, idx) {
    th.addEventListener('click', function () {
      var tbody = table.querySelector('tbody');
      var rows = Array.prototype.slice.call(tbody.querySelectorAll('tr'));
      var asc = !th.classList.contains('sorted-asc');
      ths.forEach(function (o) { o.classList.remove('sorted-asc', 'sorted-desc'); });
      th.classList.add(asc ? 'sorted-asc' : 'sorted-desc');
      rows.sort(function (a, b) {
        var av = a.children[idx].getAttribute('data-sort') || a.children[idx].textContent;
        var bv = b.children[idx].getAttribute('data-sort') || b.children[idx].textContent;
        var an = parseFloat(av); var bn = parseFloat(bv);
        if (!isNaN(an) && !isNaN(bn)) { return asc ? an - bn : bn - an; }
        return asc ? av.localeCompare(bv) : bv.localeCompare(av);
      });
      rows.forEach(function (r) { tbody.appendChild(r); });
    });
  });
});
"""


def render_html(agg: dict[tuple[str, str], dict], prev_md: str | None = None) -> str:
    """Render a single self-contained HTML scorecard with sortable columns."""
    models, scenarios = _models_and_scenarios(agg)
    parts: list[str] = []
    parts.append("<!doctype html>")
    parts.append('<html lang="en"><head><meta charset="utf-8">')
    parts.append(f"<title>Enterprise Evals Scorecard — {date.today().isoformat()}</title>")
    parts.append(f"<style>{_HTML_CSS}</style></head><body>")
    parts.append(f"<h1>Enterprise Evals Scorecard — {date.today().isoformat()}</h1>")

    # Main table.
    parts.append('<table class="sortable"><thead><tr>')
    for h in ["Scenario", "Category", "Rows", "Grader", *models]:
        parts.append(f"<th>{escape(h)}</th>")
    parts.append("</tr></thead><tbody>")
    for scenario in scenarios:
        meta = next((agg[(scenario, m)] for m in models if (scenario, m) in agg), None)
        if meta is None:
            continue
        parts.append("<tr>")
        parts.append(f"<td>{escape(scenario)}</td>")
        parts.append(f"<td>{escape(meta['category'] or '—')}</td>")
        parts.append(f'<td class="num" data-sort="{meta["n"]}">{meta["n"]}</td>')
        parts.append(f"<td>{escape(meta['grader'] or '—')}</td>")
        for m in models:
            e = agg.get((scenario, m))
            if e is None:
                parts.append('<td class="num">—</td>')
            else:
                cell = f"{e['accuracy']:.2f} ({e['p50_ms']:.0f}ms / ${e['cost']:.4f})"
                parts.append(
                    f'<td class="num" data-sort="{e["accuracy"]:.4f}">{escape(cell)}</td>'
                )
        parts.append("</tr>")
    parts.append("</tbody></table>")

    # Category totals.
    parts.append("<h2>Category totals</h2>")
    parts.append('<table class="sortable"><thead><tr>')
    for h in ["Category", *models]:
        parts.append(f"<th>{escape(h)}</th>")
    parts.append("</tr></thead><tbody>")
    cat_totals = _category_totals(agg)
    for cat in sorted(cat_totals.keys()):
        parts.append("<tr>")
        parts.append(f"<td>{escape(cat)}</td>")
        for m in models:
            acc = cat_totals[cat].get(m)
            if acc is None:
                parts.append('<td class="num">—</td>')
            else:
                parts.append(f'<td class="num" data-sort="{acc:.4f}">{acc:.2f}</td>')
        parts.append("</tr>")
    parts.append("</tbody></table>")

    # Deltas with spark bars.
    if prev_md is not None:
        deltas = _compute_deltas(agg, prev_md)
        if deltas:
            parts.append("<h2>Deltas vs previous run</h2>")
            parts.append('<table class="sortable"><thead><tr>')
            for h in ["Scenario", "Model", "Δ accuracy", ""]:
                parts.append(f"<th>{escape(h)}</th>")
            parts.append("</tr></thead><tbody>")
            for scenario, model, delta in deltas:
                klass = "delta-pos" if delta >= 0 else "delta-neg"
                sparkklass = "spark pos" if delta >= 0 else "spark neg"
                width_pct = min(abs(delta) * 100, 100)
                parts.append("<tr>")
                parts.append(f"<td>{escape(scenario)}</td>")
                parts.append(f"<td>{escape(model)}</td>")
                parts.append(
                    f'<td class="num {klass}" data-sort="{delta:.4f}">{delta:+.2f}</td>'
                )
                parts.append(
                    f'<td><span class="{sparkklass}" style="width:{width_pct:.1f}%"></span></td>'
                )
                parts.append("</tr>")
            parts.append("</tbody></table>")

    parts.append(f"<script>{_HTML_JS}</script></body></html>")
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint. Returns a process exit code."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Aggregate eval logs into a scorecard.")
    ap.add_argument("logs_dir", type=Path, help="Directory of *.jsonl log files.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--md", action="store_true", help="Emit markdown.")
    group.add_argument("--html", action="store_true", help="Emit HTML.")
    args = ap.parse_args(argv)

    if not args.logs_dir.exists():
        logger.error("logs dir does not exist: %s", args.logs_dir)
        return 1

    rows = _load_logs(args.logs_dir)
    if not rows:
        # Graceful: emit an empty-ish scorecard and exit 0.
        logger.warning("no log rows found in %s", args.logs_dir)
    agg = aggregate(rows)
    prev_md = _read_previous_scorecard()

    if args.md:
        sys.stdout.write(render_markdown(agg, prev_md))
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render_html(agg, prev_md))
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
