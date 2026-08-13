import json
from unittest.mock import Mock, patch

import pytest
from pydantic import ValidationError

from crewai_tools.tools.taskmarket_tool import (
    BrowseTaskMarketTasksTool,
    PrepareTaskMarketTaskTool,
    TaskMarketTaskStatusTool,
)
from crewai_tools.tools.taskmarket_tool.taskmarket_tool import (
    PrepareTaskMarketTaskInput,
)


def _mock_response(payload):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    return response


@patch("crewai_tools.tools.taskmarket_tool.taskmarket_tool.requests.get")
def test_browse_taskmarket_tasks_is_read_only_and_formats_rewards(mock_get):
    mock_get.return_value = _mock_response(
        {
            "ok": True,
            "data": {
                "tasks": [
                    {
                        "id": "0xabc",
                        "status": "open",
                        "phase": "active",
                        "mode": "bounty",
                        "reward": "1000000",
                        "netReward": "925000",
                        "submissionCount": 2,
                        "awardCount": 0,
                        "submissionWindowOpen": True,
                        "description": "Build a verified integration with a requester flow.",
                    }
                ]
            },
        }
    )

    result = json.loads(BrowseTaskMarketTasksTool().run(status="open", limit=1))

    assert result["success"] is True
    assert result["safety"] == "read_only_no_spend"
    assert result["returned"] == 1
    assert result["tasks"][0]["url"] == "https://taskmarket.dev/task/0xabc"
    assert result["tasks"][0]["netRewardBaseUnits"] == "925000"
    mock_get.assert_called_once_with(
        "https://api.taskmarket.dev/api/tasks",
        params={"status": "open", "limit": 1},
        timeout=20,
    )


def test_prepare_taskmarket_task_requires_authorization():
    result = json.loads(
        PrepareTaskMarketTaskTool().run(
            title="API verification",
            description="Verify the integration by running its documented test suite.",
            reward_base_units=500000,
            max_spend_base_units=500000,
            deadline_iso="2026-08-20T12:00:00Z",
            deliverables=["report.md"],
            user_authorized=False,
        )
    )

    assert result["success"] is False
    assert result["safety"] == "no_spend_no_signature"
    assert "authorization" in result["error"]


def test_prepare_taskmarket_task_enforces_spend_limit():
    result = json.loads(
        PrepareTaskMarketTaskTool().run(
            title="API verification",
            description="Verify the integration by running its documented test suite.",
            reward_base_units=600000,
            max_spend_base_units=500000,
            deadline_iso="2026-08-20T12:00:00Z",
            deliverables=["report.md"],
            user_authorized=True,
        )
    )

    assert result["success"] is False
    assert result["safety"] == "spend_limit_enforced"


def test_prepare_taskmarket_task_rejects_non_base_network():
    with pytest.raises(ValidationError):
        PrepareTaskMarketTaskInput(
            title="API verification",
            description="Verify the integration by running its documented test suite.",
            reward_base_units=500000,
            max_spend_base_units=500000,
            deadline_iso="2026-08-20T12:00:00Z",
            deliverables=["report.md"],
            user_authorized=True,
            network="ethereum",
        )


def test_prepare_taskmarket_task_returns_draft_only():
    result = json.loads(
        PrepareTaskMarketTaskTool().run(
            title="API verification",
            description="Verify the integration by running its documented test suite.",
            reward_base_units=500000,
            max_spend_base_units=500000,
            deadline_iso="2026-08-20T12:00:00Z",
            deliverables=["report.md", "test-log.txt"],
            user_authorized=True,
        )
    )

    assert result["success"] is True
    assert result["safety"] == "draft_only_no_spend_no_signature"
    assert result["draft"]["network"] == "base"
    assert result["draft"]["rewardBaseUnits"] == 500000
    assert "separate payment authorization" in " ".join(result["next_steps"])


@patch("crewai_tools.tools.taskmarket_tool.taskmarket_tool.requests.get")
def test_taskmarket_status_finds_open_task(mock_get):
    mock_get.return_value = _mock_response(
        {
            "data": {
                "tasks": [
                    {
                        "id": "0xabc",
                        "status": "open",
                        "phase": "active",
                        "reward": "1000000",
                        "netReward": "925000",
                        "submissionCount": 3,
                        "awardCount": 1,
                    }
                ]
            }
        }
    )

    result = json.loads(TaskMarketTaskStatusTool().run(task_id="0xabc"))

    assert result["success"] is True
    assert result["safety"] == "read_only_no_spend"
    assert result["task"]["awardCount"] == 1
