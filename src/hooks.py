"""
Agent SDK Hooks for deterministic business rule enforcement.

Exam relevance: Domain 1, Task 1.5
- PostToolUse hooks that intercept tool results for transformation
- Tool call interception hooks that block policy-violating actions
- The distinction between hooks (deterministic) vs prompts (probabilistic)
- Choosing hooks when business rules require GUARANTEED compliance

Architecture note:
Hooks sit between the agent's decision and the tool execution.
Think of them as middleware in a web framework, or quality gates
in a CI/CD pipeline. The agent decides to call a tool, the hook
inspects the call, and either allows it, blocks it, or modifies it.

    Agent Decision → Hook Inspection → Tool Execution → Hook Post-Processing → Agent Receives Result
"""

from dataclasses import dataclass, field
from src.errors import (
    ToolErrorResponse,
    business_error,
    permission_error,
)


# ============================================================
# AGENT STATE TRACKER
# ============================================================
# The hooks need to know what has happened earlier in the session.
# This tracker records which tools have been called successfully
# and stores key results (like verified customer IDs).
#
# In a data pipeline analogy: this is like a DAG's state tracker
# in Airflow — it knows which upstream tasks succeeded before
# allowing downstream tasks to run.
# ============================================================

@dataclass
class AgentState:
    """
    Tracks tool execution state within a session.

    This enables prerequisite enforcement: we can check whether
    get_customer succeeded before allowing lookup_order or process_refund.
    """
    customer_verified: bool = False
    verified_customer_id: str | None = None
    order_looked_up: bool = False
    looked_up_order_ids: set[str] = field(default_factory=set)
    tools_called: list[str] = field(default_factory=list)

    def record_customer_verified(self, customer_id: str) -> None:
        """Mark that a customer has been successfully verified."""
        self.customer_verified = True
        self.verified_customer_id = customer_id
        self.tools_called.append("get_customer")

    def record_order_lookup(self, order_id: str | None = None) -> None:
        """Mark that an order lookup has been performed."""
        self.order_looked_up = True
        if order_id:
            self.looked_up_order_ids.add(order_id)
        self.tools_called.append("lookup_order")

    def record_tool_call(self, tool_name: str) -> None:
        """Record any tool call for audit trail."""
        self.tools_called.append(tool_name)

    def reset(self) -> None:
        """Reset state for a new session."""
        self.customer_verified = False
        self.verified_customer_id = None
        self.order_looked_up = False
        self.looked_up_order_ids.clear()
        self.tools_called.clear()


# ============================================================
# HOOK 1: PREREQUISITE GATE
# ============================================================
# Blocks downstream tools until upstream prerequisites are met.
#
# Exam guide, Question 1: "In 12% of cases, the agent skips
# get_customer entirely and calls lookup_order using only
# the customer's stated name."
# Solution: Programmatic prerequisite (Answer A).
#
# This is the exact pattern. The agent CANNOT bypass this
# regardless of what the user says or how the prompt is worded.
# ============================================================

def check_prerequisites(
    tool_name: str,
    tool_args: dict,
    state: AgentState,
) -> ToolErrorResponse | None:
    """
    Pre-execution hook: verify that prerequisites are met before
    allowing a tool call to proceed.

    Returns None if the tool call is allowed.
    Returns a ToolErrorResponse if the tool call is blocked.

    Rules:
    1. lookup_order requires get_customer to have succeeded first
    2. process_refund requires BOTH get_customer AND lookup_order
    3. get_customer and escalate_to_human have no prerequisites
    """

    # Tools that don't require prerequisites
    if tool_name in ("get_customer", "escalate_to_human"):
        return None

    # lookup_order requires verified customer
    if tool_name == "lookup_order":
        if not state.customer_verified:
            return permission_error(
                message=(
                    f"BLOCKED: {tool_name} called without prior customer verification. "
                    f"get_customer must be called first to obtain a verified customer ID. "
                    f"Tools called so far: {state.tools_called}"
                ),
                customer_message="Let me verify your identity first before I can look up your orders.",
                details={
                    "blocked_tool": tool_name,
                    "missing_prerequisite": "get_customer",
                    "tools_called": state.tools_called,
                },
            )
        return None

    # process_refund requires both customer verification AND order lookup
    if tool_name == "process_refund":
        if not state.customer_verified:
            return permission_error(
                message=(
                    f"BLOCKED: {tool_name} called without customer verification. "
                    f"get_customer must be called first."
                ),
                customer_message="I need to verify your identity before processing a refund.",
                details={
                    "blocked_tool": tool_name,
                    "missing_prerequisite": "get_customer",
                },
            )
        if not state.order_looked_up:
            return permission_error(
                message=(
                    f"BLOCKED: {tool_name} called without prior order lookup. "
                    f"lookup_order must be called to review order details before processing a refund."
                ),
                customer_message="Let me review your order details first before processing the refund.",
                details={
                    "blocked_tool": tool_name,
                    "missing_prerequisite": "lookup_order",
                },
            )
        return None

    # Unknown tool — allow by default (don't block tools we don't know about)
    return None


# ============================================================
# HOOK 2: REFUND AMOUNT INTERCEPTION
# ============================================================
# Intercepts process_refund calls where amount > $500.
# Instead of allowing the refund, redirects to escalation.
#
# Exam guide, Domain 1, Task 1.5:
# "Implementing tool call interception hooks that block
# policy-violating actions (e.g., refunds exceeding $500)
# and redirect to alternative workflows (e.g., human escalation)"
#
# This is a BUSINESS RULE with financial impact.
# It MUST be enforced programmatically, not via prompt.
# ============================================================

REFUND_AUTO_APPROVE_LIMIT = 500.00

def check_refund_amount(
    tool_name: str,
    tool_args: dict,
    state: AgentState,
) -> ToolErrorResponse | None:
    """
    Pre-execution hook: intercept refund requests exceeding the
    auto-approval threshold.

    Returns None if the refund amount is within limits.
    Returns a ToolErrorResponse redirecting to escalation if exceeded.
    """

    if tool_name != "process_refund":
        return None

    amount = tool_args.get("amount", 0)

    if amount > REFUND_AUTO_APPROVE_LIMIT:
        return business_error(
            message=(
                f"BLOCKED: Refund amount ${amount:.2f} exceeds auto-approval limit "
                f"of ${REFUND_AUTO_APPROVE_LIMIT:.2f}. This refund requires human "
                f"manager approval. Redirect to escalate_to_human with priority 'high'."
            ),
            customer_message=(
                f"Refunds over ${REFUND_AUTO_APPROVE_LIMIT:.2f} require manager approval. "
                f"I'm connecting you with a specialist who can authorize this right away."
            ),
            details={
                "requested_amount": amount,
                "auto_approve_limit": REFUND_AUTO_APPROVE_LIMIT,
                "action_required": "Call escalate_to_human with priority 'high'",
                "customer_id": tool_args.get("customer_id"),
                "order_id": tool_args.get("order_id"),
            },
        )

    return None


# ============================================================
# HOOK RUNNER
# ============================================================
# Runs all pre-execution hooks in sequence.
# If any hook returns an error, the tool call is blocked.
# This is the single entry point that the agent loop will call.
# ============================================================

def run_pre_hooks(
    tool_name: str,
    tool_args: dict,
    state: AgentState,
) -> ToolErrorResponse | None:
    """
    Run all pre-execution hooks. Returns the first error encountered,
    or None if all hooks pass.

    Hook execution order matters:
    1. Prerequisites first (no point checking amount if customer isn't verified)
    2. Business rules second (amount threshold)
    """
    hooks = [
        check_prerequisites,
        check_refund_amount,
    ]

    for hook in hooks:
        result = hook(tool_name, tool_args, state)
        if result is not None:
            return result

    return None


# ============================================================
# POST-EXECUTION HOOK
# ============================================================
# After a tool executes successfully, update the agent state.
# This is a PostToolUse hook pattern from the exam guide.
#
# Exam concept (Domain 1, Task 1.5):
# "PostToolUse hooks that intercept tool results for transformation
# before the model processes them"
# ============================================================

def run_post_hooks(
    tool_name: str,
    tool_args: dict,
    tool_result: dict,
    state: AgentState,
) -> None:
    """
    Post-execution hook: update agent state after successful tool calls.

    This tracks which tools have succeeded so that prerequisite
    checks work correctly in subsequent tool calls.
    """

    if tool_name == "get_customer":
        # Only mark as verified if the tool succeeded (not an error)
        if not tool_result.get("is_error", False):
            data = tool_result.get("data", {})
            customer_id = data.get("customer_id")
            if customer_id:
                state.record_customer_verified(customer_id)

    elif tool_name == "lookup_order":
        if not tool_result.get("is_error", False):
            state.record_order_lookup(tool_args.get("order_id"))

    else:
        state.record_tool_call(tool_name)
