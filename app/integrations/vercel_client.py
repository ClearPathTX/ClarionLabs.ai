"""
Vercel Client - Deploy and manage projects

Features:
- Create projects linked to GitHub repos
- Trigger deployments
- Monitor deployment status
- Get deployment URLs
"""
from typing import Dict, List, Optional
from dataclasses import dataclass
from datetime import datetime

import httpx
from loguru import logger

from app.core.config import settings


@dataclass
class VercelProject:
    """Vercel project info"""
    id: str
    name: str
    account_id: str
    framework: Optional[str]
    git_repo: Optional[Dict]


@dataclass
class VercelDeployment:
    """Vercel deployment info"""
    id: str
    name: str
    url: str
    state: str  # QUEUED, BUILDING, READY, ERROR, CANCELED
    created_at: datetime
    ready_at: Optional[datetime]
    alias_urls: List[str]


class VercelClient:
    """Client for Vercel API operations."""

    BASE_URL = "https://api.vercel.com"

    def __init__(self, token: Optional[str] = None, team_id: Optional[str] = None):
        self.token = token or settings.VERCEL_TOKEN
        self.team_id = team_id or getattr(settings, 'VERCEL_TEAM_ID', None)
        if not self.token:
            logger.warning("Vercel token not configured - deployments will fail")

    def _get_headers(self) -> Dict[str, str]:
        """Get headers for API requests."""
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    def _get_params(self) -> Dict[str, str]:
        """Get query params (team ID if configured)."""
        if self.team_id:
            return {"teamId": self.team_id}
        return {}

    async def get_user(self) -> Dict:
        """Get the authenticated user info."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/v2/user",
                headers=self._get_headers(),
            )
            response.raise_for_status()
            return response.json()["user"]

    async def create_project(
        self,
        name: str,
        github_repo: str,
        framework: str = "nextjs",
        build_command: str = "npm run build",
        output_directory: str = ".next",
        install_command: str = "npm install",
    ) -> VercelProject:
        """
        Create a new Vercel project linked to a GitHub repository.

        Args:
            name: Project name
            github_repo: Full GitHub repo name (owner/repo)
            framework: Framework preset (nextjs, react, etc.)
            build_command: Build command
            output_directory: Output directory
            install_command: Install command

        Returns:
            VercelProject with project details
        """
        async with httpx.AsyncClient() as client:
            # Parse repo info
            owner, repo = github_repo.split("/")

            response = await client.post(
                f"{self.BASE_URL}/v10/projects",
                headers=self._get_headers(),
                params=self._get_params(),
                json={
                    "name": name,
                    "framework": framework,
                    "gitRepository": {
                        "type": "github",
                        "repo": github_repo,
                    },
                    "buildCommand": build_command,
                    "outputDirectory": output_directory,
                    "installCommand": install_command,
                },
            )

            if response.status_code == 409:
                # Project might already exist
                logger.info(f"Project {name} might exist, fetching it")
                return await self.get_project(name)

            response.raise_for_status()
            data = response.json()

            return VercelProject(
                id=data["id"],
                name=data["name"],
                account_id=data.get("accountId", ""),
                framework=data.get("framework"),
                git_repo=data.get("link"),
            )

    async def get_project(self, project_id_or_name: str) -> VercelProject:
        """Get project details."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/v9/projects/{project_id_or_name}",
                headers=self._get_headers(),
                params=self._get_params(),
            )
            response.raise_for_status()
            data = response.json()

            return VercelProject(
                id=data["id"],
                name=data["name"],
                account_id=data.get("accountId", ""),
                framework=data.get("framework"),
                git_repo=data.get("link"),
            )

    async def create_deployment(
        self,
        project_id: str,
        files: Optional[Dict[str, str]] = None,
        target: str = "production",
    ) -> VercelDeployment:
        """
        Create a new deployment.

        For GitHub-linked projects, deployments happen automatically on push.
        This method is for manual deployments or file-based deployments.

        Args:
            project_id: Project ID or name
            files: Optional dict of files to deploy (for file-based deployment)
            target: Deployment target (production or preview)

        Returns:
            VercelDeployment with deployment details
        """
        async with httpx.AsyncClient(timeout=120.0) as client:
            payload = {
                "name": project_id,
                "target": target,
            }

            if files:
                # File-based deployment
                payload["files"] = [
                    {"file": path, "data": content}
                    for path, content in files.items()
                ]

            response = await client.post(
                f"{self.BASE_URL}/v13/deployments",
                headers=self._get_headers(),
                params=self._get_params(),
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            return VercelDeployment(
                id=data["id"],
                name=data.get("name", ""),
                url=f"https://{data.get('url', '')}",
                state=data.get("readyState", "QUEUED"),
                created_at=datetime.fromisoformat(data["createdAt"].replace("Z", "+00:00")) if data.get("createdAt") else datetime.now(),
                ready_at=datetime.fromisoformat(data["ready"].replace("Z", "+00:00")) if data.get("ready") else None,
                alias_urls=[f"https://{alias}" for alias in data.get("alias", [])],
            )

    async def get_deployment(self, deployment_id: str) -> VercelDeployment:
        """Get deployment status and details."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/v13/deployments/{deployment_id}",
                headers=self._get_headers(),
                params=self._get_params(),
            )
            response.raise_for_status()
            data = response.json()

            return VercelDeployment(
                id=data["id"],
                name=data.get("name", ""),
                url=f"https://{data.get('url', '')}",
                state=data.get("readyState", "QUEUED"),
                created_at=datetime.fromisoformat(data["createdAt"].replace("Z", "+00:00")) if data.get("createdAt") else datetime.now(),
                ready_at=datetime.fromisoformat(data["ready"].replace("Z", "+00:00")) if data.get("ready") else None,
                alias_urls=[f"https://{alias}" for alias in data.get("alias", [])],
            )

    async def list_deployments(
        self,
        project_id: str,
        limit: int = 10,
    ) -> List[VercelDeployment]:
        """List recent deployments for a project."""
        async with httpx.AsyncClient() as client:
            params = {**self._get_params(), "projectId": project_id, "limit": limit}
            response = await client.get(
                f"{self.BASE_URL}/v6/deployments",
                headers=self._get_headers(),
                params=params,
            )
            response.raise_for_status()
            data = response.json()

            deployments = []
            for d in data.get("deployments", []):
                deployments.append(VercelDeployment(
                    id=d["uid"],
                    name=d.get("name", ""),
                    url=f"https://{d.get('url', '')}",
                    state=d.get("state", "QUEUED"),
                    created_at=datetime.fromtimestamp(d["created"] / 1000) if d.get("created") else datetime.now(),
                    ready_at=datetime.fromtimestamp(d["ready"] / 1000) if d.get("ready") else None,
                    alias_urls=[f"https://{alias}" for alias in d.get("alias", [])],
                ))

            return deployments

    async def get_latest_deployment(self, project_id: str) -> Optional[VercelDeployment]:
        """Get the latest deployment for a project."""
        deployments = await self.list_deployments(project_id, limit=1)
        return deployments[0] if deployments else None

    async def wait_for_deployment(
        self,
        deployment_id: str,
        timeout_seconds: int = 300,
        poll_interval: int = 5,
    ) -> VercelDeployment:
        """
        Wait for a deployment to complete.

        Args:
            deployment_id: Deployment ID
            timeout_seconds: Maximum time to wait
            poll_interval: Seconds between status checks

        Returns:
            VercelDeployment with final status

        Raises:
            TimeoutError if deployment doesn't complete in time
            ValueError if deployment fails
        """
        import asyncio

        start_time = asyncio.get_event_loop().time()

        while True:
            deployment = await self.get_deployment(deployment_id)

            if deployment.state == "READY":
                logger.info(f"Deployment {deployment_id} is ready: {deployment.url}")
                return deployment

            if deployment.state == "ERROR":
                raise ValueError(f"Deployment {deployment_id} failed")

            if deployment.state == "CANCELED":
                raise ValueError(f"Deployment {deployment_id} was canceled")

            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed > timeout_seconds:
                raise TimeoutError(f"Deployment {deployment_id} timed out after {timeout_seconds}s")

            logger.debug(f"Deployment {deployment_id} state: {deployment.state}, waiting...")
            await asyncio.sleep(poll_interval)

    async def delete_project(self, project_id: str) -> bool:
        """Delete a project (use with caution!)."""
        async with httpx.AsyncClient() as client:
            response = await client.delete(
                f"{self.BASE_URL}/v9/projects/{project_id}",
                headers=self._get_headers(),
                params=self._get_params(),
            )
            return response.status_code == 204


# Singleton instance
vercel_client = VercelClient()
