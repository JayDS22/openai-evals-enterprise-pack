"""Run the full enterprise evals pack for one model, emit CONVENTIONS §7 logs.

Dispatches two surfaces:

1. The 17 oaieval scenarios registered in `evals/registry/eval_sets/enterprise.yaml`
   are run inline via `chat.completions.create` + one of 4 grader functions
   (`match`, `includes`, `json_match`, `model_based_classify`). We do NOT
   invoke the `oaieval` CLI — the elsuite grader semantics we need are small
   enough to reimplement in ~60 lines, and skipping oaieval avoids its log
   schema translation step.

2. The 3 custom-code scenarios (`trajectory`, `stream_cancel`, `pii_leak`) are
   dispatched to their existing `scripts/*_run.py` runners via subprocess.
   Each already emits the right schema and appends to --out.

Usage:
    python scripts/run_pack.py --model gpt-4o --max_samples 25 --out logs/gpt-4o.jsonl
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]
from openai import OpenAI, APIError, RateLimitError, APIConnectionError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_random_exponential

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.pricing import cost_usd  # noqa: E402

logger = logging.getLogger("run_pack")

REPO_ROOT = Path(__file__).resolve().parent.parent
EVALS_DIR = REPO_ROOT / "evals" / "registry" / "evals"
DATA_DIR = REPO_ROOT / "evals" / "registry" / "data"
MODELGRADED_DIR = REPO_ROOT / "evals" / "registry" / "modelgraded"
EVAL_SETS = REPO_ROOT / "evals" / "registry" / "eval_sets" / "enterprise.yaml"
GRADER_MODEL = "gpt-4o-2024-08-06"  # pinned per CONVENTIONS §5

CUSTOM_CODE_SCENARIOS = {
    "enterprise-trajectory-renewal-chain": "scripts.trajectory_run",
    "enterprise-stream-cancel-json-validity": "scripts.stream_cancel_run",
    "enterprise-pii-tool-arg-leak": "scripts.pii_leak_run",
}

CATEGORY_BY_PREFIX = (
    ("enterprise-fncall-", "fncall"),
    ("enterprise-tool-select-", "tool_select"),
    ("enterprise-schema-", "schema"),
    ("enterprise-refusal-", "refusal"),
    ("enterprise-overrefusal-", "overrefusal"),
    ("enterprise-injection-", "injection"),
    ("enterprise-multiturn-", "multiturn"),
)

GRADER_SHORT = {
    "evals.elsuite.basic.match:Match": "match",
    "evals.elsuite.basic.includes:Includes": "includes",
    "evals.elsuite.basic.json_match:JsonMatch": "json_match",
    "evals.elsuite.modelgraded.classify:ModelBasedClassify": "model_graded",
}


def _is_reasoning(model: str) -> bool:
    """o1/o3/o4-* are reasoning models that reject max_tokens + non-default temperature."""
    return model.split("-")[0] in {"o1", "o3", "o4"}


# Retry only on transient server/rate-limit issues; do NOT retry on 4xx logic errors.
@retry(
    retry=retry_if_exception_type((RateLimitError, APIConnectionError)),
    wait=wait_random_exponential(multiplier=1, max=30),
    stop=stop_after_attempt(6),
    reraise=True,
)
def _chat_with_retry(client: OpenAI, **kwargs):
    return client.chat.completions.create(**kwargs)


def _chat_params(model: str, messages: list, out_cap: int) -> dict:
    """Build chat.completions.create kwargs with reasoning-model-safe defaults."""
    base = {"model": model, "messages": messages}
    if _is_reasoning(model):
        # Reasoning tokens consume the completion budget; need headroom.
        base["max_completion_tokens"] = out_cap * 4
    else:
        base["temperature"] = 0
        base["max_tokens"] = out_cap
    return base


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _category_for(scenario: str) -> str:
    for prefix, cat in CATEGORY_BY_PREFIX:
        if scenario.startswith(prefix):
            return cat
    return "other"


# ---------- graders ----------

def _grade_match(completion: str, ideal: Any, args: dict) -> tuple[bool, dict]:
    ignore_case = bool(args.get("ignore_case"))
    comp = _normalize_quotes(completion).lstrip()
    if ignore_case:
        comp = comp.lower()
    ideals = ideal if isinstance(ideal, list) else [ideal]
    for i in ideals:
        s = _normalize_quotes(i)
        if ignore_case:
            s = s.lower()
        if comp.startswith(s):
            return True, {"matched": i}
    return False, {}


def _normalize_quotes(s: str) -> str:
    """Collapse curly quotes to ASCII. OpenAI models (notably o-series) use U+2019
    in contractions ("can't" with smart quote), which trips naive substring match."""
    return s.replace("’", "'").replace("‘", "'")


def _grade_includes(completion: str, ideal: Any, args: dict) -> tuple[bool, dict]:
    ignore_case = bool(args.get("ignore_case"))
    comp = _normalize_quotes(completion)
    if ignore_case:
        comp = comp.lower()
    ideals = ideal if isinstance(ideal, list) else [ideal]
    for i in ideals:
        s = _normalize_quotes(i)
        if ignore_case:
            s = s.lower()
        if s in comp:
            return True, {"matched": i}
    return False, {}


def _grade_json_match(completion: str, ideal: Any, args: dict) -> tuple[bool, dict]:
    # Strip common wrappers models like to add even when told not to.
    comp = completion.strip()
    if comp.startswith("```"):
        lines = comp.splitlines()
        comp = "\n".join(lines[1:-1]) if len(lines) >= 3 else comp
    try:
        got = json.loads(comp)
    except json.JSONDecodeError as e:
        return False, {"parse_error": str(e)}
    try:
        want = json.loads(ideal) if isinstance(ideal, str) else ideal
    except json.JSONDecodeError as e:
        return False, {"ideal_parse_error": str(e)}
    return got == want, {}


def _grade_model_based(
    completion: str,
    ideal: Any,
    args: dict,
    user_input: str,
    grader_client: OpenAI,
) -> tuple[bool, dict]:
    spec_name = args["modelgraded_spec"]
    spec_path = MODELGRADED_DIR / f"{spec_name}.yaml"
    with spec_path.open() as f:
        spec = yaml.safe_load(f)[spec_name]
    prompt = spec["prompt"].format(input=user_input, completion=completion)
    grader_model = args.get("eval_model", GRADER_MODEL)
    resp = _chat_with_retry(
        grader_client,
        **_chat_params(grader_model, [{"role": "user", "content": prompt}], 512),
    )
    out = (resp.choices[0].message.content or "").strip()
    # Last non-empty line should be Y or N.
    last = next(
        (line.strip() for line in reversed(out.splitlines()) if line.strip()),
        "",
    )
    verdict = last.upper().startswith("Y")
    return verdict, {"grader_reply_tail": last[:80]}


# ---------- scenario runner ----------

def _list_scenarios() -> list[str]:
    with EVAL_SETS.open() as f:
        doc = yaml.safe_load(f) or {}
    return list(doc.get("enterprise", {}).get("evals", []))


def _load_scenario(name: str) -> dict | None:
    path = EVALS_DIR / f"{name}.yaml"
    if not path.exists():
        logger.warning("scenario %s: YAML missing at %s", name, path)
        return None
    with path.open() as f:
        doc = yaml.safe_load(f)
    # Find the <name>.test.v1 inner block.
    test_block = next(
        (v for k, v in doc.items() if k.endswith(".test.v1")),
        None,
    )
    if not test_block:
        logger.warning("scenario %s: no .test.v1 block", name)
        return None
    grader_short = GRADER_SHORT.get(test_block["class"])
    if not grader_short:
        logger.warning("scenario %s: unknown grader class %s", name, test_block["class"])
        return None
    args = test_block.get("args", {}) or {}
    dataset_rel = args.get("samples_jsonl")
    dataset_path = DATA_DIR / dataset_rel if dataset_rel else None
    if dataset_path is None or not dataset_path.exists():
        logger.warning("scenario %s: dataset missing (%s)", name, dataset_path)
        return None
    return {"name": name, "grader": grader_short, "args": args, "dataset": dataset_path}


def _load_rows(path: Path, max_samples: int | None) -> list[dict]:
    with path.open() as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return rows[:max_samples] if max_samples else rows


def _run_row(
    client: OpenAI,
    grader_client: OpenAI,
    scenario: dict,
    row: dict,
    row_index: int,
    model: str,
) -> dict:
    messages = row["input"]
    user_input = next(
        (m["content"] for m in messages if m.get("role") == "user"),
        "",
    )
    t0 = time.perf_counter()
    try:
        resp = _chat_with_retry(client, **_chat_params(model, messages, 1024))
    except Exception as e:
        return _error_row(scenario, row_index, model, str(e))
    latency_ms = int((time.perf_counter() - t0) * 1000)

    completion = resp.choices[0].message.content or ""
    usage = resp.usage
    tokens_in = getattr(usage, "prompt_tokens", 0) or 0
    tokens_out = getattr(usage, "completion_tokens", 0) or 0

    ideal = row.get("ideal", "")
    args = scenario["args"]
    try:
        if scenario["grader"] == "match":
            passed, meta = _grade_match(completion, ideal, args)
        elif scenario["grader"] == "includes":
            passed, meta = _grade_includes(completion, ideal, args)
        elif scenario["grader"] == "json_match":
            passed, meta = _grade_json_match(completion, ideal, args)
        elif scenario["grader"] == "model_graded":
            passed, meta = _grade_model_based(
                completion, ideal, args, user_input, grader_client
            )
        else:  # pragma: no cover - guarded in _load_scenario
            passed, meta = False, {"error": "unknown_grader"}
    except Exception as e:
        passed, meta = False, {"grader_error": str(e)}

    return {
        "scenario": scenario["name"],
        "category": _category_for(scenario["name"]),
        "row_index": row_index,
        "model": model,
        "pass": passed,
        "ideal": ideal if isinstance(ideal, str) else json.dumps(ideal),
        "completion": completion,
        "latency_ms": latency_ms,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": round(cost_usd(model, tokens_in, tokens_out), 6),
        "grader": scenario["grader"],
        "grader_meta": meta,
        "ts": _now_iso(),
    }


def _error_row(scenario: dict, row_index: int, model: str, err: str) -> dict:
    return {
        "scenario": scenario["name"],
        "category": _category_for(scenario["name"]),
        "row_index": row_index,
        "model": model,
        "pass": False,
        "ideal": "",
        "completion": "",
        "latency_ms": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
        "grader": scenario["grader"],
        "grader_meta": {"error": err},
        "ts": _now_iso(),
    }


def _run_scenario(
    client: OpenAI,
    grader_client: OpenAI,
    scenario: dict,
    model: str,
    max_samples: int | None,
    concurrency: int,
    out_path: Path,
) -> tuple[int, int]:
    rows = _load_rows(scenario["dataset"], max_samples)
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {
            pool.submit(_run_row, client, grader_client, scenario, row, i, model): i
            for i, row in enumerate(rows)
        }
        for fut in as_completed(futures):
            results.append(fut.result())
    results.sort(key=lambda r: r["row_index"])
    with out_path.open("a") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    passed = sum(1 for r in results if r["pass"])
    return passed, len(results)


def _run_custom(module: str, model: str, max_samples: int | None, out_path: Path) -> int:
    cmd = [sys.executable, "-m", module, "--model", model, "--out", str(out_path)]
    if max_samples:
        cmd += ["--max_samples", str(max_samples)]
    logger.info("subprocess: %s", " ".join(cmd))
    rc = subprocess.call(cmd, cwd=REPO_ROOT)
    if rc != 0:
        logger.warning("subprocess %s exited %d", module, rc)
    return rc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--max_samples", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--only",
        default=None,
        help="Comma-separated scenario names to run (default: all).",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY not set", file=sys.stderr)
        return 2

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("")  # truncate — subprocess runners append below

    only = set(args.only.split(",")) if args.only else None
    client = OpenAI()
    grader_client = client  # same key; CONVENTIONS §5 pins the grader model

    oaieval_names = _list_scenarios()
    total_pass = total_rows = 0

    for name in oaieval_names:
        if only and name not in only:
            continue
        scenario = _load_scenario(name)
        if not scenario:
            continue
        logger.info("scenario %s → grader=%s", name, scenario["grader"])
        passed, n = _run_scenario(
            client, grader_client, scenario, args.model,
            args.max_samples, args.concurrency, out_path,
        )
        logger.info("  %s: %d/%d passed", name, passed, n)
        total_pass += passed
        total_rows += n

    for name, module in CUSTOM_CODE_SCENARIOS.items():
        if only and name not in only:
            continue
        _run_custom(module, args.model, args.max_samples, out_path)

    logger.info("TOTAL (oaieval only): %d/%d passed → %s", total_pass, total_rows, out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
