---
paths:
  - "tests/**/*.py"
---

# Testing Conventions

- Use pytest fixtures for mock database setup
- All async tests use @pytest.mark.asyncio decorator
- Test naming: test_{tool_name}_{scenario} (e.g., test_get_customer_success)
- Each test must assert on the structured error format when testing error cases
- Use parametrize for testing multiple error categories with the same tool
