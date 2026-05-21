"""Cross-facility benchmark endpoint (Epic 12 Phase 5.1).

GET /benchmark/facilities — returns per-facility KPI rankings, deltas
vs org average, and outlier alerts for the requested date range.

Auth: org admins / owners only (require_admin_role from feature_gate).
Single-facility orgs get a 200 with one row and no rank fields.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.services.benchmark_service import (
    SUPPORTED_METRICS,
    compute_facility_benchmark,
)


router = APIRouter(tags=["Benchmark"])


def _parse_iso_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {field}: '{value}' (expected YYYY-MM-DD)",
        )


@router.get("/facilities")
async def get_benchmark_facilities(
    start_date: str = Query(..., description="Inclusive start date (YYYY-MM-DD)"),
    end_date: str = Query(..., description="Inclusive end date (YYYY-MM-DD)"),
    metrics: Optional[str] = Query(
        None,
        description=(
            "Comma-separated metric list. Defaults to all supported metrics: "
            + ",".join(SUPPORTED_METRICS)
        ),
    ),
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Return per-facility KPI rankings for the org.

    Org admins only. Single-facility orgs see a single-row payload with
    no rank/percentile (no comparison possible).
    """
    start = _parse_iso_date(start_date, "start_date")
    end = _parse_iso_date(end_date, "end_date")
    if end < start:
        raise HTTPException(
            status_code=400,
            detail=f"end_date ({end}) must be on or after start_date ({start})",
        )
    if (end - start) > timedelta(days=366):
        raise HTTPException(
            status_code=400,
            detail="date range is capped at 366 days",
        )

    metric_list: Optional[list[str]] = None
    if metrics:
        metric_list = [m.strip() for m in metrics.split(",") if m.strip()]
        unknown = [m for m in metric_list if m not in SUPPORTED_METRICS]
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"unknown metric(s): {', '.join(unknown)}. "
                    f"supported: {', '.join(SUPPORTED_METRICS)}"
                ),
            )

    try:
        return compute_facility_benchmark(
            db,
            org_id=ctx.org_id,
            start_date=start,
            end_date=end,
            metrics=metric_list,
        )
    except Exception as e:
        logger.exception(
            f"[BENCHMARK] /facilities failed for org={ctx.org_id}: {e}"
        )
        raise HTTPException(status_code=500, detail="benchmark computation failed")
