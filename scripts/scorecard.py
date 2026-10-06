"""Aggregate per-row eval logs into markdown + HTML scorecards.

Reads `<logs_dir>/*.jsonl` where each line follows CONVENTIONS §7. Infers model
name from filename stem. Groups by `(scenario, model)` and emits either:

- `--md`: a header disclosure summarizing per-model row completeness, then the
  main scenario table (pass rate computed on *clean* rows only, with
  `n=clean/total` and a †-footnote for any scenario where rows errored),
  category totals, and (if the previous `scorecard.md` is reachable via
  `git show HEAD~1:scorecard.md` AND at least one scenario moved) a delta
  section with only the non-zero deltas.
- `--html`: a single self-contained HTML file with sortable columns and
  spark-bar deltas. No external assets, no CDN, no frameworks.

Entry point: `python scripts/scorecard.py <logs_dir> --md|--html`.

Credibility invariant: an errored row (`grader_meta.error` set) is never
collapsed into the pass-rate denominator. Errored rows are counted, surfaced in
the header + per-scenario footnotes, and excluded from pass-rate math and
latency/cost medians. A hostile reviewer who greps `credit_balance_exhausted`
in `logs/*.jsonl` must see those row counts reflected in the scorecard.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date
from html import escape
from pathlib import Path
from typing import Iterable

logger = logging.getLogger("scorecard")

# CONVENTIONS §7 required fields on each row — but we tolerate errored rows
# that pre-date the schema fix and only carry {scenario, model, pass, grader_meta.error}.
REQUIRED_FIELDS_CLEAN = ("scenario", "model", "pass", "latency_ms", "cost_usd")
REQUIRED_FIELDS_ERRORED = ("scenario", "model", "pass")


def _row_error(row: dict) -> str | None:
    """Return the error string if this row errored, else None."""
    meta = row.get("grader_meta") or {}
    err = meta.get("error")
    return err if err else None


def _classify_error(err: str) -> str:
    """Classify an error string into one of a few known buckets.

    Known buckets: `credit_balance_exhausted`, `rate_limit_exceeded`, `other`.
    """
    if "credit_balance_exhausted" in err:
        return "credit_balance_exhausted"
    if "rate_limit_exceeded" in err or "Rate limit" in err:
        return "rate_limit_exceeded"
    return "other"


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
    """Load every row from every `*.jsonl` in `logs_dir`. Enforce model-from-filename.

    Errored rows (grader_meta.error set) are accepted with the lighter
    REQUIRED_FIELDS_ERRORED schema — latency/cost may be missing from early
    pii_leak_run writes. Clean rows must have the full schema.
    """
    rows: list[dict] = []
    for path in sorted(logs_dir.glob("*.jsonl")):
        model_from_name = path.stem
        for row in _iter_rows(path):
            errored = _row_error(row) is not None
            required = REQUIRED_FIELDS_ERRORED if errored else REQUIRED_FIELDS_CLEAN
            missing = [f for f in required if f not in row]
            if missing:
                logger.warning("skipping row in %s: missing fields %s", path.name, missing)
                continue
            if row.get("model") != model_from_name:
                row = {**row, "model": model_from_name}
            rows.append(row)
    return rows


def aggregate(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """Group rows by `(scenario, model)` and compute honest row counts.

    Pass rate is `passed / rows_clean` (NOT `passed / rows_total`). Latency and
    cost medians are over clean rows only — errored rows have no real latency
    or cost signal.

    Returns:
        `{(scenario, model): {"pass_rate_clean": float, "p50_ms": float,
                              "cost": float, "rows_total": int,
                              "rows_clean": int, "rows_errored": int,
                              "err_types": Counter, "category": str,
                              "grader": str}}`.
    """
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        buckets[(row["scenario"], row["model"])].append(row)

    out: dict[tuple[str, str], dict] = {}
    for key, group in buckets.items():
        clean = [r for r in group if _row_error(r) is None]
        errored = [r for r in group if _row_error(r) is not None]
        err_types: Counter[str] = Counter(_classify_error(_row_error(r)) for r in errored)
        rows_total = len(group)
        rows_clean = len(clean)
        rows_errored = len(errored)
        if rows_clean > 0:
            passes = sum(1 for r in clean if r["pass"])
            pass_rate_clean = passes / rows_clean
            p50 = statistics.median(float(r["latency_ms"]) for r in clean)
            cost = sum(float(r["cost_usd"]) for r in clean) / rows_clean
        else:
            # ponytail: all-errored cell. No clean signal. Render as "—" with footnote.
            pass_rate_clean = float("nan")
            p50 = float("nan")
            cost = float("nan")
        out[key] = {
            "pass_rate_clean": pass_rate_clean,
            "p50_ms": p50,
            "cost": cost,
            "rows_total": rows_total,
            "rows_clean": rows_clean,
            "rows_errored": rows_errored,
            "err_types": err_types,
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
    if entry["rows_clean"] == 0:
        return f"—† [n=0/{entry['rows_total']}]"
    mark = "†" if entry["rows_errored"] > 0 else ""
    return (
        f"{entry['pass_rate_clean']:.2f}{mark}"
        f" ({entry['p50_ms']:.0f}ms / ${entry['cost']:.4f})"
        f" [n={entry['rows_clean']}/{entry['rows_total']}]"
    )


def _per_model_errors(agg: dict[tuple[str, str], dict]) -> dict[str, dict]:
    """Collapse (scenario, model) error counts to per-model totals."""
    totals: dict[str, dict] = defaultdict(
        lambda: {"total": 0, "clean": 0, "errored": 0, "types": Counter()}
    )
    for (_scenario, model), entry in agg.items():
        totals[model]["total"] += entry["rows_total"]
        totals[model]["clean"] += entry["rows_clean"]
        totals[model]["errored"] += entry["rows_errored"]
        totals[model]["types"].update(entry["err_types"])
    return totals


def _render_header_disclosure(agg: dict[tuple[str, str], dict]) -> list[str]:
    """Build the run-completeness header block from real log counts."""
    per_model = _per_model_errors(agg)
    lines: list[str] = []
    parts: list[str] = []
    for model in sorted(per_model.keys()):
        info = per_model[model]
        if info["errored"] == 0:
            parts.append(f"{model}: {info['clean']}/{info['total']} rows OK")
        else:
            types = ", ".join(f"{n} {t}" for t, n in sorted(info["types"].items()))
            parts.append(
                f"{model}: {info['clean']}/{info['total']} "
                f"({info['errored']} errored on {types})"
            )
    lines.append(
        "> **Run completeness.** " + ". ".join(parts) + ". "
        "Pass rates in the table are **computed on clean rows only**; the "
        "`n` suffix shows `clean/total`. Scenarios with errored rows carry a † "
        "and are footnoted below."
    )
    lines.append(">")
    lines.append(
        "> **Grader fixes applied at write-time.** `_normalize_quotes` collapses "
        "U+2019 to U+0027 before substring match on the `includes` grader; the "
        "refusal ideals list broadened to 14 canonical GPT refusal openers. "
        "o-series (o4-mini) uses `max_completion_tokens` instead of `max_tokens`."
    )
    lines.append("")
    return lines


def _render_scenario_footnotes(agg: dict[tuple[str, str], dict]) -> list[str]:
    """One footnote line per (scenario, model) that errored, grouped by scenario."""
    _models, scenarios = _models_and_scenarios(agg)
    lines: list[str] = []
    had_any = False
    for scenario in scenarios:
        notes: list[str] = []
        for (s, m), entry in sorted(agg.items()):
            if s != scenario or entry["rows_errored"] == 0:
                continue
            types = ", ".join(f"{n} {t}" for t, n in sorted(entry["err_types"].items()))
            notes.append(f"{m}: {entry['rows_errored']}/{entry['rows_total']} errored ({types})")
        if notes:
            if not had_any:
                lines.append("### † Errored-row footnotes")
                lines.append("")
                had_any = True
            lines.append(f"- **{scenario}** — " + "; ".join(notes))
    if had_any:
        lines.append("")
    return lines


def render_markdown(agg: dict[tuple[str, str], dict], prev_md: str | None = None) -> str:
    """Render the full scorecard markdown.

    `prev_md` is the raw previous `scorecard.md` content (from
    `git show HEAD~1:scorecard.md`), used only for the delta section. When None
    or when no scenario moved, the delta section is skipped — rendering a wall
    of `+0.00` is worse signal than no column.
    """
    models, scenarios = _models_and_scenarios(agg)
    out: list[str] = []
    out.append(f"# Enterprise Evals Scorecard — {date.today().isoformat()}")
    out.append("")

    # Header disclosure — real per-model error counts.
    if agg:
        out.extend(_render_header_disclosure(agg))

    # Main scenario table.
    header = ["Scenario", "Category", "Rows", "Grader", *models]
    out.append("| " + " | ".join(header) + " |")
    out.append("|" + "|".join(["---"] * len(header)) + "|")
    for scenario in scenarios:
        meta_entry = next(
            (agg[(scenario, m)] for m in models if (scenario, m) in agg), None
        )
        if meta_entry is None:
            continue
        row = [
            scenario,
            meta_entry["category"] or "—",
            str(meta_entry["rows_total"]),
            meta_entry["grader"] or "—",
        ]
        for m in models:
            row.append(_fmt_cell(agg.get((scenario, m))))
        out.append("| " + " | ".join(row) + " |")
    out.append("")

    # Per-scenario errored-row footnotes.
    out.extend(_render_scenario_footnotes(agg))

    # Category totals (over clean pass rates).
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

    # Deltas vs previous run — only show non-zero movement.
    # ponytail: this is correct behavior — a wall of `+0.00` is worse than no
    # section. If prev scorecard is unreachable OR every delta is zero, skip.
    if prev_md is not None:
        deltas = [d for d in _compute_deltas(agg, prev_md) if abs(d[2]) >= 0.005]
        if deltas:
            out.append("## Deltas vs previous run")
            out.append("")
            out.append("_Showing only scenarios that moved by ≥ 0.01._")
            out.append("")
            out.append("| Scenario | Model | Δ accuracy |")
            out.append("|---|---|---|")
            for scenario, model, delta in deltas:
                out.append(f"| {scenario} | {model} | {delta:+.2f} |")
            out.append("")

    return "\n".join(out)


def _category_totals(agg: dict[tuple[str, str], dict]) -> dict[str, dict[str, float]]:
    """Mean clean-pass-rate per (category, model), skipping all-errored cells."""
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for (_scenario, model), entry in agg.items():
        if entry["rows_clean"] == 0:
            continue
        cat = entry["category"] or "uncategorized"
        buckets[(cat, model)].append(entry["pass_rate_clean"])
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for (cat, model), accs in buckets.items():
        out[cat][model] = sum(accs) / len(accs)
    return out


# Leading float at the start of a cell, tolerating optional `†` dagger.
_LEADING_FLOAT = re.compile(r"^([0-9]+\.[0-9]+)")


def _parse_prev_cells(prev_md: str) -> dict[tuple[str, str], float]:
    """Pull `(scenario, model) → pass_rate` from a previous `scorecard.md`.

    Lenient parser: scans only the top table (before `## Category totals`),
    identifies model columns from the header, extracts the leading float in
    each cell (tolerating a trailing `†`). Returns empty dict on structural
    mismatch — the delta section is best-effort, not load-bearing.
    """
    out: dict[tuple[str, str], float] = {}
    top = prev_md.split("## Category totals", 1)[0]
    lines = [ln for ln in top.splitlines() if ln.startswith("|")]
    if len(lines) < 3:
        return out
    header_cells = [c.strip() for c in lines[0].strip("|").split("|")]
    if len(header_cells) < 5:
        return out
    models = header_cells[4:]
    for line in lines[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != len(header_cells):
            continue
        scenario = cells[0]
        for i, model in enumerate(models, start=4):
            cell = cells[i]
            m = _LEADING_FLOAT.match(cell)
            if m:
                try:
                    out[(scenario, model)] = float(m.group(1))
                except ValueError:
                    continue
    return out


def _compute_deltas(
    agg: dict[tuple[str, str], dict], prev_md: str
) -> list[tuple[str, str, float]]:
    """Return `(scenario, model, delta_pass_rate)` where previous exists AND current is clean."""
    prev = _parse_prev_cells(prev_md)
    deltas: list[tuple[str, str, float]] = []
    for (scenario, model), entry in agg.items():
        if entry["rows_clean"] == 0:
            continue
        if (scenario, model) in prev:
            deltas.append((scenario, model, entry["pass_rate_clean"] - prev[(scenario, model)]))
    return sorted(deltas, key=lambda t: (t[0], t[1]))


def _read_previous_scorecard() -> str | None:
    """Shell out to `git show HEAD~1:scorecard.md`. Return None on any failure.

    HEAD~1 (not HEAD) is deliberate: `make score` writes `scorecard.md` and
    then the user commits. If we read HEAD, the next run would compare the new
    output against what was JUST written → every delta +0.00. HEAD~1 gives us
    the previous committed snapshot, which is what the delta row should
    actually show.
    """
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
h3 { font-size: 14px; margin-top: 20px; }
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
.disclosure { background: #fff8e5; border-left: 3px solid #c89b00; padding: 10px 14px; margin: 12px 0; }
.footnote { font-size: 13px; color: #555; }
"""

_HTML_JS = """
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


def _html_cell(entry: dict | None) -> str:
    if entry is None:
        return '<td class="num">—</td>'
    if entry["rows_clean"] == 0:
        return (
            f'<td class="num" data-sort="-1">—† '
            f'[n=0/{entry["rows_total"]}]</td>'
        )
    mark = "†" if entry["rows_errored"] > 0 else ""
    cell = (
        f"{entry['pass_rate_clean']:.2f}{mark}"
        f" ({entry['p50_ms']:.0f}ms / ${entry['cost']:.4f})"
        f" [n={entry['rows_clean']}/{entry['rows_total']}]"
    )
    return f'<td class="num" data-sort="{entry["pass_rate_clean"]:.4f}">{escape(cell)}</td>'


def render_html(agg: dict[tuple[str, str], dict], prev_md: str | None = None) -> str:
    """Render a single self-contained HTML scorecard with sortable columns."""
    models, scenarios = _models_and_scenarios(agg)
    parts: list[str] = []
    parts.append("<!doctype html>")
    parts.append('<html lang="en"><head><meta charset="utf-8">')
    parts.append(f"<title>Enterprise Evals Scorecard — {date.today().isoformat()}</title>")
    parts.append(f"<style>{_HTML_CSS}</style></head><body>")
    parts.append(f"<h1>Enterprise Evals Scorecard — {date.today().isoformat()}</h1>")

    # Header disclosure.
    if agg:
        per_model = _per_model_errors(agg)
        disclosure_parts: list[str] = []
        for model in sorted(per_model.keys()):
            info = per_model[model]
            if info["errored"] == 0:
                disclosure_parts.append(f"<b>{escape(model)}</b>: {info['clean']}/{info['total']} rows OK")
            else:
                types = ", ".join(f"{n} {t}" for t, n in sorted(info["types"].items()))
                disclosure_parts.append(
                    f"<b>{escape(model)}</b>: {info['clean']}/{info['total']} "
                    f"({info['errored']} errored on {escape(types)})"
                )
        parts.append('<div class="disclosure"><b>Run completeness.</b> ')
        parts.append(". ".join(disclosure_parts))
        parts.append(
            ". Pass rates are computed on clean rows only; cells show "
            "<code>clean/total</code>. Scenarios with errored rows carry a †."
        )
        parts.append("</div>")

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
        parts.append(f'<td class="num" data-sort="{meta["rows_total"]}">{meta["rows_total"]}</td>')
        parts.append(f"<td>{escape(meta['grader'] or '—')}</td>")
        for m in models:
            parts.append(_html_cell(agg.get((scenario, m))))
        parts.append("</tr>")
    parts.append("</tbody></table>")

    # Errored-row footnotes.
    footnote_rows: list[str] = []
    for scenario in scenarios:
        notes: list[str] = []
        for (s, m), entry in sorted(agg.items()):
            if s != scenario or entry["rows_errored"] == 0:
                continue
            types = ", ".join(f"{n} {t}" for t, n in sorted(entry["err_types"].items()))
            notes.append(f"{m}: {entry['rows_errored']}/{entry['rows_total']} errored ({types})")
        if notes:
            footnote_rows.append(f"<li><b>{escape(scenario)}</b> — " + "; ".join(escape(n) for n in notes) + "</li>")
    if footnote_rows:
        parts.append('<h3>† Errored-row footnotes</h3>')
        parts.append('<ul class="footnote">')
        parts.extend(footnote_rows)
        parts.append('</ul>')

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

    # Deltas (only non-zero).
    if prev_md is not None:
        deltas = [d for d in _compute_deltas(agg, prev_md) if abs(d[2]) >= 0.005]
        if deltas:
            parts.append("<h2>Deltas vs previous run</h2>")
            parts.append("<p><i>Showing only scenarios that moved by ≥ 0.01.</i></p>")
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
