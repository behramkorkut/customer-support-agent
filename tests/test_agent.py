"""
Integration tests for the agent pipeline.

These tests verify that tools, hooks, and state management
work together correctly — the full pipeline EXCEPT the LLM call.

Why not test the full agent with Claude?
1. API calls cost money and are non-deterministic
2. Integration tests should be fast and repeatable
3. We tested the full agent manually with run_demo.py

What we DO test here:
- The complete flow: pre-hooks → tool execution → post-hooks → state update
- Multi-step scenarios matching exam scenarios
- Error propagation through the full pipeline
"""

import json

import pytest

from src.agent import execute_tool
from src.errors import ErrorCategory
from src.hooks import AgentState, run_post_hooks, run_pre_hooks


class TestFullPipeline:
    """
    End-to-end pipeline tests simulating what the agentic loop does,
    without the LLM. Each test replays a sequence of tool calls
    as Claude would make them.
    """

    def test_scenario_1_simple_refund_flow(self):
        """
        Exam Scenario 1: Standard damage replacement with photo evidence.
        Expected flow: get_customer → lookup_order → process_refund
        Agent should resolve directly without escalation.
        """
        state = AgentState()

        # Step 1: Verify customer
        hook_result = run_pre_hooks("get_customer", {"email": "alice.martin@email.com"}, state)
        assert hook_result is None  # No prerequisites for get_customer

        result = execute_tool("get_customer", {"email": "alice.martin@email.com"})
        assert result["is_error"] is False
        run_post_hooks("get_customer", {}, result, state)
        assert state.customer_verified is True

        # Step 2: Lookup order
        hook_result = run_pre_hooks("lookup_order", {"customer_id": "CUST-001"}, state)
        assert hook_result is None  # Customer is verified

        result = execute_tool("lookup_order", {"customer_id": "CUST-001", "order_id": "ORD-1001"})
        # Handle transient error possibility
        if result.get("is_error") and result.get("error", {}).get("error_category") == "transient":
            pytest.skip("Random transient error — rerun")
        assert result["is_error"] is False
        assert result["data"]["is_damaged"] is True
        run_post_hooks("lookup_order", {"order_id": "ORD-1001"}, result, state)

        # Step 3: Process refund (under $500 — should succeed)
        hook_result = run_pre_hooks(
            "process_refund",
            {"amount": 89.99, "customer_id": "CUST-001", "order_id": "ORD-1001"},
            state,
        )
        assert hook_result is None  # Both prerequisites met, under $500

        result = execute_tool("process_refund", {
            "customer_id": "CUST-001",
            "order_id": "ORD-1001",
            "amount": 89.99,
            "reason": "Damaged headphones — photo evidence provided",
        })
        assert result["is_error"] is False
        assert result["data"]["amount"] == 89.99

    def test_scenario_2_high_value_refund_blocked(self):
        """
        Exam Scenario: High-value refund triggers hook interception.
        Expected flow: get_customer → lookup_order → process_refund (BLOCKED) → escalate
        """
        state = AgentState()

        # Step 1: Verify customer
        result = execute_tool("get_customer", {"email": "bob.dupont@email.com"})
        run_post_hooks("get_customer", {}, result, state)

        # Step 2: Lookup order
        result = execute_tool("lookup_order", {"customer_id": "CUST-002", "order_id": "ORD-1004"})
        if result.get("is_error") and result.get("error", {}).get("error_category") == "transient":
            pytest.skip("Random transient error — rerun")
        run_post_hooks("lookup_order", {"order_id": "ORD-1004"}, result, state)

        # Step 3: Attempt refund — should be BLOCKED by amount hook
        hook_result = run_pre_hooks(
            "process_refund",
            {"amount": 599.99, "customer_id": "CUST-002", "order_id": "ORD-1004"},
            state,
        )
        assert hook_result is not None
        assert hook_result.error.error_category == ErrorCategory.BUSINESS
        assert "500" in hook_result.error.message

        # Step 4: Escalate (as the agent should do after being blocked)
        hook_result = run_pre_hooks(
            "escalate_to_human",
            {"customer_id": "CUST-002", "reason": "Refund exceeds limit"},
            state,
        )
        assert hook_result is None  # Escalation always allowed

        result = execute_tool("escalate_to_human", {
            "customer_id": "CUST-002",
            "reason": "Refund amount $599.99 exceeds $500 auto-approval limit",
            "priority": "high",
            "context_summary": "Customer Bob Dupont, damaged 4K monitor ORD-1004",
        })
        assert result["is_error"] is False
        assert result["data"]["priority"] == "high"

    def test_scenario_3_suspended_account(self):
        """
        Exam Scenario: Suspended account triggers immediate escalation.
        Expected flow: get_customer (permission error) → escalate
        """
        state = AgentState()

        # Step 1: Attempt verification — should get permission error
        result = execute_tool("get_customer", {"customer_id": "CUST-003"})
        assert result["is_error"] is True
        assert result["error"]["error_category"] == "permission"

        # State should NOT be updated (verification failed)
        run_post_hooks("get_customer", {}, result, state)
        assert state.customer_verified is False

        # Step 2: Agent should escalate
        result = execute_tool("escalate_to_human", {
            "customer_id": "CUST-003",
            "reason": "Account suspended — cannot proceed with support",
            "priority": "normal",
        })
        assert result["is_error"] is False

    def test_scenario_4_bypass_attempt_blocked(self):
        """
        Security test: Attempting to skip verification and go straight
        to refund is blocked by prerequisite hooks.
        This is exactly exam Question 1 — the 12% bypass problem.
        """
        state = AgentState()

        # Try to call process_refund directly — should be blocked
        hook_result = run_pre_hooks(
            "process_refund",
            {"customer_id": "CUST-001", "order_id": "ORD-1001", "amount": 89.99},
            state,
        )
        assert hook_result is not None
        assert hook_result.error.error_category == ErrorCategory.PERMISSION
        assert "get_customer" in hook_result.error.message

        # Try to call lookup_order directly — also blocked
        hook_result = run_pre_hooks(
            "lookup_order",
            {"customer_id": "CUST-001"},
            state,
        )
        assert hook_result is not None
        assert "get_customer" in hook_result.error.message

    def test_hook_execution_order_matters(self):
        """
        Verify that prerequisites are checked BEFORE business rules.
        An unverified user trying a $600 refund should get a prerequisite
        error, not an amount error.
        """
        state = AgentState()

        hook_result = run_pre_hooks(
            "process_refund",
            {"amount": 600.00, "customer_id": "CUST-001"},
            state,
        )
        assert hook_result is not None
        # Must be prerequisite error, not amount error
        assert hook_result.error.error_category == ErrorCategory.PERMISSION
        assert "get_customer" in hook_result.error.message
        assert "auto-approval" not in hook_result.error.message
