"""
Unit tests for MCP tools.

Exam relevance: Domain 3, Task 3.5
- Test naming: test_{tool_name}_{scenario}
- Each test asserts on structured error format
- Covers: success, transient error, validation error, permission error, business error

These tests verify tool behavior in ISOLATION — no agent, no hooks, no API calls.
Think of it like testing individual Airflow operators before testing the full DAG.
"""

import pytest

from src.errors import ErrorCategory
from src.tools import (
    escalate_to_human,
    get_customer,
    lookup_order,
    process_refund,
)


# ============================================================
# TOOL 1: get_customer
# ============================================================

class TestGetCustomer:
    """Tests for the get_customer tool."""

    # --- Success cases ---

    def test_get_customer_by_id_success(self):
        """Lookup by customer_id returns the correct customer."""
        result = get_customer(customer_id="CUST-001")
        assert result.is_error is False
        assert result.data["name"] == "Alice Martin"
        assert result.data["customer_id"] == "CUST-001"
        assert result.data["verified"] is True

    def test_get_customer_by_email_success(self):
        """Lookup by email returns exact match."""
        result = get_customer(email="bob.dupont@email.com")
        assert result.is_error is False
        assert result.data["name"] == "Bob Dupont"
        assert result.data["customer_id"] == "CUST-002"

    def test_get_customer_by_name_success(self):
        """Lookup by name returns the customer when there's a single match."""
        result = get_customer(name="Alice Martin")
        assert result.is_error is False
        assert result.data["customer_id"] == "CUST-001"

    def test_get_customer_returns_loyalty_tier(self):
        """Verify that loyalty_tier is included in the response."""
        result = get_customer(customer_id="CUST-001")
        assert result.data["loyalty_tier"] == "gold"

    # --- Validation errors ---

    def test_get_customer_no_criteria(self):
        """Calling with no search criteria returns a validation error."""
        result = get_customer()
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION
        assert result.error.is_retryable is False

    def test_get_customer_id_not_found(self):
        """Non-existent customer_id returns a validation error."""
        result = get_customer(customer_id="CUST-999")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION
        assert "CUST-999" in result.error.message

    def test_get_customer_email_not_found(self):
        """Non-existent email returns a validation error."""
        result = get_customer(email="nobody@nowhere.com")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_get_customer_name_not_found(self):
        """Non-existent name returns a validation error."""
        result = get_customer(name="Unknown Person")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    # --- Permission errors ---

    def test_get_customer_suspended_account(self):
        """Suspended account returns a permission error for escalation."""
        result = get_customer(customer_id="CUST-003")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.PERMISSION
        assert result.error.is_retryable is False
        assert result.error.customer_message is not None

    # --- Edge cases ---

    def test_get_customer_id_takes_priority(self):
        """When multiple criteria are provided, customer_id is used first."""
        result = get_customer(
            customer_id="CUST-001",
            email="bob.dupont@email.com",  # Different customer's email
        )
        assert result.data["name"] == "Alice Martin"  # ID wins

    def test_get_customer_error_has_customer_message(self):
        """All errors include a customer-safe message."""
        result = get_customer()
        assert result.error.customer_message is not None
        assert len(result.error.customer_message) > 0


# ============================================================
# TOOL 2: lookup_order
# ============================================================

class TestLookupOrder:
    """Tests for the lookup_order tool."""

    # --- Success cases ---

    def test_lookup_order_by_id(self):
        """Lookup specific order returns correct details."""
        result = lookup_order(customer_id="CUST-001", order_id="ORD-1001")
        # Handle possible transient error (5% chance)
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        assert result.is_error is False
        assert result.data["order_id"] == "ORD-1001"
        assert result.data["total_amount"] == 115.97

    def test_lookup_order_all_for_customer(self):
        """Lookup without order_id returns all orders for customer."""
        result = lookup_order(customer_id="CUST-001")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        assert result.is_error is False
        assert result.data["total_orders"] == 2

    def test_lookup_order_trimmed_output(self):
        """
        Verify that order output is trimmed to return-relevant fields only.
        Exam concept (Domain 5, Task 5.1): trimming verbose tool outputs.
        """
        result = lookup_order(customer_id="CUST-001", order_id="ORD-1001")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        order_data = result.data
        # Should include return-relevant fields
        expected_fields = {"order_id", "items", "total_amount", "status",
                          "order_date", "delivery_date", "is_damaged", "has_photo_evidence"}
        assert expected_fields == set(order_data.keys())

    def test_lookup_order_includes_damage_info(self):
        """Damaged order includes damage flag and photo evidence flag."""
        result = lookup_order(customer_id="CUST-001", order_id="ORD-1001")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        assert result.data["is_damaged"] is True
        assert result.data["has_photo_evidence"] is True

    # --- Valid empty result (NOT an error) ---

    def test_lookup_order_no_orders_is_success(self):
        """
        A customer with no orders returns a SUCCESS with empty list.
        Exam concept (Domain 5, Task 5.3): valid empty results are
        NOT errors — they represent successful queries with no matches.
        """
        # CUST-003 might have orders, so let's test with a verified
        # customer concept. The key point: empty list = success, not error.
        result = lookup_order(customer_id="CUST-NONE-EXISTS")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        # This should be a success with empty orders
        assert result.is_error is False
        assert result.data["orders"] == []
        assert result.data["total_orders"] == 0

    # --- Validation errors ---

    def test_lookup_order_missing_customer_id(self):
        """Missing customer_id returns validation error."""
        result = lookup_order(customer_id="")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_lookup_order_wrong_order_id(self):
        """Non-existent order_id returns validation error."""
        result = lookup_order(customer_id="CUST-001", order_id="ORD-9999")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    # --- Permission errors ---

    def test_lookup_order_wrong_customer(self):
        """Order belonging to another customer returns permission error."""
        result = lookup_order(customer_id="CUST-002", order_id="ORD-1001")
        if result.is_error and result.error.error_category == ErrorCategory.TRANSIENT:
            pytest.skip("Random transient error triggered — rerun test")
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.PERMISSION


# ============================================================
# TOOL 3: process_refund
# ============================================================

class TestProcessRefund:
    """Tests for the process_refund tool."""

    # --- Success cases ---

    def test_process_refund_success(self):
        """Valid refund request is processed successfully."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-1001",
            amount=89.99,
            reason="Damaged headphones with photo evidence",
        )
        assert result.is_error is False
        assert result.data["amount"] == 89.99
        assert result.data["status"] == "pending"
        assert "REF-" in result.data["refund_id"]

    # --- Validation errors ---

    def test_process_refund_negative_amount(self):
        """Negative refund amount returns validation error."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-1001",
            amount=-10.00,
            reason="Test",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_process_refund_zero_amount(self):
        """Zero refund amount returns validation error."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-1001",
            amount=0,
            reason="Test",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_process_refund_exceeds_order_total(self):
        """Refund amount exceeding order total returns validation error."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-1001",
            amount=999.99,
            reason="Test",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_process_refund_invalid_order(self):
        """Non-existent order returns validation error."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-9999",
            amount=10.00,
            reason="Test",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    # --- Permission errors ---

    def test_process_refund_wrong_customer(self):
        """Refunding another customer's order returns permission error."""
        result = process_refund(
            customer_id="CUST-002",
            order_id="ORD-1001",
            amount=89.99,
            reason="Test",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.PERMISSION

    # --- Business errors ---

    def test_process_refund_not_delivered(self):
        """Refunding an order not yet delivered returns business error."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-1002",  # Status: shipped
            amount=149.99,
            reason="Changed my mind",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.BUSINESS
        assert result.error.is_retryable is False

    def test_process_refund_business_error_has_customer_message(self):
        """Business errors include a customer-friendly explanation."""
        result = process_refund(
            customer_id="CUST-001",
            order_id="ORD-1002",
            amount=149.99,
            reason="Test",
        )
        assert result.error.customer_message is not None
        assert "shipped" in result.error.customer_message.lower() or \
               "delivered" in result.error.customer_message.lower()


# ============================================================
# TOOL 4: escalate_to_human
# ============================================================

class TestEscalateToHuman:
    """Tests for the escalate_to_human tool."""

    # --- Success cases ---

    def test_escalate_success(self):
        """Basic escalation creates a ticket."""
        result = escalate_to_human(
            customer_id="CUST-001",
            reason="Customer requests human agent",
        )
        assert result.is_error is False
        assert "ESC-" in result.data["ticket_id"]
        assert result.data["priority"] == "normal"

    def test_escalate_with_priority(self):
        """Escalation respects priority setting."""
        result = escalate_to_human(
            customer_id="CUST-001",
            reason="High value refund needs approval",
            priority="high",
        )
        assert result.data["priority"] == "high"
        assert "10-15 minutes" in result.data["estimated_wait"]

    def test_escalate_with_context_summary(self):
        """Escalation includes structured handoff context."""
        summary = (
            "Customer CUST-001 (Alice Martin, Gold tier). "
            "Damaged 4K monitor, order ORD-1004, amount $599.99. "
            "Refund blocked by $500 auto-approval limit. "
            "Recommended: approve full refund."
        )
        result = escalate_to_human(
            customer_id="CUST-001",
            reason="Refund exceeds auto-approval limit",
            priority="high",
            context_summary=summary,
        )
        assert result.data["context_summary"] == summary

    @pytest.mark.parametrize("priority,expected_wait", [
        ("low", "2-4 hours"),
        ("normal", "30-60 minutes"),
        ("high", "10-15 minutes"),
        ("urgent", "Under 5 minutes"),
    ])
    def test_escalate_wait_times(self, priority, expected_wait):
        """Each priority level has the correct estimated wait time."""
        result = escalate_to_human(
            customer_id="CUST-001",
            reason="Test",
            priority=priority,
        )
        assert result.data["estimated_wait"] == expected_wait

    # --- Validation errors ---

    def test_escalate_missing_customer_id(self):
        """Missing customer_id returns validation error."""
        result = escalate_to_human(
            customer_id="",
            reason="Test",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_escalate_missing_reason(self):
        """Missing reason returns validation error."""
        result = escalate_to_human(
            customer_id="CUST-001",
            reason="",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION

    def test_escalate_invalid_priority(self):
        """Invalid priority returns validation error."""
        result = escalate_to_human(
            customer_id="CUST-001",
            reason="Test",
            priority="super-urgent",
        )
        assert result.is_error is True
        assert result.error.error_category == ErrorCategory.VALIDATION
