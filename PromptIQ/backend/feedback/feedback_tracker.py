"""SQLite-backed feedback tracking for PromptIQ user feedback."""

import sqlite3
import threading
from datetime import datetime, timezone
from typing import List, Optional


class FeedbackTracker:
    """Tracks user feedback for prompt classifications in SQLite."""

    def __init__(self, db_path: str = "promptiq_feedback.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._setup_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _setup_db(self) -> None:
        with self._lock:
            with self._get_conn() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS feedback (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        prompt TEXT NOT NULL,
                        classification TEXT NOT NULL,
                        user_wanted_classification TEXT NOT NULL
                    )
                """)
                
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS feedback_aggregates (
                        classification TEXT NOT NULL,
                        user_wanted_classification TEXT NOT NULL,
                        count INTEGER NOT NULL DEFAULT 0,
                        PRIMARY KEY (classification, user_wanted_classification)
                    )
                """)

    def record_feedback(
        self,
        session_id: str,
        user_id: str,
        prompt: str,
        classification: str,
        user_wanted_classification: str,
    ) -> None:
        """Record a new feedback entry."""
        timestamp_str = datetime.now(timezone.utc).isoformat()

        with self._lock:
            with self._get_conn() as conn:
                # Insert the feedback record
                conn.execute("""
                    INSERT INTO feedback (
                        timestamp, session_id, user_id, prompt,
                        classification, user_wanted_classification
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (timestamp_str, session_id, user_id, prompt,
                      classification, user_wanted_classification))

                # Update aggregates
                conn.execute("""
                    INSERT INTO feedback_aggregates (
                        classification, user_wanted_classification, count
                    ) VALUES (?, ?, 1)
                    ON CONFLICT(classification, user_wanted_classification) DO UPDATE SET
                        count = count + 1
                """, (classification, user_wanted_classification))

    def get_feedback(
        self, 
        limit: int = 100, 
        offset: int = 0,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None
    ) -> List[dict]:
        """Get feedback entries with optional filtering."""
        conditions: List[str] = []
        params: List[str] = []
        
        if user_id:
            conditions.append("user_id = ?")
            params.append(user_id)
        if session_id:
            conditions.append("session_id = ?")
            params.append(session_id)
            
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        params.extend([limit, offset])

        with self._get_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM feedback {where} ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                params
            ).fetchall()
            return [dict(row) for row in rows]

    def get_feedback_stats(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> dict:
        """Get feedback statistics with optional date filtering."""
        conditions: List[str] = []
        params: List[str] = []
        
        if start_date:
            conditions.append("DATE(timestamp) >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("DATE(timestamp) <= ?")
            params.append(end_date)
            
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        with self._get_conn() as conn:
            # Total feedback count
            total_feedback = conn.execute(
                f"SELECT COUNT(*) as count FROM feedback {where}", params
            ).fetchone()["count"]

            # Accuracy stats (where classification matches user_wanted_classification)
            accuracy_stats = conn.execute(f"""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN classification = user_wanted_classification THEN 1 ELSE 0 END) as correct,
                    ROUND(
                        100.0 * SUM(CASE WHEN classification = user_wanted_classification THEN 1 ELSE 0 END) / COUNT(*),
                        2
                    ) as accuracy_percentage
                FROM feedback {where}
            """, params).fetchone()

            # Most common misclassifications
            misclassifications = conn.execute(f"""
                SELECT 
                    classification,
                    user_wanted_classification,
                    COUNT(*) as count
                FROM feedback 
                {where} {'AND' if where else 'WHERE'} classification != user_wanted_classification
                GROUP BY classification, user_wanted_classification
                ORDER BY count DESC
                LIMIT 10
            """, params).fetchall()

            # Classification distribution
            classification_dist = conn.execute(f"""
                SELECT 
                    classification,
                    COUNT(*) as count
                FROM feedback {where}
                GROUP BY classification
                ORDER BY count DESC
            """, params).fetchall()

            return {
                "total_feedback": total_feedback,
                "accuracy": {
                    "total": accuracy_stats["total"] or 0,
                    "correct": accuracy_stats["correct"] or 0,
                    "accuracy_percentage": accuracy_stats["accuracy_percentage"] or 0.0
                },
                "top_misclassifications": [dict(row) for row in misclassifications],
                "classification_distribution": [dict(row) for row in classification_dist]
            }

    def get_user_feedback(self, user_id: str) -> List[dict]:
        """Get all feedback for a specific user."""
        return self.get_feedback(user_id=user_id, limit=1000)

    def get_session_feedback(self, session_id: str) -> List[dict]:
        """Get all feedback for a specific session."""
        return self.get_feedback(session_id=session_id, limit=1000)