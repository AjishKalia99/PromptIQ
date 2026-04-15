"""FastAPI router exposing cost tracking endpoints."""

from typing import Optional

from fastapi import APIRouter, Query
from backend.analytics.cost_tracker import CostTracker

router = APIRouter(prefix="/costs", tags=["costs"])

_tracker: Optional[CostTracker] = None


def set_tracker(tracker: CostTracker) -> None:
    """Set the CostTracker instance (called at app startup)."""
    global _tracker
    _tracker = tracker


def _get_tracker() -> CostTracker:
    if _tracker is None:
        raise RuntimeError("CostTracker not initialized — call set_tracker() at startup")
    return _tracker


@router.get("/requests")
async def list_requests(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """Paginated raw request log."""
    return _get_tracker().get_requests(limit=limit, offset=offset)


@router.get("/stats")
async def get_stats(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
):
    """Cost totals with per-tier, per-model, and per-type breakdowns."""
    return _get_tracker().get_stats(start_date=start_date, end_date=end_date)


@router.get("/daily")
async def get_daily():
    """Daily aggregate rows."""
    return _get_tracker().get_daily_breakdown()


@router.get("/sessions")
async def list_sessions(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """Paginated sessions log with per-request cost and savings data."""
    return _get_tracker().get_sessions(limit=limit, offset=offset)
