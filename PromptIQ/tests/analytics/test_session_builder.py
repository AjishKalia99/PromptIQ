import pytest
import time
from backend.analytics.session_builder import SessionBuilder


@pytest.fixture
def tracker(tmp_path):
    from backend.analytics.cost_tracker import CostTracker
    return CostTracker(db_path=str(tmp_path / "test.db"))


def make_builder(**overrides) -> SessionBuilder:
    defaults = dict(
        session_id="sess-1",
        user_id="user1",
        prompt="what is python?",
        user_selected_model="claude-4.5-haiku",
        promptiq_classifier="rulebase",
        classifier_confidence=None,
        cost_for_promptiq_classifier=None,
        trend_ai_model="claude-haiku-4-5",
        start_time=time.time() - 0.3,   # 300ms ago
    )
    defaults.update(overrides)
    return SessionBuilder(**defaults)


def test_finalize_writes_session_row(tracker):
    builder = make_builder()
    builder.cost_for_trend_ai_model = 0.0005
    builder.total_input_tokens = 100
    builder.total_output_tokens = 50
    builder.finalize(tracker)

    rows = tracker.get_sessions()
    assert len(rows) == 1
    assert rows[0]["session_id"] == "sess-1"
    assert rows[0]["cost_for_trend_ai_model"] == pytest.approx(0.0005)
    assert rows[0]["total_input_tokens"] == 100
    assert rows[0]["total_output_tokens"] == 50


def test_finalize_calculates_total_cost(tracker):
    builder = make_builder(
        promptiq_classifier="claude-haiku-4-5",
        classifier_confidence=0.85,
        cost_for_promptiq_classifier=0.0001,
    )
    builder.cost_for_trend_ai_model = 0.0005
    builder.finalize(tracker)

    rows = tracker.get_sessions()
    assert rows[0]["total_cost_incurred"] == pytest.approx(0.0006)


def test_finalize_calculates_estimated_savings(tracker):
    # claude-4.5-haiku: input=0.001/1K, output=0.005/1K
    # original cost: (100 * 0.001 + 50 * 0.005) / 1000 = (0.1 + 0.25) / 1000 = 0.00035
    # trend cost: 0.0002
    # savings: 0.00035 - 0.0002 = 0.00015
    builder = make_builder(user_selected_model="claude-4.5-haiku")
    builder.cost_for_trend_ai_model = 0.0002
    builder.total_input_tokens = 100
    builder.total_output_tokens = 50
    builder.finalize(tracker)

    rows = tracker.get_sessions()
    assert rows[0]["estimated_savings"] == pytest.approx(0.00015)


def test_finalize_savings_none_when_tokens_missing(tracker):
    builder = make_builder()
    builder.cost_for_trend_ai_model = 0.0005
    # no tokens set — remain None
    builder.finalize(tracker)

    rows = tracker.get_sessions()
    assert rows[0]["estimated_savings"] is None


def test_finalize_savings_none_when_model_unknown(tracker):
    builder = make_builder(user_selected_model="gpt-4-turbo")
    builder.cost_for_trend_ai_model = 0.0005
    builder.total_input_tokens = 100
    builder.total_output_tokens = 50
    builder.finalize(tracker)

    rows = tracker.get_sessions()
    assert rows[0]["estimated_savings"] is None


def test_finalize_records_latency(tracker):
    builder = make_builder(start_time=time.time() - 0.5)  # 500ms ago
    builder.cost_for_trend_ai_model = 0.0001
    builder.finalize(tracker)

    rows = tracker.get_sessions()
    # Should be approximately 500ms, allow wide tolerance
    assert rows[0]["time_taken_ms"] >= 400
    assert rows[0]["time_taken_ms"] <= 2000
