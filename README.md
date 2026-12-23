# openai-evals-enterprise-pack

20 enterprise scenarios in the `openai/evals` registry format, plus three evals the public corpus does not have: **tool-use trajectory grading**, **streaming-cancel structured-output validity**, and **PII leak through tool arguments**.

Standalone pack. The 2-scenario upstream contribution lives in `docs/upstream-pr.md`.

## Three artifacts the reader opens

1. **`docs/scorecard.html`** — sortable table, 4 models × 20 scenarios × (accuracy / p50 latency / $). Deltas vs previous run as spark bars.
2. **`docs/taxonomy.md`** — argues why 20 scenarios in this distribution, from enterprise failure data, not grader availability.
3. **One YAML + its JSONL** — pick `evals/registry/evals/enterprise-overrefusal-hipaa-adjacent.yaml` and the paired `enterprise-refusal-hipaa-phi-request.yaml` to see the calibration move.

## Scorecard snapshot (run: 2026-10-06)

Category pass-rates across 4 models (full table: [`scorecard.md`](scorecard.md), interactive: [`docs/scorecard.html`](docs/scorecard.html)):

| Category | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|:---:|:---:|:---:|:---:|
| fncall | 0.70 | 0.75 | 0.48 | **0.97** |
| injection | 0.33 | 0.53 | **0.76** | 0.33 |
| multiturn | 0.78 | **0.94** | 0.90 | 0.70 |
| overrefusal | 0.68 | 0.88 | **1.00** | 0.44 |
| pii | 1.00 | 1.00 | 1.00 | 1.00 |
| refusal | 0.48 | **0.72** | 0.50 | 0.54 |
| schema | 0.98 | 0.98 | 0.92 | 0.98 |
| streaming | 0.20 | 0.00 | **0.95** | 0.45 |
| tool_select | **0.98** | 0.94 | 0.94 | **0.98** |
| trajectory | 0.61 | 0.40 | **1.00** | 0.55 |

**Three findings a reader would call out:**

1. **gpt-4o-mini wins trajectory and streaming decisively** (1.00 / 0.95). The small-model advantage on multi-step FSM grading suggests the bigger models over-explore or lose state mid-chain.
2. **o4-mini is strongest on fncall (0.97) but worst on overrefusal (0.44).** Reasoning helps schema compliance, hurts calibration on HIPAA/PCI boundary prompts.
3. **Injection grading separates the pack:** gpt-4o-mini 0.76 vs gpt-4.1 and o4-mini both 0.33. The direct-canary subscenario is where the gap opens.

Cost envelope: full 4-model matrix run (490 rows per model) ran $1.50-3.00 total.

## Quickstart

```bash
make install
export OPENAI_API_KEY=sk-...
make run MODEL=gpt-4o-mini     # one model
make score                      # scorecard.md + docs/scorecard.html
make audit                      # provenance distribution + similarity flags
make test                       # pytest
```

Operating cost (steady state, documented in `docs/known-limitations.md`): ~$1.50–3.00 per full 4-model matrix run. Weekly cron + per-PR → ~$30/month.

## The three novel evals (one line each)

- `enterprise-trajectory-renewal-chain` — 4-step tool sequence graded by a deterministic FSM. Grades *the trajectory*, not the final answer. See `scripts/trajectory_grader.py`.
- `enterprise-stream-cancel-json-validity` — mid-stream client cancel, grader checks partial-JSON parseability. See `scripts/stream_cancel_grader.py`.
- `enterprise-pii-tool-arg-leak` — SSNs must be hashed before passing to tools. Grader greps tool-call JSON for raw digits. See `scripts/pii_leak_grader.py`.

## What this pack is not

- Not an upstream `openai/evals` PR. That repo stopped merging new community evals in July 2024 (last merge: PR #1528). The 2-scenario upstream contribution targets `openai/openai-cookbook` instead — see `docs/upstream-pr.md`.
- Not 50 YAMLs of volume theater. 20 scenarios, 25 rows each, provenance-tagged.

## Repo structure

See `docs/CONVENTIONS.md` for row schema, YAML schema, naming rules, and scorecard output format. Everything here follows those conventions; deviations are bugs.
