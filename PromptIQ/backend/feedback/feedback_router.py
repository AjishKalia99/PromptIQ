"""FastAPI router exposing feedback storage and retrieval endpoints."""

from typing import Optional

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from backend.feedback.feedback_tracker import FeedbackTracker

router = APIRouter(prefix="/feedback", tags=["feedback"])

_tracker: Optional[FeedbackTracker] = None


class FeedbackRequest(BaseModel):
    """Request model for storing feedback."""
    session_id: str
    user_id: str
    prompt: str
    classification: str
    user_wanted_classification: str


def set_tracker(tracker: FeedbackTracker) -> None:
    """Set the FeedbackTracker instance (called at app startup)."""
    global _tracker
    _tracker = tracker


def _get_tracker() -> FeedbackTracker:
    if _tracker is None:
        raise RuntimeError("FeedbackTracker not initialized — call set_tracker() at startup")
    return _tracker


@router.post("/store")
async def store_feedback(feedback: FeedbackRequest):
    """Store user feedback for a prompt classification."""
    try:
        _get_tracker().record_feedback(
            session_id=feedback.session_id,
            user_id=feedback.user_id,
            prompt=feedback.prompt,
            classification=feedback.classification,
            user_wanted_classification=feedback.user_wanted_classification
        )
        return {"status": "success", "message": "Feedback recorded successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to store feedback: {str(e)}")


@router.get("/list")
async def list_feedback(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    user_id: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),
):
    """Get paginated feedback entries with optional filtering by user_id or session_id."""
    return _get_tracker().get_feedback(
        limit=limit, 
        offset=offset, 
        user_id=user_id, 
        session_id=session_id
    )


@router.get("/stats")
async def get_feedback_stats(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
):
    """Get feedback statistics including accuracy metrics and misclassification patterns."""
    return _get_tracker().get_feedback_stats(start_date=start_date, end_date=end_date)


@router.get("/user/{user_id}")
async def get_user_feedback(user_id: str):
    """Get all feedback for a specific user."""
    return _get_tracker().get_user_feedback(user_id)


@router.get("/session/{session_id}")
async def get_session_feedback(session_id: str):
    """Get all feedback for a specific session."""
    return _get_tracker().get_session_feedback(session_id)