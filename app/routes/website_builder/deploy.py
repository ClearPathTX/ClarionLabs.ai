"""
Website Builder Deployment API - GitHub and Vercel deployment

Endpoints for deploying websites to GitHub repositories
and Vercel for hosting.
"""
import asyncio
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_clearpath_employee
from app.db.session import get_db
from app.models.sqlalchemy_models import User, Website, WebsiteDeployment
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

from .schemas import DeployRequest, DeploymentResponse
from .codegen import _generate_nextjs_project

router = APIRouter(tags=["Website Builder - Deployment"])


# =============================================================================
# DEPLOYMENT ENDPOINTS
# =============================================================================

@router.post("/{website_id}/deploy", response_model=DeploymentResponse)
async def deploy_website(
    website_id: int,
    request: DeployRequest = None,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Deploy a website to GitHub + Vercel.

    Process:
    1. Generate Next.js project files
    2. Create GitHub repository (if needed)
    3. Push code to GitHub
    4. Create/link Vercel project
    5. Deployment triggers automatically on push

    Returns deployment details with preview URL.
    """
    from app.integrations.github_client import github_client
    from app.integrations.vercel_client import vercel_client

    deploy_q = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    )
    deploy_q = apply_org_filter(deploy_q, Website, ctx.org_id)
    website = deploy_q.first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    # Check for required tokens
    if not settings.GITHUB_TOKEN:
        raise HTTPException(status_code=500, detail="GitHub token not configured")
    if not settings.VERCEL_TOKEN:
        raise HTTPException(status_code=500, detail="Vercel token not configured")

    # Generate repo name
    repo_name = request.repo_name if request and request.repo_name else website.name.lower().replace(' ', '-')
    repo_name = ''.join(c if c.isalnum() or c == '-' else '-' for c in repo_name)

    # Create deployment record
    deployment = WebsiteDeployment(
        website_id=website_id,
        status="pending",
        github_repo=repo_name,
    )
    db.add(deployment)
    db.commit()
    db.refresh(deployment)

    try:
        # Step 1: Generate project files
        logger.info(f"Generating project files for website {website_id}")
        project_files = _generate_nextjs_project(website)

        # Step 2: Create GitHub repo
        logger.info(f"Creating GitHub repo: {repo_name}")
        deployment.status = "creating_repo"
        db.commit()

        github_repo = await github_client.create_repo(
            name=repo_name,
            description=website.description or f"Website built with ClearPath",
            private=request.private if request else True,
            auto_init=False,
        )

        deployment.github_repo = github_repo.full_name
        db.commit()

        # Step 3: Push code to GitHub
        logger.info(f"Pushing code to {github_repo.full_name}")
        deployment.status = "pushing_code"
        db.commit()

        commit = await github_client.push_files(
            repo_name=repo_name,
            files=project_files,
            commit_message="Initial deployment from ClearPath Website Builder",
            branch="main",
        )

        logger.info(f"Code pushed: {commit.sha}")

        # Step 4: Create Vercel project
        logger.info(f"Creating Vercel project for {github_repo.full_name}")
        deployment.status = "creating_vercel_project"
        db.commit()

        vercel_project = await vercel_client.create_project(
            name=repo_name,
            github_repo=github_repo.full_name,
            framework="nextjs",
        )

        deployment.vercel_project_id = vercel_project.id
        db.commit()

        # Step 5: Wait for deployment to complete
        logger.info(f"Waiting for Vercel deployment...")
        deployment.status = "building"
        db.commit()

        # Give Vercel a moment to pick up the push
        await asyncio.sleep(5)

        # Get the latest deployment
        latest = await vercel_client.get_latest_deployment(vercel_project.id)

        if latest:
            try:
                # Wait for it to complete
                final_deployment = await vercel_client.wait_for_deployment(
                    latest.id,
                    timeout_seconds=180,
                    poll_interval=5,
                )

                deployment.status = "live"
                deployment.preview_url = final_deployment.url
                deployment.production_url = final_deployment.alias_urls[0] if final_deployment.alias_urls else final_deployment.url
                deployment.deployed_at = datetime.now()

            except TimeoutError:
                # Deployment is still building but we can return
                deployment.status = "building"
                deployment.preview_url = latest.url

            except ValueError as e:
                deployment.status = "failed"
                deployment.build_logs = str(e)
        else:
            # No deployment found yet, might still be queued
            deployment.status = "pending"

        # Update website status
        if deployment.status == "live":
            website.status = "published"

        db.commit()
        db.refresh(deployment)

        logger.info(f"Deployment complete: {deployment.preview_url}")

        return DeploymentResponse(
            id=deployment.id,
            website_id=deployment.website_id,
            github_repo=deployment.github_repo,
            vercel_project_id=deployment.vercel_project_id,
            status=deployment.status,
            preview_url=deployment.preview_url,
            production_url=deployment.production_url,
            build_logs=deployment.build_logs,
            deployed_at=deployment.deployed_at,
            created_at=deployment.created_at,
        )

    except Exception as e:
        logger.error(f"Deployment failed: {e}")
        deployment.status = "failed"
        deployment.build_logs = str(e)
        db.commit()
        raise HTTPException(status_code=500, detail=f"Deployment failed: {str(e)}")


@router.get("/{website_id}/deployments", response_model=List[DeploymentResponse])
async def list_deployments(
    website_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """List all deployments for a website."""
    list_dep_q = db.query(Website).filter(
        Website.id == website_id,
        Website.user_id == current_user.id
    )
    list_dep_q = apply_org_filter(list_dep_q, Website, ctx.org_id)
    website = list_dep_q.first()

    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return [
        DeploymentResponse(
            id=d.id,
            website_id=d.website_id,
            github_repo=d.github_repo,
            vercel_project_id=d.vercel_project_id,
            status=d.status,
            preview_url=d.preview_url,
            production_url=d.production_url,
            build_logs=d.build_logs,
            deployed_at=d.deployed_at,
            created_at=d.created_at,
        )
        for d in website.deployments
    ]


@router.get("/deployments/{deployment_id}/status", response_model=DeploymentResponse)
async def get_deployment_status(
    deployment_id: int,
    current_user: User = Depends(get_current_clearpath_employee),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get the current status of a deployment."""
    from app.integrations.vercel_client import vercel_client

    deployment = db.query(WebsiteDeployment).join(Website).filter(
        WebsiteDeployment.id == deployment_id,
        Website.user_id == current_user.id
    ).first()

    if not deployment:
        raise HTTPException(status_code=404, detail="Deployment not found")

    # If still building, check Vercel for updates
    if deployment.status == "building" and deployment.vercel_project_id:
        try:
            latest = await vercel_client.get_latest_deployment(deployment.vercel_project_id)
            if latest:
                if latest.state == "READY":
                    deployment.status = "live"
                    deployment.preview_url = latest.url
                    deployment.production_url = latest.alias_urls[0] if latest.alias_urls else latest.url
                    deployment.deployed_at = datetime.now()
                    db.commit()
                elif latest.state == "ERROR":
                    deployment.status = "failed"
                    db.commit()
        except Exception as e:
            logger.warning(f"Failed to check Vercel status: {e}")

    return DeploymentResponse(
        id=deployment.id,
        website_id=deployment.website_id,
        github_repo=deployment.github_repo,
        vercel_project_id=deployment.vercel_project_id,
        status=deployment.status,
        preview_url=deployment.preview_url,
        production_url=deployment.production_url,
        build_logs=deployment.build_logs,
        deployed_at=deployment.deployed_at,
        created_at=deployment.created_at,
    )
