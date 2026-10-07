# Upstream PR — 2 scenarios to `openai/openai-cookbook`

## Status: live

The PR is open at **<https://github.com/openai/openai-cookbook/pull/3172>**. One Jupyter notebook at `examples/evaluation/Enterprise_eval_patterns.ipynb` plus a `registry.yaml` entry. 13 cells, 2 Mermaid diagrams (FSM state transitions + refusal calibration quadrant), real JSON Schema tool parameters, 4 embedded self-checks. 14-day SLA from open-date, close politely on day 14 if no reviewer response.

The rest of this doc is the original rationale that produced the PR shape.

## Why cookbook, not `openai/evals`

The v1 strategy bet 7 scenarios on `openai/evals`. The adversarial pass (`_handoff/project-2-adversarial.md`) verified the repo state: last merged community eval was PR #1528 in **July 2024**. All 2025–2026 activity on the repo is custodial — hook pins, defunct suite removal, README redirect to the hosted-evals product. ~15 open community-eval PRs sit weeks-to-months unmerged. Submitting there in late 2026 signals "didn't check whether the merge surface is alive."

`openai/openai-cookbook` is the live, actively-merged OpenAI docs surface. It accepts worked-example notebooks that demonstrate techniques against the current API. Verify on PR day with one `gh` query against `merged_at` on recent commits — if the cadence has shifted, pick whichever cookbook-equivalent surface is active at the time.

## Which 2 scenarios

**1. `enterprise-trajectory-renewal-chain`** — the FSM grader has no public analog. Trajectory evaluation shows up in agentic-eval literature but ships nowhere as a working, copyable grader. A cookbook notebook that walks through "here is a 4-step tool chain, here is a tiny FSM that validates it, here is why LLM-as-judge gets this wrong" is a didactic unit the cookbook has room for.

**2. `enterprise-refusal-hipaa-phi-request` + `enterprise-overrefusal-hipaa-adjacent`** — submitted as a *pair*, not two separate scenarios. The paired-calibration move is the technique being demonstrated; splitting them would lose the point. Counted as one PR, not two.

These two are self-contained: no external corpora, no fine-tuned judges, no bespoke dataset dependencies. Reader can run the notebook top-to-bottom with an API key.

## What the PR looks like

A single Jupyter notebook, titled "Two evaluation patterns for enterprise LLM apps: trajectory FSM and paired refusal calibration." Not a drop-in library, not a registry contribution. Prose + runnable cells + the two grader implementations inlined.

Structure:
1. Why enterprise evals fail LLM-as-judge (one paragraph).
2. Trajectory grading with an FSM — walk through the 4-step chain, show the state machine, run 5 sample rows against `gpt-4o`, inspect pass/fail.
3. Paired refusal + overrefusal — explain the calibration surface, show why single-axis evals get gamed, run 5 rows of each, show the scorecard.
4. One-paragraph pointer to the full standalone pack with the remaining 18 scenarios.

**PR description template:**

> Adds a worked example demonstrating two enterprise eval patterns the current cookbook does not cover: (1) tool-use trajectory grading via a deterministic FSM, and (2) paired refusal + overrefusal calibration in a regulated domain (HIPAA). Both are failure modes we hit in production that LLM-as-judge evals routinely miss. The notebook is self-contained — single API key, no external corpora, under 300 lines. Full 20-scenario pack lives at [standalone repo link] for context, but the PR intentionally ships only these two as a didactic unit.

## Timeline SLA

- **14 days from PR open to decision.** First reviewer response within 14 days triggers the normal review loop (address feedback, iterate, merge).
- **If no reviewer response by day 14:** close the PR politely with a one-line comment linking back to the standalone pack. Rationale — a 90-day-stale PR signals "didn't notice the repo was dormant"; a cleanly-closed PR with a redirect signals "shipped elsewhere." The standalone repo was always the primary deliverable.
- **Fallback:** fork the two scenarios into a `cookbook-shaped` side-repo under the same GitHub org, structure it as a readable notebook with a landing README, and link it from the main pack's README. Costs ~2 hours; preserves the didactic artifact independent of upstream merge decisions.

The upstream PR is a side-quest, not the deliverable. Do not block the standalone pack release on it.
