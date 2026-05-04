# Customer Support Agent - Project Instructions

## Architecture
This is a customer support resolution agent built with the Claude Agent SDK.
It demonstrates agentic loops, MCP tool integration, SDK hooks, and escalation patterns.

## Code Conventions
- Python 3.14, async/await throughout
- Type hints on all function signatures
- Pydantic models for all data structures
- Structured error responses with errorCategory, isRetryable, and human-readable messages

## Testing
- pytest with pytest-asyncio for async tests
- Tests mirror src/ structure in tests/
- Each tool must have unit tests covering: success, transient error, validation error, permission error

## Tool Design Principles
- Every tool has a detailed description explaining purpose, inputs, outputs, and boundaries
- Similar tools must have descriptions that clearly differentiate them
- All tool errors return structured metadata, never generic "Operation failed" strings
