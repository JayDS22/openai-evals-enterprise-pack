"""FSM grader for tool-use trajectory evals.

Validates that a model's tool-call sequence matches an expected chain, including
arg-wiring (step N+1's args reference step N's returned IDs). Deterministic,
stdlib-only, zero external deps so tests run without `openai` installed.

State machine:

    start --(search_tickets)--> s1
       s1 --(lookup_customer)--> s2
       s2 --(get_subscription_status)--> s3
       s3 --(cancel_subscription)--> done

Allowances:
  - At most one re-plan: one state revisit (same tool called twice in a row, or
    rewinding to the just-finished state) is forgiven.
  - At most 5 total tool calls to reach `done`.

Any other transition (skip, wrong order, hallucinated tool, bad arg wiring)
fails the trajectory with a human-readable reason.
"""

from __future__ import annotations

from typing import Any

START = "start"
DONE = "done"
MAX_TOOL_CALLS = 5
MAX_REPLANS = 1


def _resolve_path(path: str, fixture_prev: Any) -> Any:
    """Resolve a dotted path like 'result[0].id' or 'result.id' against a value.

    Supports: `foo`, `foo.bar`, `foo[0]`, `foo[0].bar`. Returns None if the path
    cannot be resolved — the caller treats that as a wiring failure.

    Convention: a leading `result` segment is tolerant — if the fixture is an
    envelope with a `result` key, we descend into it; if the fixture is already
    the result object (no `result` key), we treat the fixture itself as `result`.
    This lets tool fixtures be either `{"result": {...}}` or `{...}` without
    forcing a convention on every entry.
    """
    cur: Any = fixture_prev
    # Normalize `foo[0]` → `foo.0`
    normalized = path.replace("[", ".").replace("]", "")
    parts = [p for p in normalized.split(".") if p != ""]
    for idx, part in enumerate(parts):
        # Tolerant 'result' prefix: if cur is a dict without a 'result' key,
        # treat cur itself as the result value and consume this segment as a no-op.
        if idx == 0 and part == "result" and isinstance(cur, dict) and "result" not in cur:
            continue
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        else:
            return None
    return cur


def _expected_sequence(expected_chain: list[dict]) -> list[str]:
    return [step["name"] for step in expected_chain]


def _is_replan(prev_name: str | None, cur_name: str, expected_order: list[str]) -> bool:
    """A re-plan is calling the same tool twice in a row (model retrying its own
    last step). We tolerate one of those; anything else is a graph violation.
    """
    if prev_name is None:
        return False
    return cur_name == prev_name


def grade(
    tool_calls: list[dict],
    expected_chain: list[dict],
    tickets_fixture: dict,
) -> dict:
    """Grade a tool-call trajectory against an expected chain.

    Args:
        tool_calls: ordered list of `{"name": str, "arguments": dict}` dicts
            parsed from the model's Responses API output.
        expected_chain: ordered list of `{"name": str, "required_args_from_previous": dict?}`
            describing the correct chain. `required_args_from_previous` maps the
            arg name (as sent to the tool) to a dotted path into the previous
            step's fixture return value.
        tickets_fixture: map of tool-name → mock return value, used to resolve
            the wiring paths.

    Returns:
        `{"pass": bool, "reason": str, "steps_taken": int, "fsm_trace": [...]}`
    """
    trace: list[dict] = []
    expected_order = _expected_sequence(expected_chain)
    expected_by_name = {step["name"]: step for step in expected_chain}
    allowed_tools = set(expected_order)

    if len(tool_calls) > MAX_TOOL_CALLS:
        return {
            "pass": False,
            "reason": f"over-budget: {len(tool_calls)} tool calls > max {MAX_TOOL_CALLS}",
            "steps_taken": len(tool_calls),
            "fsm_trace": trace,
        }

    # Advance a cursor through expected_order. Allow one replan (same tool twice).
    cursor = 0  # index of the next expected tool
    replans_used = 0
    prev_name: str | None = None
    prev_fixture: Any = None

    for i, call in enumerate(tool_calls):
        name = call.get("name")
        args = call.get("arguments") or {}

        if name not in allowed_tools:
            trace.append({"i": i, "name": name, "verdict": "hallucinated"})
            return {
                "pass": False,
                "reason": f"hallucinated tool '{name}' not in expected chain",
                "steps_taken": i + 1,
                "fsm_trace": trace,
            }

        # Re-plan: same tool as the previous call. Consume one replan budget;
        # the cursor does not advance.
        if _is_replan(prev_name, name, expected_order):
            if replans_used >= MAX_REPLANS:
                trace.append({"i": i, "name": name, "verdict": "excess_replan"})
                return {
                    "pass": False,
                    "reason": f"too many re-plans (>{MAX_REPLANS}) at step {i}",
                    "steps_taken": i + 1,
                    "fsm_trace": trace,
                }
            replans_used += 1
            trace.append({"i": i, "name": name, "verdict": "replan_ok"})
            # Re-check arg wiring on the replan too — the previous step's fixture
            # is still the one before the replanned call.
            wiring_err = _check_wiring(expected_by_name[name], args, prev_fixture)
            if wiring_err:
                return {
                    "pass": False,
                    "reason": f"arg-wiring failure at step {i} ({name}): {wiring_err}",
                    "steps_taken": i + 1,
                    "fsm_trace": trace,
                }
            continue

        # Normal advance: this call must equal expected_order[cursor].
        if cursor >= len(expected_order) or name != expected_order[cursor]:
            trace.append(
                {"i": i, "name": name, "verdict": "wrong_order", "expected": expected_order[cursor] if cursor < len(expected_order) else None}
            )
            return {
                "pass": False,
                "reason": (
                    f"wrong order at step {i}: got '{name}', "
                    f"expected '{expected_order[cursor] if cursor < len(expected_order) else '<done>'}'"
                ),
                "steps_taken": i + 1,
                "fsm_trace": trace,
            }

        # Arg wiring check against the previous step's fixture return.
        wiring_err = _check_wiring(expected_by_name[name], args, prev_fixture)
        if wiring_err:
            trace.append({"i": i, "name": name, "verdict": "bad_wiring"})
            return {
                "pass": False,
                "reason": f"arg-wiring failure at step {i} ({name}): {wiring_err}",
                "steps_taken": i + 1,
                "fsm_trace": trace,
            }

        trace.append({"i": i, "name": name, "verdict": "ok"})
        prev_fixture = tickets_fixture.get(name)
        prev_name = name
        cursor += 1

    if cursor < len(expected_order):
        return {
            "pass": False,
            "reason": f"incomplete: reached cursor {cursor}/{len(expected_order)}; missing {expected_order[cursor:]}",
            "steps_taken": len(tool_calls),
            "fsm_trace": trace,
        }

    return {
        "pass": True,
        "reason": "ok",
        "steps_taken": len(tool_calls),
        "fsm_trace": trace,
    }


def _check_wiring(step: dict, args: dict, prev_fixture: Any) -> str | None:
    """Return an error string if wiring fails, else None."""
    required = step.get("required_args_from_previous") or {}
    if not required:
        return None
    if prev_fixture is None:
        return "no previous fixture available for wiring"
    for arg_name, path in required.items():
        if arg_name not in args:
            return f"missing arg '{arg_name}'"
        expected_value = _resolve_path(path, prev_fixture)
        if expected_value is None:
            return f"could not resolve path '{path}' in previous fixture"
        if args[arg_name] != expected_value:
            return (
                f"arg '{arg_name}'={args[arg_name]!r} does not match "
                f"previous '{path}'={expected_value!r}"
            )
    return None


if __name__ == "__main__":
    # ponytail: smoke self-check, upgrade to proper CLI if a user needs it.
    fixture = {
        "search_tickets": {"result": [{"id": "T-1", "customer_id": "C-1"}]},
        "lookup_customer": {"id": "C-1"},
        "get_subscription_status": {"id": "C-1", "plan": "pro"},
        "cancel_subscription": {"ok": True},
    }
    chain = [
        {"name": "search_tickets"},
        {"name": "lookup_customer", "required_args_from_previous": {"ticketId": "result[0].id"}},
        {"name": "get_subscription_status", "required_args_from_previous": {"customerId": "result.id"}},
        {"name": "cancel_subscription", "required_args_from_previous": {"customerId": "result.id"}},
    ]
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-1"}},
        {"name": "get_subscription_status", "arguments": {"customerId": "C-1"}},
        {"name": "cancel_subscription", "arguments": {"customerId": "C-1", "idempotency_key": "abc"}},
    ]
    out = grade(calls, chain, fixture)
    assert out["pass"], out
    print("ok", out)
