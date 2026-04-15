"""SQLite-backed cost tracking for PromptIQ API usage."""

import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, List, Optional


class CostTracker:
    """Tracks API costs per request and daily aggregates in SQLite."""

    def __init__(self, db_path: str = "promptiq_costs.db"):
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
                    CREATE TABLE IF NOT EXISTS requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        record_type TEXT NOT NULL,
                        model TEXT NOT NULL,
                        tier TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        cost REAL NOT NULL,
                        input_tokens INTEGER,
                        output_tokens INTEGER,
                        classification_method TEXT NOT NULL,
                        confidence REAL NOT NULL,
                        prompt_length INTEGER NOT NULL
                    )
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS daily_aggregates (
                        date TEXT NOT NULL,
                        model TEXT NOT NULL,
                        tier TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        total_requests INTEGER NOT NULL DEFAULT 0,
                        total_input_tokens INTEGER NOT NULL DEFAULT 0,
                        total_output_tokens INTEGER NOT NULL DEFAULT 0,
                        total_cost REAL NOT NULL DEFAULT 0.0,
                        PRIMARY KEY (date, model, tier, provider)
                    )
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        user_id TEXT,
                        prompt TEXT NOT NULL,
                        user_selected_model TEXT,
                        promptiq_classifier TEXT NOT NULL,
                        classifier_confidence REAL,
                        cost_for_promptiq_classifier REAL,
                        trend_ai_model TEXT NOT NULL,
                        time_taken_ms REAL NOT NULL,
                        cost_for_trend_ai_model REAL NOT NULL,
                        total_cost_incurred REAL NOT NULL,
                        total_input_tokens INTEGER,
                        total_output_tokens INTEGER,
                        estimated_savings REAL
                    )
                """)

    def record(
        self,
        record_type: str,
        cost: float,
        model: str,
        tier: str,
        provider: str,
        classification_method: str,
        confidence: float,
        prompt_length: int,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        **_: Any,
    ) -> None:
        now = datetime.now(timezone.utc)
        date_str = now.strftime("%Y-%m-%d")
        timestamp_str = now.isoformat()

        with self._lock:
            with self._get_conn() as conn:
                conn.execute("""
                    INSERT INTO requests (
                        timestamp, record_type, model, tier, provider,
                        cost, input_tokens, output_tokens,
                        classification_method, confidence, prompt_length
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (timestamp_str, record_type, model, tier, provider,
                      cost, input_tokens, output_tokens,
                      classification_method, confidence, prompt_length))

                conn.execute("""
                    INSERT INTO daily_aggregates (
                        date, model, tier, provider,
                        total_requests, total_input_tokens, total_output_tokens, total_cost
                    ) VALUES (?, ?, ?, ?, 1, COALESCE(?, 0), COALESCE(?, 0), ?)
                    ON CONFLICT(date, model, tier, provider) DO UPDATE SET
                        total_requests = total_requests + 1,
                        total_input_tokens = total_input_tokens + COALESCE(excluded.total_input_tokens, 0),
                        total_output_tokens = total_output_tokens + COALESCE(excluded.total_output_tokens, 0),
                        total_cost = total_cost + excluded.total_cost
                """, (date_str, model, tier, provider,
                      input_tokens, output_tokens, cost))

    def get_requests(self, limit: int = 100, offset: int = 0) -> List[dict]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM requests ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (limit, offset)
            ).fetchall()
            return [dict(row) for row in rows]

    def get_daily_breakdown(self) -> List[dict]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM daily_aggregates ORDER BY date DESC"
            ).fetchall()
            return [dict(row) for row in rows]

    def record_session(
        self,
        timestamp: str,
        session_id: str,
        user_id: Optional[str],
        prompt: str,
        user_selected_model: Optional[str],
        promptiq_classifier: str,
        classifier_confidence: Optional[float],
        cost_for_promptiq_classifier: Optional[float],
        trend_ai_model: str,
        time_taken_ms: float,
        cost_for_trend_ai_model: float,
        total_cost_incurred: float,
        total_input_tokens: Optional[int],
        total_output_tokens: Optional[int],
        estimated_savings: Optional[float],
    ) -> None:
        with self._lock:
            with self._get_conn() as conn:
                conn.execute("""
                    INSERT INTO sessions (
                        timestamp, session_id, user_id, prompt, user_selected_model,
                        promptiq_classifier, classifier_confidence, cost_for_promptiq_classifier,
                        trend_ai_model, time_taken_ms, cost_for_trend_ai_model,
                        total_cost_incurred, total_input_tokens, total_output_tokens, estimated_savings
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (timestamp, session_id, user_id, prompt, user_selected_model,
                      promptiq_classifier, classifier_confidence, cost_for_promptiq_classifier,
                      trend_ai_model, time_taken_ms, cost_for_trend_ai_model,
                      total_cost_incurred, total_input_tokens, total_output_tokens, estimated_savings))

    def get_sessions(self, limit: int = 100, offset: int = 0) -> list[dict]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (limit, offset)
            ).fetchall()
            return [dict(row) for row in rows]

    def get_stats(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> dict:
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
            totals = conn.execute(f"""
                SELECT
                    COUNT(*) as total_requests,
                    COALESCE(SUM(cost), 0.0) as total_cost,
                    COALESCE(SUM(input_tokens), 0) as total_input_tokens,
                    COALESCE(SUM(output_tokens), 0) as total_output_tokens
                FROM requests {where}
            """, params).fetchone()

            by_tier = conn.execute(f"""
                SELECT tier, COUNT(*) as requests, COALESCE(SUM(cost), 0.0) as cost
                FROM requests {where} GROUP BY tier
            """, params).fetchall()

            by_model = conn.execute(f"""
                SELECT model, COUNT(*) as requests, COALESCE(SUM(cost), 0.0) as cost
                FROM requests {where} GROUP BY model
            """, params).fetchall()

            by_type = conn.execute(f"""
                SELECT record_type, COUNT(*) as requests, COALESCE(SUM(cost), 0.0) as cost
                FROM requests {where} GROUP BY record_type
            """, params).fetchall()

            return {
                "total_requests": totals["total_requests"] or 0,
                "total_cost": totals["total_cost"] or 0.0,
                "total_input_tokens": totals["total_input_tokens"] or 0,
                "total_output_tokens": totals["total_output_tokens"] or 0,
                "by_tier": [dict(r) for r in by_tier],
                "by_model": [dict(r) for r in by_model],
                "by_type": [dict(r) for r in by_type],
            }
