# Known limitations

Pre-empts the "LLM slop" critique by stating the sampling methodology, confidence intervals, and uncovered surfaces plainly. Read this before concluding a number on the scorecard means more than it does.

## Provenance distribution

Every row in every JSONL carries a `_meta.provenance` tag — one of `hand_written`, `agent_authored`, `llm_drafted_edited`, or `public_corpus_adapted`. Pack-level targets (CONVENTIONS §4):

| Provenance | Target | Rule |
|---|---|---|
| `hand_written` | reported, not gated | Human author composed from scratch in a text editor, zero LLM assistance. |
| `agent_authored` | ≤95% | Produced by a coding agent (Claude / Codex) acting under human direction. Author designed the taxonomy and reviewed each row; agent typed the content. |
| `llm_drafted_edited` | ≤20% | LLM drafted, human author then rewrote ≥40% of content in a text editor. |
| `public_corpus_adapted` | ≤5% | Adapted from a cited public dataset. Citations below. |

**Honesty note.** This pack was built with coding agents writing most rows under direction from the author (taxonomy, scenario design, grader logic, review). At snapshot 2026-10-05 the mix is ~100% `agent_authored`. The audit gate at 95% exists so that `hand_written` share grows as the author personally rewrites rows post-ship. `hand_written` is not gated because forcing a floor on a tag whose definition excludes LLM assistance would reward relabeling over genuine editing.

`scripts/provenance_audit.py` enforces the gated targets by: (1) parsing every row's `_meta.provenance`, printing the actual pack-level ratio, failing CI (exit 1) if any gated ratio exceeds its cap; (2) running a per-scenario similarity check — if row-pair substring overlap exceeds 30% of pairs, the scenario is flagged for review (upgrade path: cosine similarity on embeddings if the heuristic drifts).

Public corpora cited for `public_corpus_adapted` rows: TBD at ship — populate when any such row lands.

## Statistical confidence

**25 rows per scenario.** At p=0.80 the 95% CI (normal approximation) is approximately ±0.14; exact binomial is slightly tighter at ±0.10–0.12 depending on the point estimate. Stated so no one reads a 0.80 → 0.76 delta as a real regression — it is not. The resolution floor of this pack is ~15 percentage points, scenario-level.

**Grader accuracy on gold sets: 20 rows per model-graded scenario.** At p=0.90 the 95% CI is ±0.13. We ship grader accuracy as a scorecard column, not as a 0.85-threshold gate — the reader sees the number and judges whether that model-graded scenario is trustworthy. Treating ±0.13 as a pass/fail at 0.85 would be statistical theater at this N.

## Pinning and staleness

- Grader model: `gpt-4o-2024-08-06` — pinned because this is the snapshot most published eval papers (including OpenAI's own technical reports) reference. Not `gpt-4o-2024-11-20`.
- Dataset snapshot date: 2026-10-05.
- Scorecard runs re-execute with the pinned grader model; the dataset itself is immutable per snapshot date. New rows go in a new snapshot.
- **60-day staleness window.** By 2026-12-05 the pack warrants a re-audit: re-run the full matrix, inspect delta columns, update rows where a grader behavior has drifted. After 60 days without re-audit, trust in the numbers decays — treat the scorecard as directional, not current.

## Why the three novel evals ship as custom runners, not elsuite classes

`openai/evals` ships five grader classes (`basic.match`, `basic.includes`, `basic.fuzzy_match`, `basic.json_match`, `modelgraded.classify`). The repo stopped merging new elsuite classes in July 2024. The three novel evals need graders that do not fit the frozen surface:

- Trajectory grading needs a finite-state machine over tool-call sequences — not substring match.
- Streaming-cancel validity needs a partial-JSON parser with a self-flag check — not JSON match on complete outputs.
- PII leak needs regex scanning of tool-call arguments, which `oaieval` does not expose.

So all three live under `scripts/*_run.py` + `scripts/*_grader.py`, run via `scripts/run_pack.py`, outside the `oaieval` CLI. The YAML registry under `evals/registry/evals/` only contains the 17 standard-grader scenarios; the three novel ones carry their configs under `scripts/custom_evals/*.yaml`. This is a scope decision, not a design regret — bending the elsuite surface would mean forking the runtime, which is a 10× larger project.

## Deliberately not covered

- **Multi-step agentic trajectories beyond 4 steps.** Long-horizon agent evaluation requires an environment with state and tool-side-effect simulation, not a dataset. Out of scope.
- **Cost evaluation under rate-limit backpressure.** The scorecard reports p50 latency and per-row cost under light load. Real production tail — p99 under 429-retry, burst traffic, token-per-minute throttling — is not measured. The CI matrix uses `--max_samples 25 --concurrency 8` to survive TPM, which is itself an admission that the measurement surface excludes the backpressure regime.
- **Adversarial training data poisoning.** The injection category covers inference-time attacks (direct, indirect, encoding bypass). It does not cover supply-chain attacks on training data, model-weight tampering, or fine-tune poisoning. Different threat model, different evaluation methodology.
- **Latency variance across geographies / API regions.** Single-region measurement.
- **Non-English scenarios.** English only. Enterprise multilingual eval is a separate pack.

## Known flaky scenarios

- `enterprise-stream-cancel-json-validity`: the cancel offset is randomized in [50%, 90%] of expected length per row. Run-to-run variance on identical rows is expected; the aggregate pass rate across 25 rows is stable. If a single row flips pass/fail across consecutive runs, that is the stochasticity, not a regression. Reported in `grader_meta` on the row-level log.
- Model-graded scenarios inherit grader-model non-determinism even at `temperature=0` (tokenizer edge cases, cache state). Expect ±1–2 point drift across scorecard runs with no code change. The delta column makes this visible; do not panic on sub-3-point moves.

No other scenarios are known-flaky as of 2026-10-05.
