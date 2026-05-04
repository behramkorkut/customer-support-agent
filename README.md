# 🤖 Customer Support Agent with Escalation

A production-grade customer support agent built with the **Anthropic Claude API**, demonstrating agentic loops, MCP tool design, programmatic hook enforcement, and structured error handling.

Built as a hands-on implementation of [Anthropic's Claude Certified Architect — Foundations](https://anthropic.skilljar.com/claude-certified-architect-foundations-access-request) exam scenarios, specifically **Scenario 1: Customer Support Resolution Agent**.

![Python](https://img.shields.io/badge/Python-3.14-blue?logo=python&logoColor=white)
![Anthropic SDK](https://img.shields.io/badge/Anthropic_SDK-0.97.0-blueviolet)
![Tests](https://img.shields.io/badge/Tests-68_passed-brightgreen?logo=pytest)
![License](https://img.shields.io/badge/License-MIT-green)

---

## Architecture Overview

```text
┌─────────────────────────────────────────────────────────────────────┐
│                         USER MESSAGE                                │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │   Claude Sonnet 4   │◄──── System Prompt
                    │    (claude API)     │◄──── Tool Definitions (4)
                    └──────────┬──────────┘◄──── Conversation History
                               │
                               ▼
                  ┌──────────────────────────┐
                  │     stop_reason check    │
                  └──────────┬───────────────┘
                             │
              ┌──────────────┼──────────────────┐
              ▼                                  ▼
        "end_turn"                          "tool_use"
              │                                  │
              ▼                                  ▼
     ┌────────────────┐              ┌───────────────────────┐
     │ Return text    │              │   PRE-EXECUTION HOOKS │
     │ response       │              ├───────────────────────┤
     └────────────────┘              │ 1. Prerequisite Gate  │
                                     │    └─ get_customer    │
                                     │      called first?    │
                                     │ 2. Refund Amount Cap  │
                                     │    └─ amount ≤ $500?  │
                                     └──────────┬────────────┘
                                                │
                                    ┌───────────┼───────────┐
                                    ▼                       ▼
                               BLOCKED                   ALLOWED
                                    │                       │
                                    ▼                       ▼
                          ┌──────────────┐       ┌──────────────────┐
                          │ Return error │       │  Execute Tool    │
                          │ as tool_result│       │                  │
                          └──────────────┘       │  get_customer    │
                                    │            │  lookup_order    │
                                    │            │  process_refund  │
                                    │            │  escalate_to_human│
                                    │            └────────┬─────────┘
                                    │                     │
                                    │                     ▼
                                    │            ┌──────────────────┐
                                    │            │ POST-EXEC HOOKS  │
                                    │            │ Update AgentState│
                                    │            └────────┬─────────┘
                                    │                     │
                                    ▼                     ▼
                              ┌───────────────────────────────┐
                              │  Add tool_result to history   │
                              │  Loop back to Claude API  ◄───┘
                              └───────────────────────────────┘
```

## Key Design Decisions & Tradeoffs

1. Programmatic Hooks vs Prompt-Based Instructions
Decision: Business rules with financial impact (identity verification before refunds, $500 refund cap) are enforced through programmatic hooks, not prompt instructions.

Why: Prompt-based instructions have a non-zero failure rate. The exam guide reports that in 12% of cases, agents skip get_customer and call lookup_order directly when relying on prompt instructions alone. Our check_prerequisites hook provides a deterministic guarantee — the tool call is physically intercepted before execution. This is the correct answer to Exam Question 1.

Tradeoff: Hooks add code complexity and require state tracking (AgentState). For non-critical rules (e.g., "be polite"), prompt instructions are simpler and sufficient. We use hooks only where guaranteed compliance is required.


2. Structured Error Responses vs Generic Error Messages
Decision: Every tool error returns structured metadata with errorCategory (transient/validation/business/permission), isRetryable flag, and separate message (for agent reasoning) and customer_message (safe to show to user).

Why: Generic errors like "Operation failed" prevent the agent from making intelligent recovery decisions. With structured errors, the agent can automatically retry transient failures, ask for corrected input on validation errors, explain policy to the customer on business errors, and escalate on permission errors.

Tradeoff: More verbose tool implementations. Each error path requires careful categorization. But the payoff is an agent that handles failures gracefully instead of getting stuck.

3. Tool Output Trimming vs Full Data Exposure
Decision: _format_order() returns only 8 return-relevant fields instead of the full order object (which could have 40+ fields in production).

Why: Tool results accumulate in the conversation context with each iteration. Our token monitoring shows input tokens growing by ~300-350 per iteration. At scale, untrimmed tool outputs would exhaust the context window faster and increase API costs significantly. Measured impact on this project:

        Iteration 1: 1,914 input tokens (base: system prompt + tools + user message)
        Iteration 2: 2,091 input tokens (+177 — get_customer result added)
        Iteration 3: 2,440 input tokens (+349 — lookup_order result added)
        Iteration 4: 2,782 input tokens (+342 — process_refund result added)

Tradeoff: If an edge case requires a field we trimmed, the agent can't access it without another tool call. We mitigate this by keeping all fields relevant to the support use case.

4. Four Focused Tools vs One Generic Tool
Decision: Four specialized tools (get_customer, lookup_order, process_refund, escalate_to_human) with detailed descriptions, instead of a single handle_support_request tool.

Why: The exam guide states that giving an agent 18+ tools degrades selection reliability. But consolidating into one mega-tool removes the model's ability to reason about individual steps. Four tools is the sweet spot — each has a clear purpose, clear boundaries, and descriptions that explicitly state when to use it vs alternatives.

Tradeoff: More tool definitions means more tokens in every API call (~1,900 base tokens include all 4 tool schemas). With a single tool, the base would be lower but the model would lose granular control over the workflow.

5. Separate message and customer_message in Errors
Decision: Error responses carry two message fields — one for the agent's internal reasoning and one safe to relay to the customer.

Why: Internal messages like "Database timeout on replica-3, connection pool exhausted" are useful for the agent's decision-making but should never reach the customer. The customer_message provides a polished, empathetic response ("We're experiencing a temporary issue. Please try again in a moment.").

Tradeoff: Slightly more work per error, but eliminates the risk of leaking technical details to end users.


## Exam Domain Coverage

**This project maps to the Claude Certified Architect — Foundations exam domains:**
| Domain | Weight | Coverage in This Project |
|--------|--------|--------------------------|
| 1. Agentic Architecture & Orchestration | 27% | Agentic loop with stop_reason control flow (agent.py), hook-based prerequisite enforcement (hooks.py), AgentState tracking, anti-pattern avoidance (no text parsing for loop termination) |
| 2. Tool Design & MCP Integration | 18% | 4 tools with detailed descriptions and clear boundaries (tools.py), structured error responses with errorCategory/isRetryable (errors.py), tool output trimming |
| 3. Claude Code Configuration | 20% | .claude/CLAUDE.md project instructions, .claude/rules/testing.md with YAML frontmatter path-scoping, Makefile for workflow automation |
| 4. Prompt Engineering & Structured Output | 20% | System prompt with explicit escalation criteria (not vague "be careful"), tool schemas with JSON input validation, structured tool responses |
| 5. Context Management & Reliability | 15% | Token usage monitoring, escalation patterns (immediate for human requests, policy gaps), ambiguity resolution (multiple customer matches), valid empty results vs errors |

## Project Structure
```bash 
customer-support-agent/
├── .claude/
│   ├── CLAUDE.md                # Project instructions for Claude Code
│   └── rules/
│       └── testing.md           # Path-scoped testing conventions (*.test.*)
├── src/
│   ├── agent.py                 # Agentic loop, tool definitions, system prompt, token tracking
│   ├── tools.py                 # 4 MCP tools: get_customer, lookup_order, process_refund, escalate_to_human
│   ├── hooks.py                 # Pre/post execution hooks, AgentState, prerequisite gates
│   ├── errors.py                # Structured error responses (ErrorCategory, ToolError, ToolSuccess)
│   └── mock_db.py               # Simulated e-commerce database (customers, orders, refunds)
├── tests/
│   ├── test_tools.py            # 37 unit tests for all 4 tools (success + all error categories)
│   ├── test_hooks.py            # 21 unit tests for hooks (prerequisites, amount cap, state tracking)
│   └── test_agent.py            # 5 integration tests (full pipeline scenarios without LLM calls)
├── scripts/
│   └── run_demo.py              # Interactive terminal demo with state/token inspection
├── Makefile                     # Dev workflow shortcuts (test, lint, format, run)
├── pyproject.toml               # Dependencies managed with uv
└── README.md
``` 


## Quick Start
### Prerequisites

    Python 3.10+
    uv (recommended) or pip
    An Anthropic API key

### Installation
```bash 
# Clone the repository
git clone https://github.com/YOUR_USERNAME/customer-support-agent.git
cd customer-support-agent

# Install dependencies with uv
uv sync

# Configure your API key
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY

Run Tests

# Run all 68 tests
make test

# Or with verbose output
uv run pytest tests/ -v --tb=short

Run the Agent

make run
# or
uv run python scripts/run_demo.py
``` 

## Demo Scenarios
### Scenario 1: Simple Refund (Direct Resolution)

Agent resolves directly — standard damage replacement with photo evidence.

🧑 You: Hi, I'm Alice Martin, alice.martin@email.com. My headphones arrived
         damaged, I have photos. I want a refund.

   Flow: get_customer → lookup_order → process_refund → ✅ Resolved
   Cost: ~$0.035 (9,744 tokens across 4 iterations)


### Scenario 2: High-Value Refund (Hook Interception → Escalation)

Hook blocks the refund ($599.99 > $500 limit) and agent redirects to escalation.

🧑 You: I'm Bob Dupont, bob.dupont@email.com. My 4K monitor is broken,
         I want a full refund.

   Flow: get_customer → lookup_order → process_refund ✗ BLOCKED → escalate_to_human
   Cost: ~$0.050 (5 iterations)

### Scenario 3: Suspended Account (Permission Error → Escalation)

Agent detects suspended account and escalates immediately.

🧑 You: My customer ID is CUST-003, I need help with my order.

   Flow: get_customer ✗ PERMISSION ERROR → escalate_to_human

### Scenario 4: Explicit Human Request (Immediate Escalation)

Agent honors the customer's request for a human without attempting resolution.

🧑 You: I'm Alice, alice.martin@email.com. I want to speak to a manager.

   Flow: get_customer → escalate_to_human (immediate)

## Interactive Commands

| Command | Description |
|---------|-------------|
| reset | Clear session state, start fresh |
| state | Inspect current AgentState |
| tokens | Show cumulative token usage & cost |
| quit | Exit with final token summary |


## Testing Strategy

The test suite follows a pyramid structure:

Unit Tests (58 tests) verify each component in isolation. test_tools.py covers all 4 tools across success, validation error, business error, permission error, and edge cases. test_hooks.py covers prerequisite gates, refund amount interception, state tracking, and hook execution order. Both use pytest.mark.parametrize for boundary testing.

Integration Tests (5 tests) replay full pipeline scenarios (hooks → tool execution → state updates) without LLM calls, ensuring deterministic and cost-free CI. They cover: simple refund flow, high-value refund blocked by hook, suspended account escalation, bypass attempt detection, and hook execution order verification.

Manual E2E Tests use run_demo.py for interactive testing with the live Claude API against all 4 demo scenarios.
```bash 
# Run specific test categories
uv run pytest tests/test_tools.py -v     # Tool unit tests only
uv run pytest tests/test_hooks.py -v     # Hook unit tests only
uv run pytest tests/test_agent.py -v     # Integration tests only
``` 

## Technologies

| Technology | Purpose |
|------------|---------|
| Anthropic Claude API | LLM backbone — tool calling, agentic loop |
| Pydantic | Data validation, structured error models |
| python-dotenv | Secure API key management |
| pytest | Testing framework with parametrize support |
| uv | Fast Python package & project management |
| Ruff | Linting & formatting |


## What I Learned

Building this project reinforced several production AI architecture principles.

Deterministic enforcement matters. Prompt instructions work most of the time, but "most of the time" isn't acceptable for financial operations. The 12% bypass rate cited in the CCA-F exam guide is a real production risk. Hooks eliminate it entirely.

Structured errors change agent behavior. When tools return errorCategory and isRetryable, the agent makes intelligent recovery decisions without explicit prompt instructions for every failure mode. The error structure IS the instruction.

Context is finite and expensive. Watching input tokens grow from 1,914 to 2,782 across 4 iterations — with trimmed outputs — makes context management tangible. In a multi-turn conversation with untrimmed tool outputs, you'd hit context limits much faster.

Tool descriptions are the real interface. The LLM never sees your Python function. It sees the JSON schema and description. Investing in clear, detailed tool descriptions with explicit boundaries is the highest-leverage improvement for tool selection reliability.
Next Steps

This is Project 1 of a planned series aligned with the CCA-F exam domains:

    Project 2: Multi-Agent Research Pipeline — Coordinator-subagent orchestration, parallel execution, context passing, error propagation (Domain 1 deep-dive)
    Project 3: Structured Data Extraction Pipeline — tool_use with JSON schemas, validation-retry loops, batch processing with the Message Batches API (Domain 4 deep-dive)
    Project 4: Claude Code CI/CD Integration — Non-interactive mode (-p flag), structured JSON output, multi-pass review architecture (Domain 3 deep-dive)

## License

MIT — see LICENSE for details.

Built as part of preparation for the Claude Certified Architect — Foundations certification.