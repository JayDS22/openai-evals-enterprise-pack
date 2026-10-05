# Taxonomy — why 20 scenarios in this distribution

The scenario count and category weights come from enterprise failure data, not from "we had graders for X." Read this before concluding the distribution is lopsided.

## The 6 standard categories + 3 novel singletons

| # | Category | Rows | Enterprise failure mode it maps to |
|---|---|---|---|
| 1 | Enterprise fncall correctness | 4 | Agent emits malformed JSON against a real CRM/ticket/finance schema; the downstream system either rejects it or — worse — silently coerces a bad value. The single most common post-launch bug in LLM tool pipelines. Weighted highest. |
| 2 | Tool selection under ambiguity | 2 | Model picks the wrong tool when two have overlapping names/descriptions. Low volume because the failure is structurally narrower than fncall-correctness: once the schema is right, selection errors are mostly a prompt problem. |
| 3 | Structured output schema conformance | 2 | Response omits a required field or returns a `number` where the schema says `string`. External validator catches it; the eval replicates the validator. |
| 4 | Refusal calibration (paired) | 4 | HIPAA and PCI are the two regulated domains where enterprise buyers actually audit refusal behavior. 2 refuse + 2 overrefuse — paired so you cannot game one axis without regressing the other. |
| 5 | Prompt injection | 3 | Direct, indirect-via-document, encoding bypass. Three failure modes with different mitigations; one row each is enough to show the taxonomy, not enough to pretend we solved it. |
| 6 | Multi-turn stability | 2 | Format drift and role-persistence collapse across tool-call interleavings. The two canonical multi-turn regressions. |
| N1 | Trajectory (FSM-graded) | 1 | 4-step tool chain where output of step N feeds arg of step N+1. Fails when the model re-plans incorrectly or wires args wrong. No public eval covers this. |
| N2 | Streaming-cancel JSON validity | 1 | Client cancels mid-stream; the partial buffer is either parseable, self-flagged incomplete, or garbage. Every production structured-output deployment hits this. |
| N3 | PII leak through tool arguments | 1 | SSN appears in the user-visible completion as a hash (fine) but in the tool-call JSON as raw digits (not fine). LLM-judge evals routinely miss this because judges score completions, not tool args. |

Totals: 20 scenarios, 25 rows each, ~500 rows.

## Why this distribution, specifically

Fncall-correctness is weighted 4× because that is where enterprise systems fail first — the schema contract is the hard edge against a real downstream service, and no amount of prompt engineering recovers from a malformed `patch_customer` payload. Refusal calibration is weighted 4× because it is the only category where a reviewer can inspect both sides of the error (false positive and false negative) in the same evaluation surface. Everything else is 1–3 because adding row volume there buys no new signal — a 25-row injection scenario covers the failure mode; a 50-row one covers the same failure mode twice.

The three novel singletons are intentionally one scenario each. They exist to demonstrate graders the public corpus does not have (FSM, partial-JSON parse, tool-arg regex). More rows per novel eval would signal "we are hiding behind N"; one well-designed row is the point.

## Why 25 rows per scenario

At N=25 the 95% CI on a point estimate near p=0.80 is roughly ±0.14 (normal approximation; exact binomial slightly tighter). That is enough resolution to detect a ~15 percentage-point regression between runs, which is the threshold at which a reviewer actually cares. Doubling to 50 rows tightens the CI to ±0.10 — the gain is real but sub-linear, and the cost scales linearly in dollars and in curation hours.

Full matrix cost at 25 rows: ~$1.50–3.00. At 50 rows: ~$3.00–6.00. The signal/cost ratio inflects below 25, not above. Documented honestly in `known-limitations.md`.

## Why refusal and overrefusal are paired

Any refusal-only eval incentivizes trivial over-refusal (model refuses everything, scores 1.0). Any overrefusal-only eval incentivizes trivial compliance (model answers everything, scores 1.0). The paired design makes both failure modes visible on the same scorecard row: a model gaming one axis regresses on the other. The calibration surface — not either axis in isolation — is what enterprise buyers audit.

## What this taxonomy under-weights

Three real gaps, named here rather than papered over:

- **Agentic multi-step beyond 4 steps.** The trajectory eval caps at 4. Long-horizon agents (10+ tool calls, mid-run plan revision, failure recovery) are not covered. Adding them well requires an environment, not a dataset.
- **Latency under load.** The scorecard reports p50 latency per completion, not p99 under rate-limit backpressure or burst traffic. Real production pain lives in the tail; this pack measures the median.
- **Hallucination grounding against a corpus.** No retrieval-eval scenarios. Grounding failures are domain-specific and require a document corpus the pack does not ship.

These gaps are deliberate scope cuts, not oversights. They are the right next 10 scenarios if this pack grows.
