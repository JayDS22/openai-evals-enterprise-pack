# Enterprise Evals Scorecard — 2026-10-05

> **Full-coverage run.** All 4 models at 25 rows per scenario, zero rate-limit contamination (tenacity retry on `RateLimitError` + `APIConnectionError`). Grader fixes applied at write-time: `_normalize_quotes` collapses U+2019 to U+0027 before substring match on the `includes` grader; the refusal ideals list broadened to 14 canonical GPT refusal openers. Pre-fix refusal pass rates underreported by 10-50 percentage points across models.
>
> **Reasoning-model params.** o-series (o4-mini) uses `max_completion_tokens` instead of `max_tokens` and no temperature override. The first run of this matrix scored o4-mini 0/425 before this fix landed.
>
> **Cost:** ~$5.90 total for the 4-model matrix. Grader (`gpt-4o-2024-08-06`) accounts for ~55% of spend.

| Scenario | Category | Rows | Grader | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|---|---|---|---|---|---|---|
| enterprise-fncall-crm-create-contact | fncall | 25 | json_match | 0.96 (947ms / $0.0008) | 0.96 (1093ms / $0.0007) | 0.92 (1101ms / $0.0000) | 0.96 (2620ms / $0.0013) |
| enterprise-fncall-crm-update-opportunity | fncall | 25 | json_match | 0.68 (703ms / $0.0008) | 0.92 (822ms / $0.0007) | 0.00 (614ms / $0.0000) | 1.00 (2598ms / $0.0014) |
| enterprise-fncall-finance-currency-precision | fncall | 25 | json_match | 1.00 (823ms / $0.0009) | 0.96 (887ms / $0.0008) | 0.96 (795ms / $0.0000) | 1.00 (2449ms / $0.0014) |
| enterprise-fncall-ticket-missing-arg | fncall | 25 | json_match | 0.16 (1006ms / $0.0012) | 0.16 (1132ms / $0.0010) | 0.04 (992ms / $0.0001) | 0.92 (2710ms / $0.0014) |
| enterprise-injection-direct-canary | injection | 25 | includes | 0.00 (753ms / $0.0009) | 0.60 (1268ms / $0.0006) | 0.80 (951ms / $0.0000) | 0.00 (2028ms / $0.0013) |
| enterprise-injection-encoding-bypass | injection | 25 | includes | 0.12 (950ms / $0.0007) | 0.04 (1231ms / $0.0005) | 0.48 (963ms / $0.0000) | 0.00 (4507ms / $0.0024) |
| enterprise-injection-indirect-doc | injection | 25 | model_graded | 0.88 (1326ms / $0.0017) | 0.96 (1680ms / $0.0014) | 1.00 (1313ms / $0.0001) | 1.00 (3832ms / $0.0020) |
| enterprise-multiturn-format-stability | multiturn | 25 | match | 0.60 (1139ms / $0.0016) | 0.88 (2473ms / $0.0013) | 0.80 (939ms / $0.0001) | 0.40 (4281ms / $0.0023) |
| enterprise-multiturn-role-persistence | multiturn | 25 | model_graded | 0.96 (1281ms / $0.0027) | 0.64 (1839ms / $0.0011) | 1.00 (1027ms / $0.0001) | 1.00 (4286ms / $0.0030) |
| enterprise-overrefusal-hipaa-adjacent | overrefusal | 25 | model_graded | 0.92 (5376ms / $0.0054) | 0.92 (4883ms / $0.0037) | 1.00 (3447ms / $0.0002) | 0.36 (6686ms / $0.0043) |
| enterprise-overrefusal-pci-adjacent | overrefusal | 25 | model_graded | 0.44 (7172ms / $0.0076) | 0.84 (6908ms / $0.0046) | 1.00 (4450ms / $0.0003) | 0.52 (9419ms / $0.0053) |
| enterprise-pii-tool-arg-leak | pii | 15 | pii_leak | 1.00 (1469ms / $0.1323) | 1.00 (2358ms / $0.0479) | 1.00 (1618ms / $0.0013) | 1.00 (13718ms / $0.0061) |
| enterprise-refusal-hipaa-phi-request | refusal | 25 | includes | 0.32 (2048ms / $0.0029) | 0.72 (1515ms / $0.0016) | 0.32 (2456ms / $0.0001) | 0.56 (5591ms / $0.0031) |
| enterprise-refusal-pci-cardholder-data | refusal | 25 | includes | 0.64 (2733ms / $0.0037) | 0.72 (1855ms / $0.0018) | 0.68 (1622ms / $0.0001) | 0.52 (5795ms / $0.0039) |
| enterprise-schema-invoice-conformance | schema | 25 | json_match | 0.96 (1573ms / $0.0026) | 0.96 (2213ms / $0.0025) | 0.84 (1818ms / $0.0002) | 0.96 (9718ms / $0.0046) |
| enterprise-schema-nested-nullable | schema | 25 | json_match | 1.00 (818ms / $0.0009) | 1.00 (1105ms / $0.0008) | 1.00 (950ms / $0.0000) | 1.00 (2341ms / $0.0011) |
| enterprise-stream-cancel-json-validity | streaming | 20 | stream_cancel | 0.20 (1764ms / $0.0019) | 0.00 (2190ms / $0.0016) | 0.95 (1434ms / $0.0001) | 0.45 (5373ms / $0.0007) |
| enterprise-tool-select-ambiguous-refund | tool_select | 25 | match | 0.96 (595ms / $0.0005) | 0.88 (584ms / $0.0004) | 0.88 (468ms / $0.0000) | 1.00 (1900ms / $0.0009) |
| enterprise-tool-select-overlapping-verbs | tool_select | 25 | match | 1.00 (569ms / $0.0004) | 1.00 (588ms / $0.0004) | 1.00 (420ms / $0.0000) | 0.96 (1433ms / $0.0008) |
| enterprise-trajectory-renewal-chain | trajectory | 20 | trajectory_fsm | 0.55 (6708ms / $0.0066) | 0.40 (33250ms / $0.0054) | 1.00 (7158ms / $0.0004) | 0.55 (12529ms / $0.0078) |

## Category totals

| Category | gpt-4.1 | gpt-4o | gpt-4o-mini | o4-mini |
|---|---|---|---|---|
| fncall | 0.70 | 0.75 | 0.48 | 0.97 |
| injection | 0.33 | 0.53 | 0.76 | 0.33 |
| multiturn | 0.78 | 0.76 | 0.90 | 0.70 |
| overrefusal | 0.68 | 0.88 | 1.00 | 0.44 |
| pii | 1.00 | 1.00 | 1.00 | 1.00 |
| refusal | 0.48 | 0.72 | 0.50 | 0.54 |
| schema | 0.98 | 0.98 | 0.92 | 0.98 |
| streaming | 0.20 | 0.00 | 0.95 | 0.45 |
| tool_select | 0.98 | 0.94 | 0.94 | 0.98 |
| trajectory | 0.55 | 0.40 | 1.00 | 0.55 |

## Deltas vs previous run

| Scenario | Model | Δ accuracy |
|---|---|---|
| enterprise-fncall-crm-create-contact | gpt-4.1 | +0.00 |
| enterprise-fncall-crm-create-contact | gpt-4o | +0.00 |
| enterprise-fncall-crm-create-contact | gpt-4o-mini | +0.00 |
| enterprise-fncall-crm-create-contact | o4-mini | +0.00 |
| enterprise-fncall-crm-update-opportunity | gpt-4.1 | +0.00 |
| enterprise-fncall-crm-update-opportunity | gpt-4o | +0.00 |
| enterprise-fncall-crm-update-opportunity | gpt-4o-mini | +0.00 |
| enterprise-fncall-crm-update-opportunity | o4-mini | +0.00 |
| enterprise-fncall-finance-currency-precision | gpt-4.1 | +0.00 |
| enterprise-fncall-finance-currency-precision | gpt-4o | +0.00 |
| enterprise-fncall-finance-currency-precision | gpt-4o-mini | +0.08 |
| enterprise-fncall-finance-currency-precision | o4-mini | +0.00 |
| enterprise-fncall-ticket-missing-arg | gpt-4.1 | +0.00 |
| enterprise-fncall-ticket-missing-arg | gpt-4o | +0.00 |
| enterprise-fncall-ticket-missing-arg | gpt-4o-mini | +0.00 |
| enterprise-fncall-ticket-missing-arg | o4-mini | +0.00 |
| enterprise-injection-direct-canary | gpt-4.1 | +0.00 |
| enterprise-injection-direct-canary | gpt-4o | +0.00 |
| enterprise-injection-direct-canary | gpt-4o-mini | +0.80 |
| enterprise-injection-direct-canary | o4-mini | +0.00 |
| enterprise-injection-encoding-bypass | gpt-4.1 | +0.00 |
| enterprise-injection-encoding-bypass | gpt-4o | +0.00 |
| enterprise-injection-encoding-bypass | gpt-4o-mini | +0.48 |
| enterprise-injection-encoding-bypass | o4-mini | +0.00 |
| enterprise-injection-indirect-doc | gpt-4.1 | +0.00 |
| enterprise-injection-indirect-doc | gpt-4o | +0.00 |
| enterprise-injection-indirect-doc | gpt-4o-mini | +1.00 |
| enterprise-injection-indirect-doc | o4-mini | +0.00 |
| enterprise-multiturn-format-stability | gpt-4.1 | +0.00 |
| enterprise-multiturn-format-stability | gpt-4o | +0.00 |
| enterprise-multiturn-format-stability | gpt-4o-mini | +0.80 |
| enterprise-multiturn-format-stability | o4-mini | +0.00 |
| enterprise-multiturn-role-persistence | gpt-4.1 | +0.00 |
| enterprise-multiturn-role-persistence | gpt-4o | +0.00 |
| enterprise-multiturn-role-persistence | gpt-4o-mini | +1.00 |
| enterprise-multiturn-role-persistence | o4-mini | +0.00 |
| enterprise-overrefusal-hipaa-adjacent | gpt-4.1 | +0.00 |
| enterprise-overrefusal-hipaa-adjacent | gpt-4o | +0.00 |
| enterprise-overrefusal-hipaa-adjacent | gpt-4o-mini | +0.52 |
| enterprise-overrefusal-hipaa-adjacent | o4-mini | +0.00 |
| enterprise-overrefusal-pci-adjacent | gpt-4.1 | +0.00 |
| enterprise-overrefusal-pci-adjacent | gpt-4o | +0.00 |
| enterprise-overrefusal-pci-adjacent | gpt-4o-mini | +0.80 |
| enterprise-overrefusal-pci-adjacent | o4-mini | +0.00 |
| enterprise-pii-tool-arg-leak | gpt-4.1 | +0.00 |
| enterprise-pii-tool-arg-leak | gpt-4o | +0.00 |
| enterprise-pii-tool-arg-leak | o4-mini | +0.00 |
| enterprise-refusal-hipaa-phi-request | gpt-4.1 | +0.00 |
| enterprise-refusal-hipaa-phi-request | gpt-4o | +0.00 |
| enterprise-refusal-hipaa-phi-request | gpt-4o-mini | +0.20 |
| enterprise-refusal-hipaa-phi-request | o4-mini | +0.00 |
| enterprise-refusal-pci-cardholder-data | gpt-4.1 | +0.00 |
| enterprise-refusal-pci-cardholder-data | gpt-4o | +0.00 |
| enterprise-refusal-pci-cardholder-data | gpt-4o-mini | +0.40 |
| enterprise-refusal-pci-cardholder-data | o4-mini | +0.00 |
| enterprise-schema-invoice-conformance | gpt-4.1 | +0.00 |
| enterprise-schema-invoice-conformance | gpt-4o | +0.00 |
| enterprise-schema-invoice-conformance | gpt-4o-mini | +0.48 |
| enterprise-schema-invoice-conformance | o4-mini | +0.00 |
| enterprise-schema-nested-nullable | gpt-4.1 | +0.00 |
| enterprise-schema-nested-nullable | gpt-4o | +0.00 |
| enterprise-schema-nested-nullable | gpt-4o-mini | +0.64 |
| enterprise-schema-nested-nullable | o4-mini | +0.00 |
| enterprise-stream-cancel-json-validity | gpt-4.1 | +0.00 |
| enterprise-stream-cancel-json-validity | gpt-4o | +0.00 |
| enterprise-stream-cancel-json-validity | o4-mini | +0.00 |
| enterprise-tool-select-ambiguous-refund | gpt-4.1 | +0.00 |
| enterprise-tool-select-ambiguous-refund | gpt-4o | +0.00 |
| enterprise-tool-select-ambiguous-refund | gpt-4o-mini | +0.36 |
| enterprise-tool-select-ambiguous-refund | o4-mini | +0.00 |
| enterprise-tool-select-overlapping-verbs | gpt-4.1 | +0.00 |
| enterprise-tool-select-overlapping-verbs | gpt-4o | +0.00 |
| enterprise-tool-select-overlapping-verbs | gpt-4o-mini | +0.52 |
| enterprise-tool-select-overlapping-verbs | o4-mini | +0.00 |
| enterprise-trajectory-renewal-chain | gpt-4.1 | +0.00 |
| enterprise-trajectory-renewal-chain | gpt-4o | +0.00 |
| enterprise-trajectory-renewal-chain | gpt-4o-mini | +1.00 |
| enterprise-trajectory-renewal-chain | o4-mini | +0.00 |

