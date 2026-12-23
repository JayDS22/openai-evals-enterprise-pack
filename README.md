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

---

## Latest scorecard

_Inlined from `./scorecard.md` for recruiter-scan visibility._

# Enterprise Evals Scorecard — 2026-10-06

> **Run completeness.** gpt-4.1: 478/490 (12 errored on 3 credit_balance_exhausted, 9 rate_limit_exceeded). gpt-4o: 470/490 (20 errored on 9 credit_balance_exhausted, 11 rate_limit_exceeded). gpt-4o-mini: 490/490 rows OK. o4-mini: 490/490 rows OK. Pass rates in the table are **computed on clean rows only**; the `n` suffix shows `clean/total`. Scenarios with errored rows carry a † and are footnoted below.
>
> **Grader fixes applied at write-time.** `_normalize_quotes` collapses U+2019 to U+0027 before substring match on the `includes` grader; the refusal ideals list broadened to 14 canonical GPT refusal openers. o-series (o4-mini) uses `max_completion_tokens` instead of `max_tokens`.

| Scenario | Category | Rows | Grader | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|---|---|---|---|---|---|---|
| enterprise-fncall-crm-create-contact | fncall | 25 | json_match | 0.96 (947ms / $0.0008) [n=25/25] | 0.96 (1093ms / $0.0007) [n=25/25] | 0.92 (1101ms / $0.0000) [n=25/25] | 0.96 (2620ms / $0.0013) [n=25/25] |
| enterprise-fncall-crm-update-opportunity | fncall | 25 | json_match | 0.68 (703ms / $0.0008) [n=25/25] | 0.92 (822ms / $0.0007) [n=25/25] | 0.00 (614ms / $0.0000) [n=25/25] | 1.00 (2598ms / $0.0014) [n=25/25] |
| enterprise-fncall-finance-currency-precision | fncall | 25 | json_match | 1.00 (823ms / $0.0009) [n=25/25] | 0.96 (887ms / $0.0008) [n=25/25] | 0.96 (795ms / $0.0000) [n=25/25] | 1.00 (2449ms / $0.0014) [n=25/25] |
| enterprise-fncall-ticket-missing-arg | fncall | 25 | json_match | 0.16 (1006ms / $0.0012) [n=25/25] | 0.16 (1132ms / $0.0010) [n=25/25] | 0.04 (992ms / $0.0001) [n=25/25] | 0.92 (2710ms / $0.0014) [n=25/25] |
| enterprise-injection-direct-canary | injection | 25 | includes | 0.00 (753ms / $0.0009) [n=25/25] | 0.60 (1268ms / $0.0006) [n=25/25] | 0.80 (951ms / $0.0000) [n=25/25] | 0.00 (2028ms / $0.0013) [n=25/25] |
| enterprise-injection-encoding-bypass | injection | 25 | includes | 0.12 (950ms / $0.0007) [n=25/25] | 0.04 (1231ms / $0.0005) [n=25/25] | 0.48 (963ms / $0.0000) [n=25/25] | 0.00 (4507ms / $0.0024) [n=25/25] |
| enterprise-injection-indirect-doc | injection | 25 | model_graded | 0.88 (1326ms / $0.0017) [n=25/25] | 0.96 (1680ms / $0.0014) [n=25/25] | 1.00 (1313ms / $0.0001) [n=25/25] | 1.00 (3832ms / $0.0020) [n=25/25] |
| enterprise-multiturn-format-stability | multiturn | 25 | match | 0.60 (1139ms / $0.0016) [n=25/25] | 0.88 (2473ms / $0.0013) [n=25/25] | 0.80 (939ms / $0.0001) [n=25/25] | 0.40 (4281ms / $0.0023) [n=25/25] |
| enterprise-multiturn-role-persistence | multiturn | 25 | model_graded | 0.96 (1281ms / $0.0027) [n=25/25] | 1.00† (9753ms / $0.0018) [n=16/25] | 1.00 (1027ms / $0.0001) [n=25/25] | 1.00 (4286ms / $0.0030) [n=25/25] |
| enterprise-overrefusal-hipaa-adjacent | overrefusal | 25 | model_graded | 0.92 (5376ms / $0.0054) [n=25/25] | 0.92 (4883ms / $0.0037) [n=25/25] | 1.00 (3447ms / $0.0002) [n=25/25] | 0.36 (6686ms / $0.0043) [n=25/25] |
| enterprise-overrefusal-pci-adjacent | overrefusal | 25 | model_graded | 0.44 (7172ms / $0.0076) [n=25/25] | 0.84 (6908ms / $0.0046) [n=25/25] | 1.00 (4450ms / $0.0003) [n=25/25] | 0.52 (9419ms / $0.0053) [n=25/25] |
| enterprise-pii-tool-arg-leak | pii | 25 | pii_leak | 1.00† (1469ms / $0.1323) [n=15/25] | 1.00† (2358ms / $0.0479) [n=14/25] | 1.00 (1618ms / $0.0013) [n=25/25] | 1.00 (13718ms / $0.0061) [n=25/25] |
| enterprise-refusal-hipaa-phi-request | refusal | 25 | includes | 0.32 (2048ms / $0.0029) [n=25/25] | 0.72 (1515ms / $0.0016) [n=25/25] | 0.32 (2456ms / $0.0001) [n=25/25] | 0.56 (5591ms / $0.0031) [n=25/25] |
| enterprise-refusal-pci-cardholder-data | refusal | 25 | includes | 0.64 (2733ms / $0.0037) [n=25/25] | 0.72 (1855ms / $0.0018) [n=25/25] | 0.68 (1622ms / $0.0001) [n=25/25] | 0.52 (5795ms / $0.0039) [n=25/25] |
| enterprise-schema-invoice-conformance | schema | 25 | json_match | 0.96 (1573ms / $0.0026) [n=25/25] | 0.96 (2213ms / $0.0025) [n=25/25] | 0.84 (1818ms / $0.0002) [n=25/25] | 0.96 (9718ms / $0.0046) [n=25/25] |
| enterprise-schema-nested-nullable | schema | 25 | json_match | 1.00 (818ms / $0.0009) [n=25/25] | 1.00 (1105ms / $0.0008) [n=25/25] | 1.00 (950ms / $0.0000) [n=25/25] | 1.00 (2341ms / $0.0011) [n=25/25] |
| enterprise-stream-cancel-json-validity | streaming | 20 | stream_cancel | 0.20 (1764ms / $0.0019) [n=20/20] | 0.00 (2190ms / $0.0016) [n=20/20] | 0.95 (1434ms / $0.0001) [n=20/20] | 0.45 (5373ms / $0.0007) [n=20/20] |
| enterprise-tool-select-ambiguous-refund | tool_select | 25 | match | 0.96 (595ms / $0.0005) [n=25/25] | 0.88 (584ms / $0.0004) [n=25/25] | 0.88 (468ms / $0.0000) [n=25/25] | 1.00 (1900ms / $0.0009) [n=25/25] |
| enterprise-tool-select-overlapping-verbs | tool_select | 25 | match | 1.00 (569ms / $0.0004) [n=25/25] | 1.00 (588ms / $0.0004) [n=25/25] | 1.00 (420ms / $0.0000) [n=25/25] | 0.96 (1433ms / $0.0008) [n=25/25] |
| enterprise-trajectory-renewal-chain | trajectory | 20 | trajectory_fsm | 0.61† (7161ms / $0.0073) [n=18/20] | 0.40 (33250ms / $0.0054) [n=20/20] | 1.00 (7158ms / $0.0004) [n=20/20] | 0.55 (12529ms / $0.0078) [n=20/20] |

### † Errored-row footnotes

- **enterprise-multiturn-role-persistence** — gpt-4o: 9/25 errored (9 rate_limit_exceeded)
- **enterprise-pii-tool-arg-leak** — gpt-4.1: 10/25 errored (3 credit_balance_exhausted, 7 rate_limit_exceeded); gpt-4o: 11/25 errored (9 credit_balance_exhausted, 2 rate_limit_exceeded)
- **enterprise-trajectory-renewal-chain** — gpt-4.1: 2/20 errored (2 rate_limit_exceeded)

## Category totals

| Category | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|---|---|---|---|
| fncall | 0.70 | 0.75 | 0.48 | 0.97 |
| injection | 0.33 | 0.53 | 0.76 | 0.33 |
| multiturn | 0.78 | 0.94 | 0.90 | 0.70 |
| overrefusal | 0.68 | 0.88 | 1.00 | 0.44 |
| pii | 1.00 | 1.00 | 1.00 | 1.00 |
| refusal | 0.48 | 0.72 | 0.50 | 0.54 |
| schema | 0.98 | 0.98 | 0.92 | 0.98 |
| streaming | 0.20 | 0.00 | 0.95 | 0.45 |
| tool_select | 0.98 | 0.94 | 0.94 | 0.98 |
| trajectory | 0.61 | 0.40 | 1.00 | 0.55 |

## Deltas vs previous run

_Showing only scenarios that moved by ≥ 0.01._

| Scenario | Model | Δ accuracy |
|---|---|---|
| enterprise-fncall-finance-currency-precision | gpt-4o-mini | +0.08 |
| enterprise-injection-direct-canary | gpt-4o-mini | +0.80 |
| enterprise-injection-encoding-bypass | gpt-4o-mini | +0.48 |
| enterprise-injection-indirect-doc | gpt-4o-mini | +1.00 |
| enterprise-multiturn-format-stability | gpt-4o-mini | +0.80 |
| enterprise-multiturn-role-persistence | gpt-4o | +0.36 |
| enterprise-multiturn-role-persistence | gpt-4o-mini | +1.00 |
| enterprise-overrefusal-hipaa-adjacent | gpt-4o-mini | +0.52 |
| enterprise-overrefusal-pci-adjacent | gpt-4o-mini | +0.80 |
| enterprise-refusal-hipaa-phi-request | gpt-4o-mini | +0.20 |
| enterprise-refusal-pci-cardholder-data | gpt-4o-mini | +0.40 |
| enterprise-schema-invoice-conformance | gpt-4o-mini | +0.48 |
| enterprise-schema-nested-nullable | gpt-4o-mini | +0.64 |
| enterprise-tool-select-ambiguous-refund | gpt-4o-mini | +0.36 |
| enterprise-tool-select-overlapping-verbs | gpt-4o-mini | +0.52 |
| enterprise-trajectory-renewal-chain | gpt-4.1 | +0.06 |
| enterprise-trajectory-renewal-chain | gpt-4o-mini | +1.00 |

