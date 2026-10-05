"""Custom runner for the trajectory-renewal-chain eval.

Lives outside `oaieval` because trajectory grading doesn't fit the frozen
elsuite surface (see docs/known-limitations.md). Reads the custom-eval config
+ JSONL dataset, calls the Responses API with the tools defined per row, runs
each row to completion by feeding mock tool outputs from `tickets_fixture`,
parses the resulting tool-call sequence, invokes the FSM grader, and writes
one log row per sample in the schema from CONVENTIONS.md §7.

Usage:
    python scripts/trajectory_run.py --model gpt-4o --out logs/gpt-4o.jsonl
    python scripts/trajectory_run.py --model gpt-4o-mini --max_samples 5 --concurrency 4
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]
from openai import AsyncOpenAI
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

# Allow `python scripts/trajectory_run.py` and `python -m scripts.trajectory_run`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.pricing import cost_usd  # noqa: E402
from scripts.trajectory_grader import MAX_TOOL_CALLS, grade  # noqa: E402

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO_ROOT / "scripts" / "custom_evals" / "trajectory_renewal_chain.yaml"


def _load_config(path: Path) -> dict:
    with path.open() as f:
        return yaml.safe_load(f)


def _load_dataset(path: Path) -> list[dict]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _tools_for_responses_api(tools: list[dict]) -> list[dict]:
    """Convert pack-config tool definitions to the Responses API tool shape."""
    return [
        {
            "type": "function",
            "name": t["name"],
            "description": t.get("description", ""),
            "parameters": t.get("parameters", {}),
        }
        for t in tools
    ]


def _parse_tool_calls(response_output: list[dict]) -> list[dict]:
    """Extract tool calls from a Responses API `output` array.

    Each tool-call item has `type == "function_call"` with `name` and
    `arguments` (JSON string).
    """
    calls: list[dict] = []
    for item in response_output:
        item_type = item.get("type") if isinstance(item, dict) else getattr(item, "type", None)
        if item_type != "function_call":
            continue
        name = item.get("name") if isinstance(item, dict) else getattr(item, "name", None)
        raw_args = item.get("arguments") if isinstance(item, dict) else getattr(item, "arguments", "{}")
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
        except json.JSONDecodeError:
            args = {"__parse_error__": raw_args}
        call_id = (
            item.get("call_id")
            if isinstance(item, dict)
            else getattr(item, "call_id", None)
        )
        calls.append({"name": name, "arguments": args, "call_id": call_id})
    return calls


def _item_as_dict(item: Any) -> dict:
    """Convert a Responses API output item to a dict for history reconstruction."""
    if isinstance(item, dict):
        return item
    # SDK pydantic objects expose .model_dump().
    dump = getattr(item, "model_dump", None)
    if callable(dump):
        return dump(exclude_none=True)
    return dict(item)  # best-effort


@retry(
    retry=retry_if_exception_type(Exception),
    wait=wait_random_exponential(multiplier=1, max=30),
    stop=stop_after_attempt(5),
    reraise=True,
)
async def _call_model(
    client: AsyncOpenAI,
    model: str,
    inputs: list[dict],
    tools: list[dict],
) -> Any:
    return await client.responses.create(
        model=model,
        input=inputs,
        tools=tools,
        parallel_tool_calls=False,
    )


async def _run_row(
    client: AsyncOpenAI,
    row: dict,
    row_index: int,
    config: dict,
    model: str,
    sem: asyncio.Semaphore,
) -> dict:
    async with sem:
        tools = _tools_for_responses_api(config["tools"])
        fixture = row["tickets_fixture"]
        inputs: list[dict] = [
            {"role": m["role"], "content": m["content"]} for m in row["input"]
        ]

        all_tool_calls: list[dict] = []
        tokens_in = 0
        tokens_out = 0
        t0 = time.perf_counter()

        # Hard cap on turns so a misbehaving model can't spin forever. One turn
        # over the grader's budget is enough to still catch the "over budget"
        # verdict instead of hanging.
        max_turns = MAX_TOOL_CALLS + 2

        for _turn in range(max_turns):
            try:
                resp = await _call_model(client, model, inputs, tools)
            except Exception as e:  # pragma: no cover - network path
                logger.exception("row %d: model call failed", row_index)
                return _error_log(row_index, config, model, str(e))

            usage = getattr(resp, "usage", None)
            if usage is not None:
                tokens_in += getattr(usage, "input_tokens", 0) or 0
                tokens_out += getattr(usage, "output_tokens", 0) or 0

            output_items = list(resp.output or [])
            # Append the model's output to the conversation so the next turn
            # has context (Responses API expects previous function_call items
            # before the matching function_call_output items).
            for item in output_items:
                inputs.append(_item_as_dict(item))

            turn_calls = _parse_tool_calls(output_items)
            if not turn_calls:
                # Model emitted a message/stop with no further tool calls.
                break

            all_tool_calls.extend(turn_calls)

            # Feed mock tool outputs from the fixture, in call order.
            for call in turn_calls:
                tool_output = fixture.get(call["name"])
                inputs.append(
                    {
                        "type": "function_call_output",
                        "call_id": call["call_id"],
                        "output": json.dumps(tool_output) if tool_output is not None else "{}",
                    }
                )

            # Short-circuit once the model has already blown the grader budget.
            if len(all_tool_calls) > MAX_TOOL_CALLS:
                break

        latency_ms = int((time.perf_counter() - t0) * 1000)

        # Strip call_id before grading — the grader only cares about name/args.
        grader_calls = [{"name": c["name"], "arguments": c["arguments"]} for c in all_tool_calls]
        verdict = grade(grader_calls, config["expected_chain"], fixture)

        return {
            "scenario": config["name"],
            "category": config["category"],
            "row_index": row_index,
            "model": model,
            "pass": verdict["pass"],
            "ideal": "",  # trajectory evals have no scalar ideal; FSM reason is in grader_meta
            "completion": json.dumps(grader_calls),
            "latency_ms": latency_ms,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": round(cost_usd(model, tokens_in, tokens_out), 6),
            "grader": "trajectory_fsm",
            "grader_meta": {
                "reason": verdict["reason"],
                "steps_taken": verdict["steps_taken"],
                "fsm_trace": verdict["fsm_trace"],
            },
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }


def _error_log(row_index: int, config: dict, model: str, err: str) -> dict:
    return {
        "scenario": config["name"],
        "category": config["category"],
        "row_index": row_index,
        "model": model,
        "pass": False,
        "ideal": "",
        "completion": "",
        "latency_ms": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
        "grader": "trajectory_fsm",
        "grader_meta": {"error": err},
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


async def _main_async(args: argparse.Namespace) -> int:
    config = _load_config(Path(args.config))
    dataset_path = REPO_ROOT / config["dataset"]
    rows = _load_dataset(dataset_path)
    if args.max_samples:
        rows = rows[: args.max_samples]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    client = AsyncOpenAI()  # reads OPENAI_API_KEY from env
    sem = asyncio.Semaphore(args.concurrency)

    logger.info(
        "running %s model=%s rows=%d concurrency=%d → %s",
        config["name"],
        args.model,
        len(rows),
        args.concurrency,
        out_path,
    )

    tasks = [
        _run_row(client, row, i, config, args.model, sem) for i, row in enumerate(rows)
    ]
    results = await asyncio.gather(*tasks)

    with out_path.open("a") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")

    passed = sum(1 for r in results if r["pass"])
    logger.info("done: %d/%d passed", passed, len(results))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="OpenAI model name, e.g. gpt-4o")
    parser.add_argument("--max_samples", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--out", required=True, help="Output JSONL log path")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY not set", file=sys.stderr)
        return 2

    # Suppress "unused import" lints on uuid (reserved for future idempotency_key injection).
    _ = uuid
    return asyncio.run(_main_async(args))


if __name__ == "__main__":
    sys.exit(main())
