import pytest
from backend.analytics.cost_tracker import CostTracker


@pytest.fixture
def tracker(tmp_path):
    return CostTracker(db_path=str(tmp_path / "test.db"))


def test_creates_tables(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "requests" in tables
    assert "daily_aggregates" in tables
    conn.close()


def test_requests_schema(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(requests)").fetchall()}
    expected = {"id", "timestamp", "record_type", "model", "tier", "provider",
                "cost", "input_tokens", "output_tokens",
                "classification_method", "confidence", "prompt_length"}
    assert expected <= cols
    conn.close()


def test_daily_aggregates_schema(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(daily_aggregates)").fetchall()}
    expected = {"date", "model", "tier", "provider",
                "total_requests", "total_input_tokens", "total_output_tokens", "total_cost"}
    assert expected <= cols
    conn.close()


def test_requests_not_null_constraints(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    info = {row[1]: {"notnull": row[3]} for row in conn.execute("PRAGMA table_info(requests)").fetchall()}
    for col in ("timestamp", "record_type", "model", "tier", "provider",
                "cost", "classification_method", "confidence", "prompt_length"):
        assert info[col]["notnull"] == 1, f"{col} should be NOT NULL"
    conn.close()


def test_daily_aggregates_primary_key(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    pk_cols = {row[1] for row in conn.execute("PRAGMA table_info(daily_aggregates)").fetchall() if row[5] > 0}
    assert pk_cols == {"date", "model", "tier", "provider"}
    conn.close()


def test_record_inserts_request(tracker):
    tracker.record(
        record_type="user_request",
        cost=0.001,
        model="claude-haiku-4.5",
        tier="budget",
        provider="anthropic",
        classification_method="rules",
        confidence=0.9,
        prompt_length=42,
        input_tokens=100,
        output_tokens=200,
    )
    rows = tracker.get_requests()
    assert len(rows) == 1
    row = rows[0]
    assert row["record_type"] == "user_request"
    assert row["cost"] == pytest.approx(0.001)
    assert row["model"] == "claude-haiku-4.5"
    assert row["tier"] == "budget"
    assert row["input_tokens"] == 100
    assert row["output_tokens"] == 200


def test_record_with_null_tokens(tracker):
    tracker.record(
        record_type="user_request",
        cost=0.002,
        model="claude-sonnet-4-6",
        tier="mid",
        provider="anthropic",
        classification_method="rules",
        confidence=0.8,
        prompt_length=100,
    )
    rows = tracker.get_requests()
    assert rows[0]["input_tokens"] is None
    assert rows[0]["output_tokens"] is None


def test_record_upserts_daily_aggregate(tracker):
    for _ in range(3):
        tracker.record(
            record_type="user_request",
            cost=0.001,
            model="claude-haiku-4.5",
            tier="budget",
            provider="anthropic",
            classification_method="rules",
            confidence=0.9,
            prompt_length=42,
            input_tokens=100,
            output_tokens=50,
        )
    daily = tracker.get_daily_breakdown()
    assert len(daily) == 1
    row = daily[0]
    assert row["total_requests"] == 3
    assert row["total_cost"] == pytest.approx(0.003)
    assert row["total_input_tokens"] == 300
    assert row["total_output_tokens"] == 150


def test_get_stats_totals(tracker):
    tracker.record(
        record_type="user_request", cost=0.010,
        model="claude-opus-4-6", tier="premium", provider="anthropic",
        classification_method="rules", confidence=0.9, prompt_length=200,
        input_tokens=500, output_tokens=300,
    )
    tracker.record(
        record_type="classification", cost=0.001,
        model="claude-haiku-4.5", tier="budget", provider="anthropic",
        classification_method="ai", confidence=0.55, prompt_length=200,
        input_tokens=100, output_tokens=50,
    )
    stats = tracker.get_stats()
    assert stats["total_requests"] == 2
    assert stats["total_cost"] == pytest.approx(0.011)
    assert stats["total_input_tokens"] == 600
    assert stats["total_output_tokens"] == 350


def test_get_stats_by_tier(tracker):
    tracker.record(
        record_type="user_request", cost=0.010,
        model="claude-opus-4-6", tier="premium", provider="anthropic",
        classification_method="rules", confidence=0.9, prompt_length=200,
    )
    tracker.record(
        record_type="user_request", cost=0.001,
        model="claude-haiku-4.5", tier="budget", provider="anthropic",
        classification_method="rules", confidence=0.9, prompt_length=50,
    )
    stats = tracker.get_stats()
    tiers = {t["tier"]: t for t in stats["by_tier"]}
    assert "premium" in tiers
    assert "budget" in tiers
    assert tiers["premium"]["cost"] == pytest.approx(0.010)


def test_get_stats_date_filter(tracker):
    tracker.record(
        record_type="user_request", cost=0.005,
        model="claude-sonnet-4-6", tier="mid", provider="anthropic",
        classification_method="rules", confidence=0.8, prompt_length=100,
    )
    from datetime import date
    today = date.today().isoformat()
    stats = tracker.get_stats(start_date=today, end_date=today)
    assert stats["total_requests"] == 1
    stats_future = tracker.get_stats(start_date="2099-01-01")
    assert stats_future["total_requests"] == 0


def test_sessions_table_created(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    assert "sessions" in tables
    conn.close()


def test_sessions_schema(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    expected = {
        "id", "timestamp", "session_id", "user_id", "prompt",
        "user_selected_model", "promptiq_classifier", "classifier_confidence",
        "cost_for_promptiq_classifier", "trend_ai_model", "time_taken_ms",
        "cost_for_trend_ai_model", "total_cost_incurred", "total_input_tokens",
        "total_output_tokens", "estimated_savings",
    }
    assert expected <= cols
    conn.close()


def test_record_session_inserts_row(tracker):
    tracker.record_session(
        timestamp="2026-03-31T10:00:00+00:00",
        session_id="abc-123",
        user_id="user1",
        prompt="what is python?",
        user_selected_model="claude-4.5-haiku",
        promptiq_classifier="rulebase",
        classifier_confidence=None,
        cost_for_promptiq_classifier=None,
        trend_ai_model="claude-haiku-4-5",
        time_taken_ms=250.5,
        cost_for_trend_ai_model=0.0005,
        total_cost_incurred=0.0005,
        total_input_tokens=100,
        total_output_tokens=50,
        estimated_savings=0.0001,
    )
    rows = tracker.get_sessions()
    assert len(rows) == 1
    row = rows[0]
    assert row["session_id"] == "abc-123"
    assert row["prompt"] == "what is python?"
    assert row["promptiq_classifier"] == "rulebase"
    assert row["classifier_confidence"] is None
    assert row["cost_for_promptiq_classifier"] is None
    assert row["estimated_savings"] == pytest.approx(0.0001)


def test_record_session_rulebase_nulls(tracker):
    """Rule-based classifier sets confidence and classifier cost to None."""
    tracker.record_session(
        timestamp="2026-03-31T10:00:00+00:00",
        session_id="xyz-456",
        user_id=None,
        prompt="hello",
        user_selected_model=None,
        promptiq_classifier="rulebase",
        classifier_confidence=None,
        cost_for_promptiq_classifier=None,
        trend_ai_model="claude-haiku-4-5",
        time_taken_ms=50.0,
        cost_for_trend_ai_model=0.0002,
        total_cost_incurred=0.0002,
        total_input_tokens=None,
        total_output_tokens=None,
        estimated_savings=None,
    )
    rows = tracker.get_sessions()
    assert rows[0]["estimated_savings"] is None
    assert rows[0]["user_id"] is None


def test_get_sessions_pagination(tracker):
    for i in range(5):
        tracker.record_session(
            timestamp=f"2026-03-31T10:0{i}:00+00:00",
            session_id=f"id-{i}",
            user_id=None,
            prompt=f"prompt {i}",
            user_selected_model=None,
            promptiq_classifier="rulebase",
            classifier_confidence=None,
            cost_for_promptiq_classifier=None,
            trend_ai_model="claude-haiku-4-5",
            time_taken_ms=100.0,
            cost_for_trend_ai_model=0.001,
            total_cost_incurred=0.001,
            total_input_tokens=None,
            total_output_tokens=None,
            estimated_savings=None,
        )
    assert len(tracker.get_sessions(limit=2, offset=0)) == 2
    assert len(tracker.get_sessions(limit=2, offset=2)) == 2
    assert len(tracker.get_sessions(limit=10, offset=4)) == 1
