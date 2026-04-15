import pytest
from fastapi.testclient import TestClient
from fastapi import FastAPI
from backend.feedback.feedback_tracker import FeedbackTracker
from backend.feedback.feedback_router import router, set_tracker


@pytest.fixture
def app_with_feedback(tmp_path):
    """Create a FastAPI app with feedback router for testing."""
    app = FastAPI()
    tracker = FeedbackTracker(db_path=str(tmp_path / "test_feedback.db"))
    set_tracker(tracker)
    app.include_router(router)
    return app


@pytest.fixture
def client(app_with_feedback):
    """Create a test client for the FastAPI app."""
    return TestClient(app_with_feedback)


def test_store_feedback(client):
    """Test storing feedback via API."""
    feedback_data = {
        "session_id": "test_session_123",
        "user_id": "test_user_456",
        "prompt": "How do I learn Python?",
        "classification": "programming",
        "user_wanted_classification": "educational"
    }
    
    response = client.post("/feedback/store", json=feedback_data)
    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_list_feedback(client):
    """Test retrieving feedback via API."""
    # First store some feedback
    feedback_data = {
        "session_id": "session123",
        "user_id": "user456",
        "prompt": "Test prompt",
        "classification": "test",
        "user_wanted_classification": "correct_test"
    }
    client.post("/feedback/store", json=feedback_data)
    
    # Then retrieve it
    response = client.get("/feedback/list")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["session_id"] == "session123"
    assert data[0]["user_id"] == "user456"


def test_list_feedback_with_filters(client):
    """Test retrieving feedback with query filters."""
    # Store multiple feedback entries
    feedbacks = [
        {"session_id": "s1", "user_id": "u1", "prompt": "p1", "classification": "c1", "user_wanted_classification": "w1"},
        {"session_id": "s2", "user_id": "u1", "prompt": "p2", "classification": "c2", "user_wanted_classification": "w2"},
        {"session_id": "s1", "user_id": "u2", "prompt": "p3", "classification": "c3", "user_wanted_classification": "w3"}
    ]
    
    for feedback in feedbacks:
        client.post("/feedback/store", json=feedback)
    
    # Test user filter
    response = client.get("/feedback/list?user_id=u1")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert all(item["user_id"] == "u1" for item in data)
    
    # Test session filter
    response = client.get("/feedback/list?session_id=s1")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert all(item["session_id"] == "s1" for item in data)


def test_get_stats(client):
    """Test getting feedback statistics."""
    # Store some feedback
    feedbacks = [
        {"session_id": "s1", "user_id": "u1", "prompt": "p1", "classification": "correct", "user_wanted_classification": "correct"},
        {"session_id": "s2", "user_id": "u2", "prompt": "p2", "classification": "wrong", "user_wanted_classification": "correct"}
    ]
    
    for feedback in feedbacks:
        client.post("/feedback/store", json=feedback)
    
    response = client.get("/feedback/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total_feedback"] == 2
    assert data["accuracy"]["total"] == 2
    assert data["accuracy"]["correct"] == 1
    assert data["accuracy"]["accuracy_percentage"] == 50.0


def test_get_user_feedback(client):
    """Test getting feedback for specific user."""
    feedback_data = {
        "session_id": "session123",
        "user_id": "specific_user",
        "prompt": "User specific prompt",
        "classification": "test",
        "user_wanted_classification": "correct_test"
    }
    client.post("/feedback/store", json=feedback_data)
    
    response = client.get("/feedback/user/specific_user")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["user_id"] == "specific_user"


def test_get_session_feedback(client):
    """Test getting feedback for specific session."""
    feedback_data = {
        "session_id": "specific_session",
        "user_id": "user123",
        "prompt": "Session specific prompt",
        "classification": "test",
        "user_wanted_classification": "correct_test"
    }
    client.post("/feedback/store", json=feedback_data)
    
    response = client.get("/feedback/session/specific_session")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["session_id"] == "specific_session"