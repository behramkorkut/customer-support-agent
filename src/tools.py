"""
MCP Tool definitions for the Customer Support Agent.

Exam relevance:
- Domain 2, Task 2.1: Tool descriptions as primary selection mechanism
- Domain 2, Task 2.2: Structured error responses (uses our errors.py)
- Domain 2, Task 2.3: Tool distribution — keep it to 4-5 tools max
- Domain 5, Task 5.2: Escalation and ambiguity resolution patterns

Design principles from the exam guide:
1. Each tool has a DETAILED description explaining purpose, inputs, outputs, boundaries
2. Similar tools are clearly differentiated (get_customer vs lookup_order)
3. All errors return structured metadata (errorCategory, isRetryable)
4. The agent never gets generic "Operation failed" responses

These tools are defined as plain Python functions. In the next step,
we'll register them with the Claude Agent SDK's tool system.
"""

import random
from datetime import datetime, timedelta

from src.errors import (
    ToolErrorResponse,
    ToolSuccess,
    business_error,
    permission_error,
    transient_error,
    validation_error,
)
from src.mock_db import (
    Customer,
    Order,
    find_customer_by_email,
    find_customer_by_id,
    find_customers_by_name,
    find_order_by_id,
    find_orders_by_customer,
    process_refund_in_db,
)


# ============================================================
# TOOL 1: get_customer
# ============================================================
# Purpose: Identity verification — MUST be called before any
# order operations. This is the prerequisite that our hook
# will enforce programmatically (Domain 1, Task 1.4).
# ============================================================

def get_customer(
    customer_id: str | None = None,
    email: str | None = None,
    name: str | None = None,
) -> ToolSuccess | ToolErrorResponse:
    """
    Retrieve and verify a customer's identity from the support database.

    PURPOSE: This is the FIRST tool to call in any support interaction.
    It verifies the customer's identity and returns their account details.
    No order lookups or refund operations should proceed without first
    obtaining a verified customer ID from this tool.

    INPUTS (provide at least one):
    - customer_id: Exact customer ID (e.g., "CUST-001"). Most reliable lookup.
    - email: Customer's email address. Returns exact match only.
    - name: Customer's full name. May return MULTIPLE matches — if so,
      you MUST ask the customer for additional identifiers (email or phone)
      rather than guessing which match is correct.

    OUTPUT on success: Customer object with customer_id, name, email, phone,
    verified status, account_status, and loyalty_tier.

    BOUNDARY: This tool ONLY retrieves customer identity information.
    It does NOT return order history — use lookup_order for that.
    It does NOT modify any customer data.

    ERROR CASES:
    - No search criteria provided → validation error
    - No customer found → validation error (not a transient failure)
    - Multiple name matches → returns all matches, agent must disambiguate
    - Account suspended → permission error (agent should escalate)
    """

    # Validate input: at least one search criterion required
    if not any([customer_id, email, name]):
        return validation_error(
            message="No search criteria provided. Need customer_id, email, or name.",
            customer_message="I'd be happy to help! Could you provide your customer ID, email address, or full name?",
            details={"required": "At least one of: customer_id, email, name"},
        )

    # Search by customer_id (most precise)
    if customer_id:
        customer = find_customer_by_id(customer_id)
        if not customer:
            return validation_error(
                message=f"No customer found with ID '{customer_id}'.",
                customer_message="I couldn't find an account with that customer ID. Could you double-check the number?",
                details={"searched_by": "customer_id", "value": customer_id},
            )
        return _return_customer(customer)

    # Search by email (exact match)
    if email:
        customer = find_customer_by_email(email)
        if not customer:
            return validation_error(
                message=f"No customer found with email '{email}'.",
                customer_message="I couldn't find an account with that email address. Would you like to try another email or your customer ID?",
                details={"searched_by": "email", "value": email},
            )
        return _return_customer(customer)

    # Search by name (may return multiple matches)
    # Exam concept: Domain 5, Task 5.2 — multiple matches require
    # clarification, not heuristic selection
    if name:
        customers = find_customers_by_name(name)
        if not customers:
            return validation_error(
                message=f"No customer found with name '{name}'.",
                customer_message="I couldn't find an account under that name. Could you try your email address or customer ID instead?",
                details={"searched_by": "name", "value": name},
            )
        if len(customers) > 1:
            # Multiple matches — return all and let the agent ask for clarification
            return ToolSuccess(
                data={
                    "multiple_matches": True,
                    "match_count": len(customers),
                    "matches": [
                        {
                            "customer_id": c.customer_id,
                            "name": c.name,
                            "email_hint": c.email[:3] + "***",  # Privacy: partial email only
                        }
                        for c in customers
                    ],
                    "action_required": "Ask the customer for their email or customer ID to identify the correct account.",
                }
            )
        return _return_customer(customers[0])

    # Should never reach here, but safety net
    return validation_error(
        message="Unexpected state: no search path matched.",
        customer_message="Something went wrong on our end. Let me try again.",
    )


def _return_customer(customer: Customer) -> ToolSuccess | ToolErrorResponse:
    """Helper: check account status and return customer data."""

    # Suspended account → permission error → escalate
    if customer.account_status == "suspended":
        return permission_error(
            message=f"Customer {customer.customer_id} account is suspended. Cannot proceed with support operations.",
            customer_message="I can see your account is currently suspended. Let me connect you with a specialist who can help resolve this.",
            details={
                "customer_id": customer.customer_id,
                "account_status": "suspended",
            },
        )

    return ToolSuccess(
        data={
            "customer_id": customer.customer_id,
            "name": customer.name,
            "email": customer.email,
            "phone": customer.phone,
            "verified": customer.verified,
            "account_status": customer.account_status,
            "loyalty_tier": customer.loyalty_tier,
        }
    )


# ============================================================
# TOOL 2: lookup_order
# ============================================================
# Purpose: Retrieve order details. Requires a verified customer ID.
# The hook system will enforce this prerequisite programmatically.
#
# Exam concept: This tool is clearly differentiated from get_customer.
# get_customer = WHO is the customer (identity)
# lookup_order = WHAT did they order (transactions)
# The exam guide (Question 2) tests exactly this differentiation.
# ============================================================

def lookup_order(
    customer_id: str,
    order_id: str | None = None,
) -> ToolSuccess | ToolErrorResponse:
    """
    Retrieve order details for a verified customer.

    PURPOSE: Look up order information AFTER the customer has been verified
    with get_customer. Use this to check order status, items, delivery dates,
    and damage reports.

    PREREQUISITE: get_customer must have been called first and returned a
    verified customer ID. Calling this tool without prior customer verification
    will be blocked by system policy.

    INPUTS:
    - customer_id (REQUIRED): The verified customer ID from get_customer.
    - order_id (optional): Specific order ID (e.g., "ORD-1001").
      If omitted, returns ALL orders for this customer.

    OUTPUT on success:
    - If order_id provided: Single order with items, total, status, dates, damage info.
    - If order_id omitted: List of all orders for the customer (summary view).

    BOUNDARY: This tool ONLY reads order data. It does NOT process refunds —
    use process_refund for that. It does NOT modify orders.

    IMPORTANT: Only return-relevant fields are included in the response to
    keep context lean. Full order metadata is available but intentionally
    trimmed. (Exam concept: Domain 5, Task 5.1 — trimming verbose tool outputs)
    """

    # Simulate occasional transient failure (5% chance)
    # This tests the agent's retry behavior with transient errors
    if random.random() < 0.05:
        return transient_error(
            message="Order database temporarily unavailable. Connection timeout after 5s.",
            details={"service": "order-db", "timeout_ms": 5000},
        )

    if not customer_id:
        return validation_error(
            message="customer_id is required to look up orders.",
            customer_message="I need to verify your identity first. Could you provide your customer ID or email?",
        )

    # Specific order lookup
    if order_id:
        order = find_order_by_id(order_id)
        if not order:
            return validation_error(
                message=f"Order '{order_id}' not found.",
                customer_message=f"I couldn't find order {order_id}. Could you double-check the order number?",
                details={"order_id": order_id},
            )
        # Security: verify the order belongs to this customer
        if order.customer_id != customer_id:
            return permission_error(
                message=f"Order {order_id} does not belong to customer {customer_id}.",
                customer_message="I can't access that order with your account. Please verify the order number.",
                details={"order_id": order_id, "customer_id": customer_id},
            )
        return ToolSuccess(data=_format_order(order))

    # All orders for customer
    orders = find_orders_by_customer(customer_id)
    if not orders:
        # Valid empty result — NOT an error (Exam: Domain 5, Task 5.3)
        return ToolSuccess(
            data={
                "customer_id": customer_id,
                "orders": [],
                "total_orders": 0,
                "message": "No orders found for this customer.",
            }
        )

    return ToolSuccess(
        data={
            "customer_id": customer_id,
            "orders": [_format_order(o) for o in orders],
            "total_orders": len(orders),
        }
    )


def _format_order(order: Order) -> dict:
    """
    Format order data with ONLY return-relevant fields.

    Exam concept (Domain 5, Task 5.1): Tool results accumulate in context
    and consume tokens. A real order object might have 40+ fields, but the
    agent only needs ~8 for support decisions. We intentionally trim here.
    """
    return {
        "order_id": order.order_id,
        "items": [
            {"product": item.product_name, "qty": item.quantity, "price": item.unit_price}
            for item in order.items
        ],
        "total_amount": order.total_amount,
        "status": order.status.value,
        "order_date": order.order_date.strftime("%Y-%m-%d"),
        "delivery_date": order.delivery_date.strftime("%Y-%m-%d") if order.delivery_date else None,
        "is_damaged": order.is_damaged,
        "has_photo_evidence": order.has_photo_evidence,
    }


# ============================================================
# TOOL 3: process_refund
# ============================================================
# This tool has a financial impact. The hook system will:
# 1. Block it until get_customer has been called (prerequisite)
# 2. Block refunds above $500 and redirect to human escalation
# (Domain 1, Task 1.5 — hooks for deterministic compliance)
# ============================================================

REFUND_WINDOW_DAYS = 30

def process_refund(
    customer_id: str,
    order_id: str,
    amount: float,
    reason: str,
) -> ToolSuccess | ToolErrorResponse:
    """
    Process a refund for a verified customer's order.

    PURPOSE: Issue a refund after verifying the customer's identity
    (via get_customer) and reviewing the order details (via lookup_order).
    This tool has FINANCIAL IMPACT — it will be blocked by system policy
    if the amount exceeds $500 or if customer identity hasn't been verified.

    PREREQUISITE: Both get_customer AND lookup_order must have been called
    first. The system enforces this programmatically.

    INPUTS (all required):
    - customer_id: Verified customer ID from get_customer.
    - order_id: The order to refund, confirmed via lookup_order.
    - amount: Refund amount in USD. Must be > 0 and <= order total.
      Amounts above $500 require human approval and will be blocked.
    - reason: Clear description of why the refund is being issued
      (e.g., "Product arrived damaged — customer provided photo evidence").

    OUTPUT on success: Refund record with refund_id, status, and amount.

    BUSINESS RULES:
    - Refund window: 30 days from delivery. Orders delivered more than
      30 days ago are NOT eligible (business error).
    - Maximum auto-approved amount: $500. Above this → escalation.
    - Order must be in "delivered" status to be eligible for refund.
    - Amount cannot exceed the order total.

    BOUNDARY: This tool processes refunds ONLY. It does NOT handle
    exchanges, store credit, or order cancellations.
    """

    # Validate amount
    if amount <= 0:
        return validation_error(
            message=f"Invalid refund amount: ${amount}. Must be positive.",
            customer_message="The refund amount doesn't look right. Could you confirm the amount?",
            details={"amount": amount},
        )

    # Look up the order
    order = find_order_by_id(order_id)
    if not order:
        return validation_error(
            message=f"Order '{order_id}' not found.",
            customer_message=f"I couldn't find order {order_id}. Could you verify the order number?",
        )

    # Verify ownership
    if order.customer_id != customer_id:
        return permission_error(
            message=f"Order {order_id} does not belong to customer {customer_id}.",
        )

    # Check order status — must be delivered
    if order.status.value != "delivered":
        return business_error(
            message=f"Order {order_id} status is '{order.status.value}', not 'delivered'. Cannot refund.",
            customer_message=f"Order {order_id} is currently {order.status.value} and isn't eligible for a refund yet. Refunds are available once the order has been delivered.",
            details={"order_status": order.status.value},
        )

    # Check refund window (30 days from delivery)
    if order.delivery_date:
        days_since_delivery = (datetime.now() - order.delivery_date).days
        if days_since_delivery > REFUND_WINDOW_DAYS:
            return business_error(
                message=f"Order {order_id} was delivered {days_since_delivery} days ago. Refund window is {REFUND_WINDOW_DAYS} days.",
                customer_message=f"Unfortunately, order {order_id} was delivered {days_since_delivery} days ago, which is past our {REFUND_WINDOW_DAYS}-day refund window. I'd recommend reaching out to our team for possible alternatives.",
                details={
                    "delivery_date": order.delivery_date.strftime("%Y-%m-%d"),
                    "days_since_delivery": days_since_delivery,
                    "refund_window_days": REFUND_WINDOW_DAYS,
                },
            )

    # Check amount doesn't exceed order total
    if amount > order.total_amount:
        return validation_error(
            message=f"Refund amount ${amount} exceeds order total ${order.total_amount}.",
            customer_message=f"The refund amount (${amount}) is more than the order total (${order.total_amount}). Would you like me to process a refund for the full order amount instead?",
            details={"requested": amount, "order_total": order.total_amount},
        )

    # NOTE: The $500 threshold check is handled by the hook system,
    # not here. This is intentional — the hook intercepts the tool call
    # BEFORE it reaches this function. See hooks.py.

    # Process the refund
    refund = process_refund_in_db(
        order_id=order_id,
        customer_id=customer_id,
        amount=amount,
        reason=reason,
    )

    return ToolSuccess(
        data={
            "refund_id": refund.refund_id,
            "order_id": refund.order_id,
            "amount": refund.amount,
            "status": refund.status.value,
            "reason": refund.reason,
            "message": f"Refund of ${refund.amount:.2f} has been initiated for order {order_id}. "
                       f"Refund ID: {refund.refund_id}. Please allow 5-10 business days for processing.",
        }
    )


# ============================================================
# TOOL 4: escalate_to_human
# ============================================================
# The "escape valve" — when the agent can't or shouldn't resolve.
#
# Exam concepts (Domain 5, Task 5.2):
# - Escalate when customer explicitly requests a human
# - Escalate when policy is ambiguous or silent
# - Escalate when unable to make meaningful progress
# - DO NOT escalate simple cases the agent can handle
# ============================================================

def escalate_to_human(
    customer_id: str,
    reason: str,
    priority: str = "normal",
    context_summary: str = "",
) -> ToolSuccess | ToolErrorResponse:
    """
    Escalate the current support case to a human agent.

    PURPOSE: Transfer the conversation to a human agent when the AI agent
    cannot or should not resolve the issue autonomously. This tool creates
    a structured handoff package so the human agent has full context
    WITHOUT needing to re-read the entire conversation.

    WHEN TO USE (escalation triggers):
    - Customer explicitly requests to speak with a human agent
    - Policy is ambiguous or doesn't cover the customer's specific situation
    - Refund amount exceeds $500 (auto-triggered by system policy)
    - Account is suspended or has permission restrictions
    - Agent cannot make meaningful progress after reasonable investigation
    - Safety or legal concerns arise

    WHEN NOT TO USE:
    - Standard damage replacements with photo evidence → resolve directly
    - Simple order status inquiries → answer directly
    - Clear-cut refund requests within policy → process directly
    - Customer is frustrated but the issue is within agent capability →
      acknowledge frustration, offer resolution first

    INPUTS:
    - customer_id (REQUIRED): The customer being escalated.
    - reason (REQUIRED): Clear description of WHY escalation is needed.
    - priority: "low", "normal", "high", or "urgent". Default "normal".
    - context_summary: Structured summary of what was investigated,
      what was found, and what actions were already taken. This is
      critical — the human agent won't have the conversation history.

    OUTPUT: Escalation ticket with ticket_id and estimated wait time.

    IMPORTANT (Domain 1, Task 1.4): The context_summary should include:
    customer ID, root cause analysis, any refund amounts discussed,
    and recommended actions. This is a structured handoff protocol.
    """

    if not customer_id:
        return validation_error(
            message="customer_id is required for escalation.",
            customer_message="I need to verify your identity before I can connect you with a specialist.",
        )

    if not reason:
        return validation_error(
            message="A reason is required for escalation.",
        )

    valid_priorities = {"low", "normal", "high", "urgent"}
    if priority not in valid_priorities:
        return validation_error(
            message=f"Invalid priority '{priority}'. Must be one of: {valid_priorities}",
            details={"valid_priorities": list(valid_priorities)},
        )

    # Estimate wait time based on priority
    wait_times = {
        "low": "2-4 hours",
        "normal": "30-60 minutes",
        "high": "10-15 minutes",
        "urgent": "Under 5 minutes",
    }

    ticket_id = f"ESC-{random.randint(5000, 9999)}"

    return ToolSuccess(
        data={
            "ticket_id": ticket_id,
            "customer_id": customer_id,
            "priority": priority,
            "reason": reason,
            "context_summary": context_summary,
            "estimated_wait": wait_times[priority],
            "message": f"Escalation ticket {ticket_id} created. A human agent will reach out within {wait_times[priority]}.",
        }
    )
