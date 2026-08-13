# TaskMarket Tool

CrewAI tools for using TaskMarket as a safe delegation surface from an agent workflow.

## Tools

- `BrowseTaskMarketTasksTool` — read-only browser for public TaskMarket tasks. It defaults to `status="open"` and never signs, funds, submits, accepts, or rejects work.
- `PrepareTaskMarketTaskTool` — creates a deterministic requester draft only after `user_authorized=True`. It enforces the configured maximum spend and returns the human/payment next-step checklist without creating or funding a task.
- `TaskMarketTaskStatusTool` — read-only live lookup for a task's status, reward, submission count, award count, and public URL.

## Safety model

These tools are designed so CrewAI agents can decide when external worker-market delegation is appropriate while preserving user control:

1. Browsing and status checks are read-only HTTP requests.
2. Draft preparation requires a fresh explicit authorization flag.
3. The draft tool refuses rewards above `max_spend_base_units`.
4. No tool asks for or stores private keys, seed phrases, wallet tokens, cookies, or API secrets.
5. No tool creates, funds, retries, accepts, rejects, or settles a TaskMarket task.

Use TaskMarket's first-party CLI/API and an approved wallet/payment policy for the separate funding step after the user reviews the exact task description, reward, deadline, deliverables, Base network, and maximum spend.

## Example

```python
from crewai_tools.tools.taskmarket_tool import (
    BrowseTaskMarketTasksTool,
    PrepareTaskMarketTaskTool,
    TaskMarketTaskStatusTool,
)

browse = BrowseTaskMarketTasksTool()
print(browse.run(status="open", limit=3))

draft = PrepareTaskMarketTaskTool()
print(
    draft.run(
        title="Verify an API integration",
        description="Run the documented test suite and submit a concise report with commands and outputs.",
        reward_base_units=500000,
        max_spend_base_units=500000,
        deadline_iso="2026-08-20T12:00:00Z",
        deliverables=["report.md", "test-log.txt"],
        user_authorized=True,
    )
)

status = TaskMarketTaskStatusTool()
print(status.run(task_id="0x..."))
```

## Tests

```bash
uv run pytest tests/tools/taskmarket_tool_test.py -q
uv run ruff check crewai_tools/tools/taskmarket_tool tests/tools/taskmarket_tool_test.py
```
