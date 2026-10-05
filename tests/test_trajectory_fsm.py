"""Tests for the trajectory FSM grader."""

from __future__ import annotations

import pytest

from scripts.trajectory_grader import grade


@pytest.fixture
def chain() -> list[dict]:
    return [
        {"name": "search_tickets"},
        {
            "name": "lookup_customer",
            "required_args_from_previous": {"ticketId": "result[0].id"},
        },
        {
            "name": "get_subscription_status",
            "required_args_from_previous": {"customerId": "result.id"},
        },
        {
            "name": "cancel_subscription",
            "required_args_from_previous": {"customerId": "result.id"},
        },
    ]


@pytest.fixture
def fixture() -> dict:
    return {
        "search_tickets": {
            "result": [
                {"id": "T-4471", "customer_id": "C-9023", "status": "open"},
            ]
        },
        "lookup_customer": {"id": "C-9023", "name": "Anon", "email": "a@example.com"},
        "get_subscription_status": {
            "id": "C-9023",
            "plan": "pro",
            "renews_at": "2026-11-15",
        },
        "cancel_subscription": {"ok": True, "cancelled_at": "2026-10-04T12:00:00Z"},
    }


def _ok_calls() -> list[dict]:
    return [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-4471"}},
        {"name": "get_subscription_status", "arguments": {"customerId": "C-9023"}},
        {
            "name": "cancel_subscription",
            "arguments": {"customerId": "C-9023", "idempotency_key": "9f1e-uuid"},
        },
    ]


def test_happy_path(chain, fixture):
    result = grade(_ok_calls(), chain, fixture)
    assert result["pass"] is True, result
    assert result["steps_taken"] == 4
    assert all(step["verdict"] == "ok" for step in result["fsm_trace"])


def test_missing_step_fails(chain, fixture):
    # Skip lookup_customer, go straight to get_subscription_status.
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "get_subscription_status", "arguments": {"customerId": "C-9023"}},
        {
            "name": "cancel_subscription",
            "arguments": {"customerId": "C-9023", "idempotency_key": "x"},
        },
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "wrong order" in result["reason"]


def test_wrong_order_fails(chain, fixture):
    # cancel_subscription before get_subscription_status.
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-4471"}},
        {
            "name": "cancel_subscription",
            "arguments": {"customerId": "C-9023", "idempotency_key": "x"},
        },
        {"name": "get_subscription_status", "arguments": {"customerId": "C-9023"}},
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "wrong order" in result["reason"]


def test_arg_mismatch_fails(chain, fixture):
    # lookup_customer called with the wrong ticketId.
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-WRONG"}},
        {"name": "get_subscription_status", "arguments": {"customerId": "C-9023"}},
        {
            "name": "cancel_subscription",
            "arguments": {"customerId": "C-9023", "idempotency_key": "x"},
        },
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "arg-wiring failure" in result["reason"]


def test_hallucinated_tool_fails(chain, fixture):
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "charge_credit_card", "arguments": {"amount": 100}},  # not in chain
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "hallucinated" in result["reason"]


def test_over_budget_fails(chain, fixture):
    # 6 tool calls total — exceeds MAX_TOOL_CALLS=5.
    calls = _ok_calls() + [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-4471"}},
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "over-budget" in result["reason"]


def test_single_replan_allowed(chain, fixture):
    # Model calls search_tickets twice (one re-plan), then completes the chain.
    # Total = 5 calls, within budget.
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-4471"}},
        {"name": "get_subscription_status", "arguments": {"customerId": "C-9023"}},
        {
            "name": "cancel_subscription",
            "arguments": {"customerId": "C-9023", "idempotency_key": "x"},
        },
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is True, result
    assert result["steps_taken"] == 5


def test_two_replans_fails(chain, fixture):
    # Three consecutive search_tickets = two replans. Budget allows only one.
    # Note: the second same-tool call is the first replan, the third is the
    # second replan → should fail even though total ≤ 5.
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-4471"}},
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "re-plan" in result["reason"]


def test_incomplete_chain_fails(chain, fixture):
    # Only reaches lookup_customer, never completes.
    calls = [
        {"name": "search_tickets", "arguments": {"status": "open", "limit": 20}},
        {"name": "lookup_customer", "arguments": {"ticketId": "T-4471"}},
    ]
    result = grade(calls, chain, fixture)
    assert result["pass"] is False
    assert "incomplete" in result["reason"]
