import pytest
from backend.feedback.feedback_tracker import FeedbackTracker


@pytest.fixture
def tracker(tmp_path):
    return FeedbackTracker(db_path=str(tmp_path / "test_feedback.db"))


def test_creates_tables(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "feedback" in tables
    assert "feedback_aggregates" in tables
    conn.close()


def test_feedback_schema(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(feedback)").fetchall()}
    expected = {"id", "timestamp", "session_id", "user_id", "prompt",
                "classification", "user_wanted_classification"}
    assert expected <= cols
    conn.close()


def test_feedback_aggregates_schema(tracker):
    import sqlite3
    conn = sqlite3.connect(tracker.db_path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(feedback_aggregates)").fetchall()}
    expected = {"classification", "user_wanted_classification", "count"}
    assert expected <= cols
    conn.close()


def test_record_feedback(tracker):
    tracker.record_feedback(
        session_id="session123",
        user_id="user456",
        prompt="What is machine learning?",
        classification="technical",
        user_wanted_classification="educational"
    )
    
    feedback = tracker.get_feedback(limit=1)
    assert len(feedback) == 1
    assert feedback[0]["session_id"] == "session123"
    assert feedback[0]["user_id"] == "user456"
    assert feedback[0]["prompt"] == "What is machine learning?"
    assert feedback[0]["classification"] == "technical"
    assert feedback[0]["user_wanted_classification"] == "educational"


def test_get_feedback_with_filters(tracker):
    # Record multiple feedback entries
    tracker.record_feedback("session1", "user1", "prompt1", "class1", "wanted1")
    tracker.record_feedback("session2", "user1", "prompt2", "class2", "wanted2")
    tracker.record_feedback("session1", "user2", "prompt3", "class3", "wanted3")
    
    # Test user_id filter
    user1_feedback = tracker.get_feedback(user_id="user1")
    assert len(user1_feedback) == 2
    assert all(f["user_id"] == "user1" for f in user1_feedback)
    
    # Test session_id filter
    session1_feedback = tracker.get_feedback(session_id="session1")
    assert len(session1_feedback) == 2
    assert all(f["session_id"] == "session1" for f in session1_feedback)


def test_get_feedback_stats(tracker):
    # Record some feedback with correct and incorrect classifications
    tracker.record_feedback("s1", "u1", "p1", "correct", "correct")
    tracker.record_feedback("s2", "u2", "p2", "wrong", "correct")
    tracker.record_feedback("s3", "u3", "p3", "correct", "correct")
    
    stats = tracker.get_feedback_stats()
    assert stats["total_feedback"] == 3
    assert stats["accuracy"]["total"] == 3
    assert stats["accuracy"]["correct"] == 2
    assert stats["accuracy"]["accuracy_percentage"] == 66.67


def test_user_and_session_specific_methods(tracker):
    tracker.record_feedback("session1", "user1", "prompt1", "class1", "wanted1")
    tracker.record_feedback("session2", "user1", "prompt2", "class2", "wanted2")
    
    user_feedback = tracker.get_user_feedback("user1")
    assert len(user_feedback) == 2
    
    session_feedback = tracker.get_session_feedback("session1")
    assert len(session_feedback) == 1
    assert session_feedback[0]["session_id"] == "session1"