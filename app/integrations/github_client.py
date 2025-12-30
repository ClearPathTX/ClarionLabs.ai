"""
GitHub Client - Create repositories and push code

Features:
- Create new repositories
- Push files to repositories
- Create branches
- Handle authentication via personal access token
"""
import base64
from typing import Dict, List, Optional
from dataclasses import dataclass

import httpx
from loguru import logger

from app.core.config import settings


@dataclass
class GitHubRepo:
    """GitHub repository info"""
    id: int
    name: str
    full_name: str
    html_url: str
    clone_url: str
    default_branch: str


@dataclass
class GitHubCommit:
    """GitHub commit info"""
    sha: str
    url: str
    message: str


class GitHubClient:
    """Client for GitHub API operations."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: Optional[str] = None):
        self.token = token or settings.GITHUB_TOKEN
        if not self.token:
            logger.warning("GitHub token not configured - deployments will fail")

    def _get_headers(self) -> Dict[str, str]:
        """Get headers for API requests."""
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def get_user(self) -> Dict:
        """Get the authenticated user info."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/user",
                headers=self._get_headers(),
            )
            response.raise_for_status()
            return response.json()

    async def create_repo(
        self,
        name: str,
        description: str = "",
        private: bool = False,
        auto_init: bool = False,
    ) -> GitHubRepo:
        """
        Create a new GitHub repository.

        Args:
            name: Repository name
            description: Repository description
            private: Whether the repo should be private
            auto_init: Whether to initialize with a README

        Returns:
            GitHubRepo with repository details
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.BASE_URL}/user/repos",
                headers=self._get_headers(),
                json={
                    "name": name,
                    "description": description,
                    "private": private,
                    "auto_init": auto_init,
                },
            )

            if response.status_code == 422:
                # Repository might already exist
                error = response.json()
                if "already exists" in str(error.get("errors", [])):
                    logger.info(f"Repository {name} already exists, fetching it")
                    return await self.get_repo(name)
                raise ValueError(f"Failed to create repo: {error}")

            response.raise_for_status()
            data = response.json()

            return GitHubRepo(
                id=data["id"],
                name=data["name"],
                full_name=data["full_name"],
                html_url=data["html_url"],
                clone_url=data["clone_url"],
                default_branch=data.get("default_branch", "main"),
            )

    async def get_repo(self, repo_name: str, owner: Optional[str] = None) -> GitHubRepo:
        """Get repository details."""
        if not owner:
            user = await self.get_user()
            owner = user["login"]

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/repos/{owner}/{repo_name}",
                headers=self._get_headers(),
            )
            response.raise_for_status()
            data = response.json()

            return GitHubRepo(
                id=data["id"],
                name=data["name"],
                full_name=data["full_name"],
                html_url=data["html_url"],
                clone_url=data["clone_url"],
                default_branch=data.get("default_branch", "main"),
            )

    async def push_files(
        self,
        repo_name: str,
        files: Dict[str, str],
        commit_message: str = "Initial commit from Website Builder",
        branch: str = "main",
        owner: Optional[str] = None,
    ) -> GitHubCommit:
        """
        Push multiple files to a repository using the Git Trees API.

        Args:
            repo_name: Repository name
            files: Dict of {file_path: content}
            commit_message: Commit message
            branch: Branch to push to
            owner: Repository owner (defaults to authenticated user)

        Returns:
            GitHubCommit with commit details
        """
        if not owner:
            user = await self.get_user()
            owner = user["login"]

        async with httpx.AsyncClient(timeout=60.0) as client:
            # Get the current commit SHA for the branch (if exists)
            try:
                ref_response = await client.get(
                    f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/ref/heads/{branch}",
                    headers=self._get_headers(),
                )
                if ref_response.status_code == 200:
                    current_sha = ref_response.json()["object"]["sha"]
                    # Get the tree SHA from the commit
                    commit_response = await client.get(
                        f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/commits/{current_sha}",
                        headers=self._get_headers(),
                    )
                    commit_response.raise_for_status()
                    base_tree_sha = commit_response.json()["tree"]["sha"]
                else:
                    current_sha = None
                    base_tree_sha = None
            except Exception:
                current_sha = None
                base_tree_sha = None

            # Create blobs for each file
            tree_items = []
            for file_path, content in files.items():
                # Create blob
                blob_response = await client.post(
                    f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/blobs",
                    headers=self._get_headers(),
                    json={
                        "content": base64.b64encode(content.encode()).decode(),
                        "encoding": "base64",
                    },
                )
                blob_response.raise_for_status()
                blob_sha = blob_response.json()["sha"]

                tree_items.append({
                    "path": file_path,
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob_sha,
                })

            # Create tree
            tree_payload = {"tree": tree_items}
            if base_tree_sha:
                tree_payload["base_tree"] = base_tree_sha

            tree_response = await client.post(
                f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/trees",
                headers=self._get_headers(),
                json=tree_payload,
            )
            tree_response.raise_for_status()
            tree_sha = tree_response.json()["sha"]

            # Create commit
            commit_payload = {
                "message": commit_message,
                "tree": tree_sha,
            }
            if current_sha:
                commit_payload["parents"] = [current_sha]

            commit_response = await client.post(
                f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/commits",
                headers=self._get_headers(),
                json=commit_payload,
            )
            commit_response.raise_for_status()
            new_commit = commit_response.json()

            # Update or create reference
            if current_sha:
                # Update existing branch
                ref_response = await client.patch(
                    f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/refs/heads/{branch}",
                    headers=self._get_headers(),
                    json={"sha": new_commit["sha"]},
                )
            else:
                # Create new branch
                ref_response = await client.post(
                    f"{self.BASE_URL}/repos/{owner}/{repo_name}/git/refs",
                    headers=self._get_headers(),
                    json={
                        "ref": f"refs/heads/{branch}",
                        "sha": new_commit["sha"],
                    },
                )

            ref_response.raise_for_status()

            logger.info(f"Pushed {len(files)} files to {owner}/{repo_name}")

            return GitHubCommit(
                sha=new_commit["sha"],
                url=new_commit["html_url"],
                message=commit_message,
            )

    async def delete_repo(self, repo_name: str, owner: Optional[str] = None) -> bool:
        """Delete a repository (use with caution!)."""
        if not owner:
            user = await self.get_user()
            owner = user["login"]

        async with httpx.AsyncClient() as client:
            response = await client.delete(
                f"{self.BASE_URL}/repos/{owner}/{repo_name}",
                headers=self._get_headers(),
            )
            return response.status_code == 204


# Singleton instance
github_client = GitHubClient()
