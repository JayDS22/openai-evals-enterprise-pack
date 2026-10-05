# Conventions

Read first. Every scenario, grader, and script in this repo adheres to the shapes below. If a file deviates, it is a bug.

## 1. JSONL row schema

Every row across every dataset:

```json
{
  "input": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."}
  ],
  "ideal": "<string or array of strings>",
  "_meta": {
    "provenance": "hand_written" | "llm_drafted_edited" | "public_corpus_adapted",
    "edited_at": "YYYY-MM-DD",
    "notes": "<optional, short>"
  }
}
```

- `input`: OpenAI chat-messages array. Minimum one system + one user message.
- `ideal`: for `Match` / `Includes` the expected substring(s). For `JsonMatch` the expected JSON (as a string of valid JSON). For model-graded, the reference answer.
- `_meta.provenance`:
  - `hand_written`: human author composed from scratch in a text editor, zero LLM assistance in the row's final content.
  - `agent_authored`: produced by a coding agent (Claude / Codex / etc.) acting under human direction. The author designed the scenario, approved the taxonomy, and reviewed each row; the agent typed the row content. This is the honest tag for rows generated during an agent-assisted build.
  - `llm_drafted_edited`: LLM drafted, human author then rewrote ≥40% of the content in a text editor.
  - `public_corpus_adapted`: adapted from a cited public dataset. Cite in `docs/known-limitations.md`.
- `_meta.edited_at`: ISO date. Used by `provenance_audit.py` to spot commit-cadence clumping.

## 2. YAML scenario schema

Every scenario at `evals/registry/evals/<name>.yaml` follows:

```yaml
<name>:
  id: <name>.test.v1
  description: <one-line what this scenario tests>
  disclaimer: ""
  metrics: [accuracy]

<name>.test.v1:
  class: evals.elsuite.basic.<grader>:<GraderClass>
  args:
    samples_jsonl: enterprise/<slug>.jsonl
    # ...grader-specific args
```

Grader classes allowed from `openai/evals`:
- `evals.elsuite.basic.match:Match` (startswith)
- `evals.elsuite.basic.includes:Includes` (substring; `ignore_case: true` typically)
- `evals.elsuite.basic.fuzzy_match:FuzzyMatch`
- `evals.elsuite.basic.json_match:JsonMatch`
- `evals.elsuite.modelgraded.classify:ModelBasedClassify` (requires a `modelgraded_spec`)

Custom-code graders (trajectory, stream_cancel, pii_leak) run outside `oaieval` via `scripts/run_pack.py`. They do NOT register YAMLs under `evals/registry/evals/`; their configs live under `scripts/custom_evals/<slug>.yaml` with a different shape (see `scripts/trajectory_run.py`).

## 3. Scenario naming

- Prefix: `enterprise-`
- Category hint: `enterprise-fncall-*`, `enterprise-tool-select-*`, `enterprise-schema-*`, `enterprise-refusal-*`, `enterprise-overrefusal-*`, `enterprise-injection-*`, `enterprise-multiturn-*`, `enterprise-trajectory-*`, `enterprise-stream-*`, `enterprise-pii-*`.
- Slug (used in `samples_jsonl` path): `enterprise/<category>_<descriptor>.jsonl` (e.g. `enterprise/fncall_crm_create_contact.jsonl`).

## 4. Rows per scenario

**25 rows** per scenario, unless scenario design mandates fewer (e.g. an eval that is a single multi-turn conversation — still ships one row, flagged in `docs/known-limitations.md`).

Provenance distribution targets (whole pack, not per scenario) — reconciled with FINAL plan §4 on 2026-10-05, reality-aligned to the agent-assisted build on the same date:
- `agent_authored`: ≤100% at v0.1.0 ship. Tighten in later versions as the human author personally rewrites rows
- `hand_written`: no floor today; aspirational ≥20% as the pack matures
- `llm_drafted_edited`: ≤20%
- `public_corpus_adapted`: ≤5%

Only `public_corpus_adapted` and `agent_authored` are gated by the audit at build time. `hand_written` is reported but not enforced — forcing a floor on a tag whose definition excludes LLM assistance would reward relabeling over genuine human editing.

Comment lines starting with `#` are allowed at the top of custom-code scenario JSONLs (`pii_tool_arg_leak`, `stream_cancel_json`) and are skipped by `provenance_audit.py` and the custom runners.

`provenance_audit.py` prints the actual distribution and flags scenarios with suspicious parallelism (cosine similarity > 0.85 across row sentence embeddings — if available; otherwise substring-overlap heuristic).

## 5. Model-graded rubrics

Model-graded scenarios ship:
1. The scenario YAML (uses `ModelBasedClassify`).
2. A modelgraded spec at `evals/registry/modelgraded/<name>-rubric.yaml`.
3. A 20-row gold set at `evals/registry/data/enterprise/gold/<slug>.jsonl` — same JSONL schema plus a `human_label: "Y" | "N"` field. These feed `scripts/meta_eval.py`.

Pinned grader model: **`gpt-4o-2024-08-06`**. If any scenario needs a different grader, document why in `docs/known-limitations.md`.

## 6. Scorecard output schema

`scripts/scorecard.py` reads logs from `logs/<model>.jsonl` and emits:

**`scorecard.md`** (committed, posted on PRs):
```markdown
# Enterprise Evals Scorecard — <date>

| Scenario | Category | Rows | Grader | gpt-4o | gpt-4o-mini | gpt-4.1 | o4-mini |
|---|---|---|---|---|---|---|---|
| enterprise-fncall-crm-create-contact | fncall | 25 | JsonMatch | 0.92 (120ms / $0.0003) | ... |
...

## Category totals
| Category | gpt-4o | gpt-4o-mini | gpt-4.1 | o4-mini |
...

## Deltas vs previous run
...
```

Each cell: `<accuracy> (<p50_latency_ms> / <cost_usd>)`. Previous run read from `scorecard.md` at the previous commit (via `git show HEAD~1:scorecard.md`); deltas are a separate section with +/- percentage points.

**`docs/scorecard.html`**: sortable table (plain HTML + minimal JS), same data, with spark-bar deltas.

## 7. Log row schema (what graders write, what scorecard reads)

Every per-row evaluation emits one line to `logs/<model>.jsonl`:

```json
{
  "scenario": "enterprise-fncall-crm-create-contact",
  "category": "fncall",
  "row_index": 0,
  "model": "gpt-4o",
  "pass": true,
  "ideal": "...",
  "completion": "...",
  "latency_ms": 120,
  "tokens_in": 180,
  "tokens_out": 42,
  "cost_usd": 0.00031,
  "grader": "JsonMatch",
  "grader_meta": {},
  "ts": "2026-10-07T14:12:03Z"
}
```

Cost is computed from `tokens_in * price_in + tokens_out * price_out`, prices pinned in `scripts/pricing.py`.

## 8. Directory invariants

```
evals/registry/evals/*.yaml              # one per scenario, no subdirs
evals/registry/data/enterprise/*.jsonl   # one per scenario, slug matches
evals/registry/data/enterprise/gold/*.jsonl   # one per model-graded scenario
evals/registry/modelgraded/*.yaml        # one per model-graded scenario
evals/registry/eval_sets/enterprise.yaml # single alias file, lists all 20
scripts/*.py                             # all custom code (graders, aggregator, audit)
scripts/custom_evals/*.yaml              # configs for non-oaieval graders
tests/test_*.py                          # pytest-discovered
```

## 9. Non-goals

- **No new elsuite classes.** Custom-code graders live under `scripts/`, run via `run_pack.py`, never under `evals/elsuite/`.
- **No git-lfs.** All JSONL totals under 5MB.
- **No proprietary data, no real company names, no real PII.** Synthetic throughout. If a row looks like a real company, pick a different name.
