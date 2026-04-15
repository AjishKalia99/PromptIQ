# PromptIQ Feedback API Integration Guide

## Overview
The feedback system has been successfully added to your PromptIQ project, following the same pattern as your existing cost tracking system. It stores user feedback about prompt classifications and provides analytics endpoints.

## Files Created

### Core Components
- **`backend/feedback/feedback_tracker.py`** - SQLite-backed storage for feedback data
- **`backend/feedback/feedback_router.py`** - FastAPI router with REST endpoints
- **`backend/feedback/__init__.py`** - Module imports

### Testing & Examples
- **`tests/feedback/test_feedback_tracker.py`** - Unit tests for the tracker
- **`tests/feedback/test_feedback_router.py`** - API endpoint tests
- **`examples/feedback_usage.py`** - Complete usage examples

## API Endpoints

The feedback system is now available at `/feedback/*` endpoints:

### 1. Store Feedback
```http
POST /feedback/store
Content-Type: application/json

{
  "session_id": "session_123",
  "user_id": "user_456", 
  "prompt": "How do I learn Python?",
  "classification": "programming",
  "user_wanted_classification": "educational"
}
```

### 2. List Feedback (with filtering)
```http
GET /feedback/list?limit=100&offset=0&user_id=user_456&session_id=session_123
```

### 3. Get Statistics
```http
GET /feedback/stats?start_date=2026-03-01&end_date=2026-03-31
```

### 4. User-specific Feedback
```http
GET /feedback/user/{user_id}
```

### 5. Session-specific Feedback
```http
GET /feedback/session/{session_id}
```

## Database Schema

The system creates two SQLite tables:

### `feedback` Table
- `id` (Primary Key)
- `timestamp` (ISO format)
- `session_id` (String)
- `user_id` (String) 
- `prompt` (Text)
- `classification` (String) - What your system classified it as
- `user_wanted_classification` (String) - What the user actually wanted

### `feedback_aggregates` Table  
- `classification` + `user_wanted_classification` (Composite Primary Key)
- `count` (Integer) - How many times this classification pair occurred

## Usage Examples

### Python Client Code
```python
import requests

# Store feedback
feedback_data = {
    "session_id": "session_001",
    "user_id": "alice",
    "prompt": "Explain neural networks",
    "classification": "technical", 
    "user_wanted_classification": "educational"
}

response = requests.post("http://localhost:8000/feedback/store", json=feedback_data)
print(response.json())  # {"status": "success", "message": "Feedback recorded successfully"}

# Get statistics
stats = requests.get("http://localhost:8000/feedback/stats").json()
print(f"Accuracy: {stats['accuracy']['accuracy_percentage']}%")
```

### Integration into Your Application
The feedback system is already integrated into your proxy server. To use it programmatically:

```python
from backend.feedback import FeedbackTracker

# Get the global tracker (already initialized)
from backend.middleware.proxy_server import feedback_tracker

# Store feedback
feedback_tracker.record_feedback(
    session_id="session_123",
    user_id="user_456",
    prompt="Your user's prompt here",
    classification="what_your_ai_classified_it_as",
    user_wanted_classification="what_user_actually_wanted"
)
```

## Running Tests

```bash
# Run all feedback tests
pytest tests/feedback/

# Run specific test files  
pytest tests/feedback/test_feedback_tracker.py
pytest tests/feedback/test_feedback_router.py

# Run with coverage
pytest tests/feedback/ --cov=backend.feedback
```

## Try the Examples

```bash
# Run the complete example (ensure server is running first)
python examples/feedback_usage.py

# Start the server if not already running
python -m uvicorn backend.middleware.proxy_server:app --reload --port 8000
```

## Key Features

1. **Automatic Aggregation** - Tracks classification accuracy patterns
2. **Flexible Filtering** - Query by user, session, date range
3. **Statistics API** - Get accuracy metrics and misclassification patterns  
4. **Thread-Safe** - Uses SQLite with proper locking
5. **Follows Existing Patterns** - Same structure as your cost tracking

## Database Files

- **`promptiq_feedback.db`** - Production feedback data (created automatically)
- **Test databases** - Created in temporary directories during testing

## Next Steps

1. **Start collecting feedback** - Use the POST /feedback/store endpoint
2. **Monitor accuracy** - Use GET /feedback/stats to track classification performance
3. **Analyze patterns** - Use the filtering endpoints to find improvement opportunities
4. **Update classifiers** - Use feedback data to retrain or adjust your AI classification logic

The feedback system is now fully integrated and ready to use alongside your existing cost tracking!