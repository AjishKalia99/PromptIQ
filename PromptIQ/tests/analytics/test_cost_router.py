import pytest
from fastapi.testclient import TestClient
from fastapi import FastAPI
from backend.analytics.cost_router import router, set_tracker
from backend.analytics.cost_tracker import CostTracker


@pytest.fixture
def client(tmp_path):
    tracker = CostTracker(db_path=str(tmp_path / "test.db"))
    set_tracker(tracker)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app), tracker


def test_get_requests_empty(client):
    test_client, _ = client
    resp = test_client.get("/costs/requests")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_requests_returns_data(client):
    test_client, tracker = client
    tracker.record(
        record_type="user_request", cost=0.001,
        model="claude-haiku-4.5", tier="budget", provider="anthropic",
        classification_method="rules", confidence=0.9, prompt_length=42,
    )
    resp = test_client.get("/costs/requests")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["record_type"] == "user_request"


def test_get_requests_pagination(client):
    test_client, tracker = client
    for i in range(5):
        tracker.record(
            record_type="user_request", cost=0.001,
            model="claude-haiku-4.5", tier="budget", provider="anthropic",
            classification_method="rules", confidence=0.9, prompt_length=i,
        )
    resp = test_client.get("/costs/requests?limit=2&offset=0")
    assert len(resp.json()) == 2
    resp2 = test_client.get("/costs/requests?limit=2&offset=2")
    assert len(resp2.json()) == 2


def test_get_stats(client):
    test_client, tracker = client
    tracker.record(
        record_type="user_request", cost=0.005,
        model="claude-sonnet-4-6", tier="mid", provider="anthropic",
        classification_method="rules", confidence=0.8, prompt_length=100,
    )
    resp = test_client.get("/costs/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_requests"] == 1
    assert data["total_cost"] == pytest.approx(0.005)
    assert "by_tier" in data
    assert "by_model" in data
    assert "by_type" in data


def test_get_stats_date_filter(client):
    test_client, tracker = client
    tracker.record(
        record_type="user_request", cost=0.005,
        model="claude-sonnet-4-6", tier="mid", provider="anthropic",
        classification_method="rules", confidence=0.8, prompt_length=100,
    )
    resp = test_client.get("/costs/stats?start_date=2099-01-01")
    assert resp.json()["total_requests"] == 0


def test_get_daily(client):
    test_client, tracker = client
    tracker.record(
        record_type="user_request", cost=0.001,
        model="claude-haiku-4.5", tier="budget", provider="anthropic",
        classification_method="rules", confidence=0.9, prompt_length=42,
    )
    resp = test_client.get("/costs/daily")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["total_requests"] == 1


def test_get_sessions_empty(client):
    test_client, _ = client
    resp = test_client.get("/costs/sessions")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_sessions_returns_data(client):
    test_client, tracker = client
    tracker.record_session(
        timestamp="2026-03-31T10:00:00+00:00",
        session_id="abc-1",
        user_id="u1",
        prompt="test",
        user_selected_model="claude-4.5-haiku",
        promptiq_classifier="rulebase",
        classifier_confidence=None,
        cost_for_promptiq_classifier=None,
        trend_ai_model="claude-haiku-4-5",
        time_taken_ms=200.0,
        cost_for_trend_ai_model=0.001,
        total_cost_incurred=0.001,
        total_input_tokens=50,
        total_output_tokens=25,
        estimated_savings=0.0002,
    )
    resp = test_client.get("/costs/sessions")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["session_id"] == "abc-1"
    assert data[0]["estimated_savings"] == pytest.approx(0.0002)
