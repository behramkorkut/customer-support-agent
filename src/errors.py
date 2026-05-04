"""
Structured error responses for MCP tools.

Exam relevance: Domain 2, Task 2.2
- The MCP isError flag pattern for communicating tool failures
- Distinction between transient, validation, business, and permission errors
- Why uniform error responses prevent appropriate recovery decisions
- Structured metadata: errorCategory, isRetryable, human-readable descriptions

Key principle: The agent must be able to distinguish error types to make
intelligent recovery decisions. A transient timeout should trigger a retry.
A business rule violation should be communicated to the customer.
A permission error should trigger escalation.
"""

from enum import Enum

from pydantic import BaseModel


class ErrorCategory(str, Enum):
    """
    Four error categories the agent must distinguish.
    
    Think of it like error handling in a data pipeline:
    - TRANSIENT = network blip, service restart → retry automatically
    - VALIDATION = bad input schema → fix the input, don't retry blindly
    - BUSINESS = policy violation → inform the user, offer alternatives
    - PERMISSION = access denied → escalate to someone with authority
    """
    TRANSIENT = "transient"
    VALIDATION = "validation"
    BUSINESS = "business"
    PERMISSION = "permission"


class ToolError(BaseModel):
    """
    Structured error response returned by MCP tools.
    
    This model ensures every tool failure carries enough context
    for the agent to make an intelligent recovery decision.
    
    Fields:
        error_category: What kind of failure occurred
        is_retryable: Should the agent attempt the same call again?
        message: Human-readable description for the agent's reasoning
        customer_message: Optional message safe to show to the end customer
        details: Optional additional context (e.g., which field was invalid)
    """
    error_category: ErrorCategory
    is_retryable: bool
    message: str
    customer_message: str | None = None
    details: dict | None = None


class ToolSuccess(BaseModel):
    """
    Structured success response from MCP tools.
    
    Wrapping success responses in a consistent structure allows
    the agent to handle all tool responses uniformly:
    check is_error first, then process data or error accordingly.
    """
    data: dict
    is_error: bool = False


class ToolErrorResponse(BaseModel):
    """
    Wrapper matching the MCP isError flag pattern.
    
    The MCP protocol uses an isError boolean to signal tool failures.
    This wrapper ensures our errors conform to that pattern.
    """
    error: ToolError
    is_error: bool = True


# --- Factory Functions ---
# These create pre-configured error responses for common scenarios.
# Using factories ensures consistency across all tools.

def transient_error(
    message: str,
    customer_message: str = "We're experiencing a temporary issue. Please try again in a moment.",
    details: dict | None = None,
) -> ToolErrorResponse:
    """
    Create a transient error (timeout, service unavailable).
    Always retryable. The agent should attempt the same call again.
    
    Example: Database connection timeout, external API 503.
    """
    return ToolErrorResponse(
        error=ToolError(
            error_category=ErrorCategory.TRANSIENT,
            is_retryable=True,
            message=message,
            customer_message=customer_message,
            details=details,
        )
    )


def validation_error(
    message: str,
    customer_message: str = "I need a bit more information to help you with that.",
    details: dict | None = None,
) -> ToolErrorResponse:
    """
    Create a validation error (bad input format, missing required field).
    Not retryable with the same input — the agent must fix the request.
    
    Example: Invalid email format, order ID doesn't match expected pattern.
    """
    return ToolErrorResponse(
        error=ToolError(
            error_category=ErrorCategory.VALIDATION,
            is_retryable=False,
            message=message,
            customer_message=customer_message,
            details=details,
        )
    )


def business_error(
    message: str,
    customer_message: str,
    details: dict | None = None,
) -> ToolErrorResponse:
    """
    Create a business rule violation error.
    Not retryable — the agent should explain the situation to the customer
    and offer alternatives if possible.
    
    Example: Refund window expired, item not eligible for return.
    Note: customer_message is required here because business errors
    always need to be communicated clearly to the customer.
    """
    return ToolErrorResponse(
        error=ToolError(
            error_category=ErrorCategory.BUSINESS,
            is_retryable=False,
            message=message,
            customer_message=customer_message,
            details=details,
        )
    )


def permission_error(
    message: str,
    customer_message: str = "I'll need to connect you with a specialist who can help with this.",
    details: dict | None = None,
) -> ToolErrorResponse:
    """
    Create a permission/access error.
    Not retryable — the agent should escalate to a human agent.
    
    Example: Account suspended, requires manager approval, action exceeds agent authority.
    """
    return ToolErrorResponse(
        error=ToolError(
            error_category=ErrorCategory.PERMISSION,
            is_retryable=False,
            message=message,
            customer_message=customer_message,
            details=details,
        )
    )
