"""
Interactive demo for the Customer Support Agent.

Run with: uv run python scripts/run_demo.py
    or:   make run

This script lets you chat with the agent in your terminal.
You'll see the full agentic loop in action:
- Which tools Claude decides to call
- Pre-hooks blocking unauthorized actions
- Post-hooks updating agent state
- The final response to the customer

Try these test scenarios (from the exam guide):

1. SIMPLE RESOLUTION (agent should handle directly):
   "Hi, I'm Alice Martin. My headphones arrived damaged, I have photos."
   → Agent should: verify identity → lookup order → process refund

2. HIGH-VALUE REFUND (hook should block):
   "I'm Bob Dupont, bob.dupont@email.com. My 4K monitor is broken, I want a refund."
   → Agent should: verify → lookup → attempt refund → blocked at $599 → escalate

3. SUSPENDED ACCOUNT (permission error):
   "My customer ID is CUST-003, I need help with my order."
   → Agent should: attempt verification → get permission error → escalate

4. EXPLICIT ESCALATION (honor immediately):
   "I'm Alice, alice.martin@email.com. I want to speak to a manager."
   → Agent should: verify identity → escalate immediately

5. AMBIGUOUS IDENTITY (disambiguation):
   If you add duplicate names in mock_db, searching by name would
   return multiple matches → agent should ask for email/ID
"""

import sys
import os

# Add project root to path so src/ is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.agent import run_agent
from src.hooks import AgentState
from src.agent import run_agent, TokenTracker
from src.hooks import AgentState


def main():
    print("=" * 60)
    print("  TechShop Customer Support Agent")
    print("  Powered by Claude + Agent SDK Hooks")
    print("=" * 60)
    print()
    print("  Type your message to start a support conversation.")
    print("  Type 'quit' or 'exit' to end.")
    print("  Type 'reset' to start a new session.")
    print("  Type 'state' to inspect the current agent state.")
    print("  Type 'tokens' to see cumulative token usage.")
    print()
    print("-" * 60)

    state = AgentState()
    # Single tracker across the whole session to see cumulative usage
    token_tracker = TokenTracker()

    while True:
        try:
            user_input = input("\n🧑 You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit"):
            print("\nFinal token usage:")
            token_tracker.print_summary()
            print("\nGoodbye! Thanks for using TechShop support.")
            break

        if user_input.lower() == "reset":
            state = AgentState()
            print(f"\n🔄 Session reset. Tokens used before reset:")
            token_tracker.print_summary()
            token_tracker = TokenTracker()
            print("-" * 60)
            continue

        if user_input.lower() == "state":
            print(f"\n📊 Agent State:")
            print(f"   Customer verified: {state.customer_verified}")
            print(f"   Verified customer ID: {state.verified_customer_id}")
            print(f"   Order looked up: {state.order_looked_up}")
            print(f"   Looked up order IDs: {state.looked_up_order_ids}")
            print(f"   Tools called: {state.tools_called}")
            continue

        if user_input.lower() == "tokens":
            token_tracker.print_summary()
            continue

        print()
        try:
            response = run_agent(user_input, state=state, token_tracker=token_tracker)
            print(f"\n{'─' * 60}")
            print(f"🤖 Agent: {response}")
            print(f"{'─' * 60}")
        except Exception as e:
            print(f"\n❌ Error: {e}")
            print("   Check your ANTHROPIC_API_KEY in .env")
            print(f"   Details: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()

