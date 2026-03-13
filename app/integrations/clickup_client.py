"""
ClickUp Client - Project management integration

Workspace: Clearpath (ID: 9017947481)
Space: Clarion Development (ID: 90174356788)

Lists:
- AI Analyst         (901711324537)
- Google Ads         (901711324543)
- Meta Ads           (901711324591)
- Security           (901711294281)
- Onboarding         (901711294283)
- Testing            (901711294290)
"""
from typing import Dict, List, Optional
from dataclasses import dataclass, field

import httpx
from fastapi import HTTPException
from loguru import logger

from app.core.config import settings


WORKSPACE_ID = "9017947481"
SPACE_ID = "90174356788"

LIST_IDS = {
    "ai_analyst": "901711324537",
    "google_ads": "901711324543",
    "meta_ads": "901711324591",
    "security": "901711294281",
    "onboarding": "901711294283",
    "testing": "901711294290",
}

PRIORITY_MAP = {1: "urgent", 2: "high", 3: "normal", 4: "low"}
# Map ClickUp priorities to internal task priorities
PRIORITY_TO_INTERNAL = {"urgent": "high", "high": "high", "normal": "medium", "low": "low"}


@dataclass
class ClickUpTask:
    id: str
    name: str
    status: str
    priority: Optional[str]
    assignees: List[str]
    url: str
    description: str = ""
    tags: List[str] = field(default_factory=list)


@dataclass
class ClickUpList:
    id: str
    name: str
    task_count: int


class ClickUpClient:
    """Client for ClickUp API v2."""

    BASE_URL = "https://api.clickup.com/api/v2"
    _TIMEOUT = httpx.Timeout(10.0, connect=5.0)

    def __init__(self, token: Optional[str] = None):
        self.token = token or settings.CLICKUP_API_TOKEN
        if not self.token:
            logger.warning("ClickUp API token not configured")
        # Shared async client — reused across all requests (connection pooling)
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Return (or lazily create) the shared async HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self._TIMEOUT)
        return self._client

    async def close(self) -> None:
        """Close the underlying HTTP client. Call on app shutdown."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _headers(self) -> Dict[str, str]:
        if not self.token:
            raise HTTPException(status_code=503, detail="ClickUp integration not configured — CLICKUP_API_TOKEN missing")
        return {"Authorization": self.token, "Content-Type": "application/json"}

    def _raise_for_status(self, r: httpx.Response) -> None:
        """Raise a user-friendly HTTPException on ClickUp API errors."""
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            if status == 401:
                raise HTTPException(status_code=502, detail="ClickUp authentication failed — check CLICKUP_API_TOKEN")
            if status == 429:
                raise HTTPException(status_code=429, detail="ClickUp rate limit exceeded — try again later")
            logger.error(f"ClickUp API error {status}: {e.response.text[:200]}")
            raise HTTPException(status_code=502, detail=f"ClickUp API returned {status}")

    async def get_user(self) -> Dict:
        """Get the authenticated user."""
        client = await self._get_client()
        r = await client.get(f"{self.BASE_URL}/user", headers=self._headers())
        self._raise_for_status(r)
        return r.json()["user"]

    async def get_lists(self) -> List[ClickUpList]:
        """Get all lists in the Clarion Development space."""
        client = await self._get_client()
        r = await client.get(
            f"{self.BASE_URL}/space/{SPACE_ID}/list",
            headers=self._headers(),
            params={"archived": "false"},
        )
        self._raise_for_status(r)
        return [
            ClickUpList(id=l["id"], name=l["name"], task_count=l.get("task_count", 0))
            for l in r.json()["lists"]
        ]

    async def get_tasks(
        self,
        list_id: str,
        statuses: Optional[List[str]] = None,
        assignees: Optional[List[int]] = None,
        include_closed: bool = False,
    ) -> List[ClickUpTask]:
        """Get all tasks from a list, handling pagination automatically."""
        client = await self._get_client()
        all_tasks: List[ClickUpTask] = []
        page = 0

        while True:
            params: Dict = {
                "archived": "false",
                "include_closed": str(include_closed).lower(),
                "page": page,
            }
            if statuses:
                params["statuses[]"] = statuses
            if assignees:
                params["assignees[]"] = assignees

            r = await client.get(
                f"{self.BASE_URL}/list/{list_id}/task",
                headers=self._headers(),
                params=params,
            )
            self._raise_for_status(r)
            batch = r.json().get("tasks", [])
            if not batch:
                break
            all_tasks.extend(self._parse_task(t) for t in batch)
            # ClickUp returns fewer than 100 tasks on the last page
            if len(batch) < 100:
                break
            page += 1

        return all_tasks

    async def get_task(self, task_id: str) -> ClickUpTask:
        """Get a single task by ID."""
        client = await self._get_client()
        r = await client.get(f"{self.BASE_URL}/task/{task_id}", headers=self._headers())
        self._raise_for_status(r)
        return self._parse_task(r.json())

    async def create_task(
        self,
        list_id: str,
        name: str,
        description: str = "",
        priority: Optional[int] = None,
        assignees: Optional[List[int]] = None,
        tags: Optional[List[str]] = None,
        status: Optional[str] = None,
    ) -> ClickUpTask:
        """
        Create a task in a list.

        Priority: 1=urgent, 2=high, 3=normal, 4=low
        """
        payload: Dict = {"name": name, "description": description}
        if priority:
            payload["priority"] = priority
        if assignees:
            payload["assignees"] = assignees
        if tags:
            payload["tags"] = tags
        if status:
            payload["status"] = status

        client = await self._get_client()
        r = await client.post(
            f"{self.BASE_URL}/list/{list_id}/task",
            headers=self._headers(),
            json=payload,
        )
        self._raise_for_status(r)
        task = self._parse_task(r.json())
        logger.info(f"Created ClickUp task '{name}' in list {list_id}")
        return task

    async def update_task(
        self,
        task_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        status: Optional[str] = None,
        priority: Optional[int] = None,
    ) -> ClickUpTask:
        """Update a task's fields."""
        payload: Dict = {}
        if name is not None:
            payload["name"] = name
        if description is not None:
            payload["description"] = description
        if status is not None:
            payload["status"] = status
        if priority is not None:
            payload["priority"] = priority

        client = await self._get_client()
        r = await client.put(
            f"{self.BASE_URL}/task/{task_id}",
            headers=self._headers(),
            json=payload,
        )
        self._raise_for_status(r)
        return self._parse_task(r.json())

    async def add_comment(self, task_id: str, comment: str) -> Dict:
        """Add a comment to a task."""
        client = await self._get_client()
        r = await client.post(
            f"{self.BASE_URL}/task/{task_id}/comment",
            headers=self._headers(),
            json={"comment_text": comment},
        )
        self._raise_for_status(r)
        return r.json()

    async def get_members(self) -> List[Dict]:
        """Get workspace members."""
        client = await self._get_client()
        r = await client.get(
            f"{self.BASE_URL}/team/{WORKSPACE_ID}",
            headers=self._headers(),
        )
        self._raise_for_status(r)
        return r.json()["team"]["members"]

    def _parse_task(self, data: Dict) -> ClickUpTask:
        raw_priority = data.get("priority")
        priority = None
        if isinstance(raw_priority, dict):
            priority = raw_priority.get("priority")
        elif isinstance(raw_priority, int):
            priority = PRIORITY_MAP.get(raw_priority)

        assignees = [a.get("username", a.get("email", "")) for a in data.get("assignees", [])]
        tags = [t["name"] for t in data.get("tags", [])]

        return ClickUpTask(
            id=data["id"],
            name=data["name"],
            status=data.get("status", {}).get("status", "unknown"),
            priority=priority,
            assignees=assignees,
            url=data.get("url", ""),
            description=data.get("description") or "",  # API can return null; default only fires on missing key
            tags=tags,
        )


# Singleton instance
clickup_client = ClickUpClient()
