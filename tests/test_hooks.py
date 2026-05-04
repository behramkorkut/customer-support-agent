"""
Unit tests for Agent SDK hooks.

Exam relevance: Domain 1, Task 1.5
- Hook patterns for tool call interception
- Programmatic prerequisites vs prompt-based guidance
- Deterministic compliance for business rules

Tests verify that hooks provide GUARANTEED enforcement,
not probabilistic compliance.
"""

import pytest

from src.errors import ErrorCategory
from src.hooks import (
    REFUND_AUTO_APPROVE_LIMIT,
    AgentState,
    check_prerequisites,
    check_refund_amount,
    run_post_hooks,
    run_pre_hooks,
)


class TestAgentState:
    """Tests for the AgentState tracker."""

    def test_initial_state(self):
        """Fresh state has no verifications or lookups."""
        state = AgentState()
        assert state.customer_verified is False
        assert state.verified_customer_id is None
        assert state.order_looked_up is False
        assert state.tools_called == []

    def test_record_customer_verified(self):
        """Recording customer verification updates state correctly."""
        state = AgentState()
        state.record_customer_verified("CUST-001")
        assert state.customer_verified is True
        assert state.verified_customer_id == "CUST-001"
        assert "get_customer" in state.tools_called

    def test_record_order_lookup(self):
        """Recording order lookup updates state correctly."""
        state = AgentState()
        state.record_order_lookup("ORD-1001")
        assert state.order_looked_up is True
        assert "ORD-1001" in state.looked_up_order_ids

    def test_reset_clears_everything(self):
        """Reset returns state to initial values."""
        state = AgentState()
        state.record_customer_verified("CUST-001")
        state.record_order_lookup("ORD-1001")
        state.reset()
        assert state.customer_verified is False
        assert state.verified_customer_id is None
        assert state.order_looked_up is False
        assert state.tools_called == []


class TestPrerequisiteHook:
    """Tests for the prerequisite gate hook."""

    def test_get_customer_always_allowed(self):
        """get_customer has no prerequisites."""
        state = AgentState()
        result = check_prerequisites("get_customer", {}, state)
        assert result is None

    def test_escalate_always_allowed(self):
        """escalate_to_human has no prerequisites."""
        state = AgentState()
        result = check_prerequisites("escalate_to_human", {}, state)
        assert result is None

    def test_lookup_order_blocked_without_verification(self):
        """lookup_order is blocked when customer is not verified."""
        state = AgentState()
        result = check_prerequisites("lookup_order", {"customer_id": "CUST-001"}, state)
        assert result is not None
        assert result.error.error_category == ErrorCategory.PERMISSION
        assert "get_customer" in result.error.message

    def test_lookup_order_allowed_after_verification(self):
        """lookup_order is allowed after successful customer verification."""
        state = AgentState()
        state.record_customer_verified("CUST-001")
        result = check_prerequisites("lookup_order", {"customer_id": "CUST-001"}, state)
        assert result is None

    def test_process_refund_blocked_without_verification(self):
        """process_refund is blocked when customer is not verified."""
        state = AgentState()
        result = check_prerequisites("process_refund", {"amount": 50}, state)
        assert result is not None
        assert "get_customer" in result.error.message

    def test_process_refund_blocked_without_order_lookup(self):
        """process_refund is blocked when order hasn't been looked up."""
        state = AgentState()
        state.record_customer_verified("CUST-001")
        # Customer verified, but no order lookup yet
        result = check_prerequisites("process_refund", {"amount": 50}, state)
        assert result is not None
        assert "lookup_order" in result.error.message

    def test_process_refund_allowed_after_both_prerequisites(self):
        """process_refund is allowed after both verification and order lookup."""
        state = AgentState()
        state.record_customer_verified("CUST-001")
        state.record_order_lookup("ORD-1001")
        result = check_prerequisites("process_refund", {"amount": 50}, state)
        assert result is None

    def test_unknown_tool_allowed_by_default(self):
        """Unknown tools are allowed (don't block tools we don't know about)."""
        state = AgentState()
        result = check_prerequisites("some_future_tool", {}, state)
        assert result is None


class TestRefundAmountHook:
    """Tests for the refund amount interception hook."""

    def test_refund_under_limit_allowed(self):
        """Refund under $500 is allowed."""
        result = check_refund_amount(
            "process_refund",
            {"amount": 499.99},
            AgentState(),
        )
        assert result is None

    def test_refund_at_limit_allowed(self):
        """Refund at exactly $500 is allowed."""
        result = check_refund_amount(
            "process_refund",
            {"amount": 500.00},
            AgentState(),
        )
        assert result is None

    def test_refund_over_limit_blocked(self):
        """Refund over $500 is blocked with business error."""
        result = check_refund_amount(
            "process_refund",
            {"amount": 500.01},
            AgentState(),
        )
        assert result is not None
        assert result.error.error_category == ErrorCategory.BUSINESS
        assert result.error.is_retryable is False

    def test_refund_over_limit_suggests_escalation(self):
        """Blocked refund message directs agent to escalate."""
        result = check_refund_amount(
            "process_refund",
            {"amount": 750.00},
            AgentState(),
        )
        assert "escalate_to_human" in result.error.message

    def test_non_refund_tool_ignored(self):
        """Hook ignores non-refund tools regardless of amount."""
        result = check_refund_amount(
            "lookup_order",
            {"amount": 9999.99},
            AgentState(),
        )
        assert result is None

    @pytest.mark.parametrize("amount", [500.01, 599.99, 1000.00, 9999.99])
    def test_various_amounts_over_limit_blocked(self, amount):
        """Various amounts over limit are all blocked."""
        result = check_refund_amount(
            "process_refund",
            {"amount": amount},
            AgentState(),
        )
        assert result is not None
        assert result.error.error_category == ErrorCategory.BUSINESS


class TestRunPreHooks:
    """Tests for the combined hook runner."""

    def test_prerequisite_checked_before_amount(self):
        """
        Prerequisites are checked BEFORE amount limits.
        If customer isn't verified, we shouldn't even get to the amount check.
        The error message should mention get_customer, not the amount.
        """
        state = AgentState()
        result = run_pre_hooks(
            "process_refund",
            {"amount": 750.00, "customer_id": "CUST-001"},
            state,
        )
        assert result is not None
        # Should be blocked by prerequisite, not amount
        assert "get_customer" in result.error.message

    def test_amount_checked_after_prerequisites_met(self):
        """
        When prerequisites are met, amount limit is checked.
        """
        state = AgentState()
        state.record_customer_verified("CUST-001")
        state.record_order_lookup("ORD-1001")
        result = run_pre_hooks(
            "process_refund",
            {"amount": 750.00},
            state,
        )
        assert result is not None
        # Should be blocked by amount, not prerequisite
        assert "auto-approval limit" in result.error.message


class TestPostHooks:
    """Tests for post-execution hooks."""

    def test_post_hook_updates_state_on_success(self):
        """Successful get_customer updates verified state."""
        state = AgentState()
        run_post_hooks(
            "get_customer",
            {},
            {"data": {"customer_id": "CUST-001"}, "is_error": False},
            state,
        )
        assert state.customer_verified is True
        assert state.verified_customer_id == "CUST-001"

    def test_post_hook_ignores_errors(self):
        """Failed get_customer does NOT update verified state."""
        state = AgentState()
        run_post_hooks(
            "get_customer",
            {},
            {"is_error": True, "error": {"message": "Not found"}},
            state,
        )
        assert state.customer_verified is False

    def test_post_hook_order_lookup(self):
        """Successful lookup_order updates order state."""
        state = AgentState()
        run_post_hooks(
            "lookup_order",
            {"order_id": "ORD-1001"},
            {"is_error": False},
            state,
        )
        assert state.order_looked_up is True
        assert "ORD-1001" in state.looked_up_order_ids
