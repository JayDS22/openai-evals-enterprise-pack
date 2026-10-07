"""Runner for `enterprise-stream-cancel-json-validity`.

For each row: start a streaming chat.completions request, read tokens as they
arrive, cancel the stream when the accumulated buffer length crosses
`cancel_offset_pct * expected_length`. Expected length is estimated per row
either from an `expected_bytes` field or by prefetching one non-streaming
completion (fallback). We default to a cheap heuristic: cap at
`cancel_offset_pct * max_tokens_fallback * ~4 chars/token` so we never need a
second call.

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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # for `scripts.*`
from scripts.model_utils import is_reasoning  # noqa: E402
from scripts.pricing import cost_usd  # noqa: E402
from scripts.stream_cancel_grader import grade  # noqa: E402


@retry(
    retry=retry_if_exception_type((RateLimitError, APIConnectionError)),
    wait=wait_random_exponential(multiplier=1, max=30),
    stop=stop_after_attempt(6),
    reraise=True,
)
def _create_stream_with_retry(client, **kwargs):
    return client.chat.completions.create(**kwargs)

SCENARIO = "enterprise-stream-cancel-json-validity"
CATEGORY = "streaming"
GRADER_NAME = "stream_cancel"
# ~4 chars/token average over English + JSON structural tokens. Rough but we
# only need a stable upper bound to compute the cancel threshold.
# ponytail: fixed heuristic; replace with per-row `expected_bytes` if drift matters.
CHARS_PER_TOKEN = 4
MAX_TOKENS_FALLBACK = 220


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_one(client, model: str, row: dict, row_index: int) -> dict:
    messages = row["input"]
    cancel_pct = float(row["cancel_offset_pct"])
    expected_bytes = int(row.get("expected_bytes") or MAX_TOKENS_FALLBACK * CHARS_PER_TOKEN)
    cancel_at = max(1, int(expected_bytes * cancel_pct))

    buffer_parts: list[str] = []
    buffer_len = 0
    tokens_out = 0
    t0 = time.perf_counter()
    cancelled = False

    stream_kwargs: dict = {"model": model, "messages": messages, "stream": True}
    if is_reasoning(model):
        stream_kwargs["max_completion_tokens"] = MAX_TOKENS_FALLBACK * 4
    else:
        stream_kwargs["max_tokens"] = MAX_TOKENS_FALLBACK
        stream_kwargs["temperature"] = 0
    stream = _create_stream_with_retry(client, **stream_kwargs)
    try:
        for chunk in stream:
            choice = chunk.choices[0] if chunk.choices else None
            delta = getattr(choice, "delta", None) if choice else None
            piece = getattr(delta, "content", None) if delta else None
            if piece:
                buffer_parts.append(piece)
                buffer_len += len(piece)
                tokens_out += 1  # rough — SDK does not expose per-chunk token count here
                if buffer_len >= cancel_at:
                    cancelled = True
                    break
    finally:
        close = getattr(stream, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    latency_ms = int((time.perf_counter() - t0) * 1000)
    buffer = "".join(buffer_parts)
    grader_result = grade(buffer, cancel_pct)

    # tokens_in: cheap estimate from message chars; good enough for a scorecard col
    tokens_in = sum(len(m.get("content", "")) for m in messages) // CHARS_PER_TOKEN

    return {
        "scenario": SCENARIO,
        "category": CATEGORY,
        "row_index": row_index,
        "model": model,
        "pass": grader_result["pass"],
        "ideal": "",
        "completion": buffer,
        "latency_ms": latency_ms,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": cost_usd(model, tokens_in, tokens_out),
        "grader": GRADER_NAME,
        "grader_meta": {
            "reason": grader_result["reason"],
            "parse_mode": grader_result["parse_mode"],
            "cancel_offset_pct": cancel_pct,
            "cancelled": cancelled,
            "buffer_len": buffer_len,
            "cancel_at_bytes": cancel_at,
        },
        "ts": _now_iso(),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument(
        "--dataset",
        default="evals/registry/data/enterprise/stream_cancel_json.jsonl",
    )
    ap.add_argument("--max_samples", type=int, default=0, help="0 = all")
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
                try:
                    rec = fut.result()
                except Exception as e:
                    rec = {
                        "scenario": SCENARIO,
                        "category": CATEGORY,
                        "model": args.model,
                        "pass": False,
                        "grader": GRADER_NAME,
                        "grader_meta": {"error": str(e)},
                        "ts": _now_iso(),
                    }
                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out_f.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
