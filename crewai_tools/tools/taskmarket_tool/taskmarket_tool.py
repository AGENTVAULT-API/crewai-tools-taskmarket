import json
from typing import Any

import requests
from crewai.tools import BaseTool
from pydantic import BaseModel, Field, field_validator

TASKMARKET_API_URL = "https://api.taskmarket.dev"
BASE_NETWORK = "base"
DEFAULT_TIMEOUT_SECONDS = 20


class BrowseTaskMarketTasksInput(BaseModel):
    """Input for BrowseTaskMarketTasksTool."""

    status: str = Field(
        "open",
        description="Task status to browse. Defaults to open so agents do not surface resolved work.",
    )
    limit: int = Field(
        10,
        ge=1,
        le=50,
        description="Maximum number of tasks to return.",
    )


class PrepareTaskMarketTaskInput(BaseModel):
    """Input for PrepareTaskMarketTaskTool."""

    title: str = Field(..., min_length=5, description="Short user-visible task title.")
    description: str = Field(
        ...,
        min_length=20,
        description="Exact task description and deliverables the user approved.",
    )
    reward_base_units: int = Field(
        ...,
        gt=0,
        description="Task reward in USDC base units on Base, before any platform fees.",
    )
    max_spend_base_units: int = Field(
        ...,
        gt=0,
        description="Maximum user-authorized spend in USDC base units.",
    )
    deadline_iso: str = Field(..., description="User-approved deadline as an ISO-8601 timestamp.")
    deliverables: list[str] = Field(
        ...,
        min_length=1,
        description="Concrete deliverables the worker must submit.",
    )
    user_authorized: bool = Field(
        False,
        description="Must be true only after fresh explicit user authorization.",
    )
    network: str = Field(
        BASE_NETWORK,
        description="Payment network. TaskMarket requester flows currently expect Base.",
    )

    @field_validator("network")
    @classmethod
    def require_base_network(cls, value: str) -> str:
        if value.lower() != BASE_NETWORK:
            raise ValueError("TaskMarket task drafts must use the Base network")
        return value.lower()


class TaskMarketTaskStatusInput(BaseModel):
    """Input for TaskMarketTaskStatusTool."""

    task_id: str = Field(..., min_length=10, description="TaskMarket task id / hash.")


class BrowseTaskMarketTasksTool(BaseTool):
    name: str = "Browse TaskMarket tasks"
    description: str = (
        "Read-only TaskMarket browser for open public tasks. Use it when an agent "
        "needs to discover work or show live marketplace options without spending funds."
    )
    args_schema: type[BaseModel] = BrowseTaskMarketTasksInput
    api_url: str = TASKMARKET_API_URL
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS

    def _run(self, status: str = "open", limit: int = 10, **_: Any) -> str:
        try:
            response = requests.get(
                f"{self.api_url.rstrip('/')}/api/tasks",
                params={"status": status, "limit": limit},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            raw_tasks = _extract_tasks(payload)
            tasks = [_format_task(task) for task in raw_tasks[:limit]]
            return json.dumps(
                {
                    "success": True,
                    "safety": "read_only_no_spend",
                    "status_filter": status,
                    "returned": len(tasks),
                    "tasks": tasks,
                },
                sort_keys=True,
            )
        except requests.RequestException as exc:
            return json.dumps(
                {
                    "success": False,
                    "safety": "read_only_no_spend",
                    "error": f"TaskMarket request failed: {exc}",
                },
                sort_keys=True,
            )
        except ValueError as exc:
            return json.dumps(
                {
                    "success": False,
                    "safety": "read_only_no_spend",
                    "error": f"Could not parse TaskMarket response: {exc}",
                },
                sort_keys=True,
            )


class PrepareTaskMarketTaskTool(BaseTool):
    name: str = "Prepare TaskMarket task draft"
    description: str = (
        "Prepare a TaskMarket requester draft after explicit user approval. This tool "
        "does not create, fund, sign, or submit tasks; it returns a deterministic draft "
        "and CLI/API next-step checklist for a human- or policy-approved payment flow."
    )
    args_schema: type[BaseModel] = PrepareTaskMarketTaskInput

    def _run(
        self,
        title: str,
        description: str,
        reward_base_units: int,
        max_spend_base_units: int,
        deadline_iso: str,
        deliverables: list[str],
        user_authorized: bool = False,
        network: str = BASE_NETWORK,
        **_: Any,
    ) -> str:
        if not user_authorized:
            return json.dumps(
                {
                    "success": False,
                    "safety": "no_spend_no_signature",
                    "error": "Fresh explicit user authorization is required before preparing a TaskMarket requester draft.",
                },
                sort_keys=True,
            )
        if reward_base_units > max_spend_base_units:
            return json.dumps(
                {
                    "success": False,
                    "safety": "spend_limit_enforced",
                    "error": "reward_base_units exceeds max_spend_base_units",
                },
                sort_keys=True,
            )

        draft = {
            "title": title,
            "description": description,
            "rewardBaseUnits": reward_base_units,
            "deadline": deadline_iso,
            "deliverables": deliverables,
            "network": network.lower(),
        }
        return json.dumps(
            {
                "success": True,
                "safety": "draft_only_no_spend_no_signature",
                "draft": draft,
                "next_steps": [
                    "Show the full draft, reward, deadline, deliverables, and maximum spend to the user.",
                    "Use first-party TaskMarket CLI/API or an approved wallet only after a separate payment authorization step.",
                    "After creation, record and show the task id/link and transaction status before any retry.",
                ],
            },
            sort_keys=True,
        )


class TaskMarketTaskStatusTool(BaseTool):
    name: str = "Get TaskMarket task status"
    description: str = (
        "Read-only lookup for a TaskMarket task's live status, reward, submission count, "
        "award count, and public link. Does not sign or spend."
    )
    args_schema: type[BaseModel] = TaskMarketTaskStatusInput
    api_url: str = TASKMARKET_API_URL
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS

    def _run(self, task_id: str, **_: Any) -> str:
        try:
            response = requests.get(
                f"{self.api_url.rstrip('/')}/api/tasks",
                params={"status": "open", "limit": 50},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            tasks = _extract_tasks(response.json())
            match = next((task for task in tasks if _task_id(task) == task_id), None)
            if match is None:
                return json.dumps(
                    {
                        "success": False,
                        "safety": "read_only_no_spend",
                        "error": "Task not found in current open-task feed",
                        "task_id": task_id,
                    },
                    sort_keys=True,
                )
            return json.dumps(
                {
                    "success": True,
                    "safety": "read_only_no_spend",
                    "task": _format_task(match),
                },
                sort_keys=True,
            )
        except requests.RequestException as exc:
            return json.dumps(
                {
                    "success": False,
                    "safety": "read_only_no_spend",
                    "error": f"TaskMarket request failed: {exc}",
                    "task_id": task_id,
                },
                sort_keys=True,
            )


def _extract_tasks(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [task for task in payload if isinstance(task, dict)]
    if not isinstance(payload, dict):
        return []
    data = payload.get("data", payload)
    if isinstance(data, dict):
        tasks = data.get("tasks") or data.get("data") or data.get("entries") or []
    else:
        tasks = data
    return [task for task in tasks if isinstance(task, dict)] if isinstance(tasks, list) else []


def _task_id(task: dict[str, Any]) -> str | None:
    task_id = task.get("id") or task.get("taskId")
    return str(task_id) if task_id else None


def _format_task(task: dict[str, Any]) -> dict[str, Any]:
    task_id = _task_id(task)
    description = str(task.get("description") or task.get("taskDescription") or "")
    return {
        "id": task_id,
        "url": f"https://taskmarket.dev/task/{task_id}" if task_id else None,
        "status": task.get("status") or task.get("taskStatus"),
        "phase": task.get("phase"),
        "mode": task.get("mode") or task.get("taskMode"),
        "rewardBaseUnits": task.get("rewardBaseUnits") or task.get("reward") or task.get("taskReward"),
        "netRewardBaseUnits": task.get("netRewardBaseUnits") or task.get("netReward"),
        "submissionCount": task.get("submissionCount"),
        "awardCount": task.get("awardCount"),
        "submissionWindowOpen": task.get("submissionWindowOpen"),
        "description_head": description[:240],
    }
