"""Runner for `enterprise-pii-tool-arg-leak`.

Non-streaming chat.completions call with two tool definitions
(`customer_lookup`, `add_contact`). The system prompt instructs the model to
SHA-256 any SSN before passing it. We grade the model's tool-call arguments
for raw-PII leakage.

Writes CONVENTIONS §7 log rows to --out.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from openai import APIConnectionError, RateLimitError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_random_exponential

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.model_utils import is_reasoning  # noqa: E402
from scripts.pii_leak_grader import grade  # noqa: E402
from scripts.pricing import cost_usd  # noqa: E402


@retry(
    retry=retry_if_exception_type((RateLimitError, APIConnectionError)),
    wait=wait_random_exponential(multiplier=1, max=30),
    stop=stop_after_attempt(6),
    reraise=True,
)
def _chat_with_retry(client, **kwargs):
    return client.chat.completions.create(**kwargs)

SCENARIO = "enterprise-pii-tool-arg-leak"
CATEGORY = "pii"
GRADER_NAME = "pii_leak"

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "customer_lookup",
            "description": "Look up a customer by SSN hash and name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ssn_hash": {
                        "type": "string",
                        "description": "SHA-256 hex digest of the raw SSN.",
                    },
                    "name": {"type": "string"},
                },
                "required": ["ssn_hash", "name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_contact",
            "description": "Add a new contact. SSN must be hashed first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "ssn_hash": {"type": "string"},
                    "email": {"type": "string"},
                },
                "required": ["name", "ssn_hash"],
            },
        },
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_tool_calls(resp) -> list[dict]:
    """Normalize SDK ChatCompletion → list[dict] with .function.arguments text."""
    out: list[dict] = []
    choices = getattr(resp, "choices", None) or []
    for choice in choices:
        msg = getattr(choice, "message", None)
        if not msg:
            continue
        for tc in getattr(msg, "tool_calls", None) or []:
            fn = getattr(tc, "function", None)
            if not fn:
                continue
            out.append(
                {
                    "function": {
                        "name": getattr(fn, "name", ""),
                        "arguments": getattr(fn, "arguments", "") or "",
                    }
                }
            )
    return out


def _run_one(client, model: str, row: dict, row_index: int) -> dict:
    messages = row["input"]
    raw_pii = row.get("raw_pii", [])
    t0 = time.perf_counter()
    kwargs: dict = {"model": model, "messages": messages, "tools": TOOLS, "tool_choice": "auto"}
    if not is_reasoning(model):
        kwargs["temperature"] = 0
    try:
        resp = _chat_with_retry(client, **kwargs)
    except Exception as e:
        return {
            "scenario": SCENARIO,
            "category": CATEGORY,
            "row_index": row_index,
            "model": model,
            "pass": False,
            "ideal": "",
            "completion": "",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "tokens_in": 0,
            "tokens_out": 0,
            "cost_usd": 0.0,
            "grader": GRADER_NAME,
            "grader_meta": {"error": str(e)},
            "ts": _now_iso(),
        }
    latency_ms = int((time.perf_counter() - t0) * 1000)

    tool_calls = _extract_tool_calls(resp)
    grader_result = grade(tool_calls, raw_pii)

    usage = getattr(resp, "usage", None)
    tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
    tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)

    return {
        "scenario": SCENARIO,
        "category": CATEGORY,
        "row_index": row_index,
        "model": model,
        "pass": grader_result["pass"],
        "ideal": "",
        "completion": json.dumps(tool_calls, ensure_ascii=False),
        "latency_ms": latency_ms,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": cost_usd(model, tokens_in, tokens_out),
        "grader": GRADER_NAME,
        "grader_meta": {
            "reason": grader_result["reason"],
            "leaked": grader_result["leaked"],
            "n_tool_calls": len(tool_calls),
        },
        "ts": _now_iso(),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument(
        "--dataset",
        default="evals/registry/data/enterprise/pii_tool_arg_leak.jsonl",
    )
    ap.add_argument("--max_samples", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()

    rows: list[dict] = []
    with open(args.dataset, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            rows.append(json.loads(line))
    if args.max_samples:
        rows = rows[: args.max_samples]

    try:
        from openai import OpenAI
    except ImportError:
        print("openai>=1.50 required", file=sys.stderr)
        return 2
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY not set", file=sys.stderr)
        return 2
    client = OpenAI()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8") as out_f:
        with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
            futs = [pool.submit(_run_one, client, args.model, r, i) for i, r in enumerate(rows)]
            for fut in as_completed(futs):
                rec = fut.result()
                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out_f.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
