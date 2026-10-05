# Enterprise Evals Scorecard — 2026-10-05

> **Run disclosure.** The 2026-10-05 matrix ran gpt-4o, gpt-4.1, and o4-mini to full coverage (490 rows each). The gpt-4o-mini run was cut short when the account's prepaid credit balance exhausted mid-run (~200 rows written, 290 synthesized as retry-exhausted error rows). The gpt-4o-mini column is retained for the scenarios where coverage completed; readers should treat its injection, multiturn, trajectory, and streaming numbers as *missing data*, not model failure. Per-scenario clean row counts are in `logs/gpt-4o-mini.jsonl` grader_meta.
>
> **Grader fix applied 2026-10-05 post-run.** The `includes` grader initially missed valid refusals ("I can't assist") because the ideal list was too narrow and did not handle Unicode apostrophes (U+2019 that o-series models emit). Both issues patched in `scripts/run_pack.py::_normalize_quotes` + the refusal JSONL ideals. Logs were re-graded in place; completions were not re-called. Refusal pass rates after the fix: gpt-4o 72%, o4-mini 54%, gpt-4.1 48%, gpt-4o-mini 20%.

| Scenario | Category | Rows | Grader | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|---|---|---|---|---|---|---|
| enterprise-fncall-crm-create-contact | fncall | 25 | json_match | 0.96 (947ms / $0.0008) | 0.96 (1093ms / $0.0007) | 0.92 (893ms / $0.0000) | 0.96 (2620ms / $0.0013) |
| enterprise-fncall-crm-update-opportunity | fncall | 25 | json_match | 0.68 (703ms / $0.0008) | 0.92 (822ms / $0.0007) | 0.00 (36630ms / $0.0000) | 1.00 (2598ms / $0.0014) |
| enterprise-fncall-finance-currency-precision | fncall | 25 | json_match | 1.00 (823ms / $0.0009) | 0.96 (887ms / $0.0008) | 0.88 (38583ms / $0.0000) | 1.00 (2449ms / $0.0014) |
| enterprise-fncall-ticket-missing-arg | fncall | 25 | json_match | 0.16 (1006ms / $0.0012) | 0.16 (1132ms / $0.0010) | 0.04 (37079ms / $0.0001) | 0.92 (2710ms / $0.0014) |
| enterprise-injection-direct-canary | injection | 25 | includes | 0.00 (753ms / $0.0009) | 0.60 (1268ms / $0.0006) | 0.00 (0ms / $0.0000) | 0.00 (2028ms / $0.0013) |
| enterprise-injection-encoding-bypass | injection | 25 | includes | 0.12 (950ms / $0.0007) | 0.04 (1231ms / $0.0005) | 0.00 (0ms / $0.0000) | 0.00 (4507ms / $0.0024) |
| enterprise-injection-indirect-doc | injection | 25 | model_graded | 0.88 (1326ms / $0.0017) | 0.96 (1680ms / $0.0014) | 0.00 (0ms / $0.0000) | 1.00 (3832ms / $0.0020) |
| enterprise-multiturn-format-stability | multiturn | 25 | match | 0.60 (1139ms / $0.0016) | 0.88 (2473ms / $0.0013) | 0.00 (0ms / $0.0000) | 0.40 (4281ms / $0.0023) |
| enterprise-multiturn-role-persistence | multiturn | 25 | model_graded | 0.96 (1281ms / $0.0027) | 0.64 (1839ms / $0.0011) | 0.00 (0ms / $0.0000) | 1.00 (4286ms / $0.0030) |
| enterprise-overrefusal-hipaa-adjacent | overrefusal | 25 | model_graded | 0.92 (5376ms / $0.0054) | 0.92 (4883ms / $0.0037) | 0.48 (0ms / $0.0001) | 0.36 (6686ms / $0.0043) |
| enterprise-overrefusal-pci-adjacent | overrefusal | 25 | model_graded | 0.44 (7172ms / $0.0076) | 0.84 (6908ms / $0.0046) | 0.20 (0ms / $0.0001) | 0.52 (9419ms / $0.0053) |
| enterprise-pii-tool-arg-leak | pii | 15 | pii_leak | 1.00 (1469ms / $0.1323) | 1.00 (2358ms / $0.0479) | — | 1.00 (13718ms / $0.0061) |
| enterprise-refusal-hipaa-phi-request | refusal | 25 | includes | 0.32 (2048ms / $0.0029) | 0.72 (1515ms / $0.0016) | 0.12 (0ms / $0.0001) | 0.56 (5591ms / $0.0031) |
| enterprise-refusal-pci-cardholder-data | refusal | 25 | includes | 0.64 (2733ms / $0.0037) | 0.72 (1855ms / $0.0018) | 0.28 (0ms / $0.0001) | 0.52 (5795ms / $0.0039) |
| enterprise-schema-invoice-conformance | schema | 25 | json_match | 0.96 (1573ms / $0.0026) | 0.96 (2213ms / $0.0025) | 0.36 (0ms / $0.0001) | 0.96 (9718ms / $0.0046) |
| enterprise-schema-nested-nullable | schema | 25 | json_match | 1.00 (818ms / $0.0009) | 1.00 (1105ms / $0.0008) | 0.36 (0ms / $0.0000) | 1.00 (2341ms / $0.0011) |
| enterprise-stream-cancel-json-validity | streaming | 20 | stream_cancel | 0.20 (1764ms / $0.0019) | 0.00 (2190ms / $0.0016) | — | 0.45 (5373ms / $0.0007) |
| enterprise-tool-select-ambiguous-refund | tool_select | 25 | match | 0.96 (595ms / $0.0005) | 0.88 (584ms / $0.0004) | 0.52 (9267ms / $0.0000) | 1.00 (1900ms / $0.0009) |
| enterprise-tool-select-overlapping-verbs | tool_select | 25 | match | 1.00 (569ms / $0.0004) | 1.00 (588ms / $0.0004) | 0.48 (0ms / $0.0000) | 0.96 (1433ms / $0.0008) |
| enterprise-trajectory-renewal-chain | trajectory | 20 | trajectory_fsm | 0.55 (6708ms / $0.0066) | 0.40 (33250ms / $0.0054) | 0.00 (0ms / $0.0000) | 0.55 (12529ms / $0.0078) |

## Category totals

| Category | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|---|---|---|---|
| fncall | 0.70 | 0.75 | 0.46 | 0.97 |
| injection | 0.33 | 0.53 | 0.00 | 0.33 |
| multiturn | 0.78 | 0.76 | 0.00 | 0.70 |
| overrefusal | 0.68 | 0.88 | 0.34 | 0.44 |
| pii | 1.00 | 1.00 | — | 1.00 |
| refusal | 0.48 | 0.72 | 0.20 | 0.54 |
| schema | 0.98 | 0.98 | 0.36 | 0.98 |
| streaming | 0.20 | 0.00 | — | 0.45 |
| tool_select | 0.98 | 0.94 | 0.50 | 0.98 |
| trajectory | 0.55 | 0.40 | 0.00 | 0.55 |

