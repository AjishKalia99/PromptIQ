# Cost Tracking Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a SQLite-backed cost tracking system that records API costs from the `x-litellm-response-cost` response header for both user requests (proxy) and AI classification calls.

**Architecture:** New `backend/analytics/` module with a `CostTracker` service (SQLite, two tables: `requests` + `daily_aggregates`) and a `cost_router.py` FastAPI router. The proxy server and AI classifier both receive `CostTracker` via constructor injection and call `record()` after each Trend Micro API call.

**Tech Stack:** Python 3.11+, FastAPI, SQLite (stdlib `sqlite3`), pytest

---

### Task 1: Create test infrastructure and CostTracker schema

**Files:**
- Create: `tests/__init__.py`
- Create: `tests/analytics/__init__.py`
- Create: `tests/analytics/test_cost_tracker.py`
- Create: `backend/analytics/__init__.py`
- Create: `backend/analytics/cost_tracker.py`

**Step 1: Write the failing test**

Create `tests/analytics/test_cost_tracker.py`:

```python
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
```

**Step 2: Run tests to verify they fail**

```bash
cd /Users/ebukaamaefula/dev/PromptIQ
pytest tests/analytics/test_cost_tracker.py -v
```

Expected: `ModuleNotFoundError` (file doesn't exist yet)

**Step 3: Create empty init files and implement CostTracker schema**

Create `tests/__init__.py` — empty file.
Create `tests/analytics/__init__.py` — empty file.
Create `backend/analytics/__init__.py` — empty file.

Create `backend/analytics/cost_tracker.py`:

```python
"""SQLite-backed cost tracking for PromptIQ API usage."""

import sqlite3
import threading
from datetime import datetime, timezone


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
```

**Step 4: Run tests to verify they pass**

```bash
pytest tests/analytics/test_cost_tracker.py -v
```

Expected: 3 PASSED

**Step 5: Commit**

```bash
git add backend/analytics/__init__.py backend/analytics/cost_tracker.py \
        tests/__init__.py tests/analytics/__init__.py tests/analytics/test_cost_tracker.py
git commit -m "feat: add CostTracker with SQLite schema"
```

---

### Task 2: Implement CostTracker.record()

**Files:**
- Modify: `backend/analytics/cost_tracker.py`
- Modify: `tests/analytics/test_cost_tracker.py`

**Step 1: Write the failing tests**

Add to `tests/analytics/test_cost_tracker.py`:

```python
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
```

**Step 2: Run tests to verify they fail**

```bash
pytest tests/analytics/test_cost_tracker.py::test_record_inserts_request -v
```

Expected: `AttributeError: 'CostTracker' object has no attribute 'record'`

**Step 3: Implement record() and get_requests() and get_daily_breakdown()**

Add to `CostTracker` in `backend/analytics/cost_tracker.py`:

```python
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
        input_tokens: int | None = None,
        output_tokens: int | None = None,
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
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                    ON CONFLICT(date, model, tier, provider) DO UPDATE SET
                        total_requests = total_requests + 1,
                        total_input_tokens = total_input_tokens + ?,
                        total_output_tokens = total_output_tokens + ?,
                        total_cost = total_cost + ?
                """, (date_str, model, tier, provider,
                      input_tokens or 0, output_tokens or 0, cost,
                      input_tokens or 0, output_tokens or 0, cost))

    def get_requests(self, limit: int = 100, offset: int = 0) -> list[dict]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM requests ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (limit, offset)
            ).fetchall()
            return [dict(row) for row in rows]

    def get_daily_breakdown(self) -> list[dict]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM daily_aggregates ORDER BY date DESC"
            ).fetchall()
            return [dict(row) for row in rows]
```

**Step 4: Run tests to verify they pass**

```bash
pytest tests/analytics/test_cost_tracker.py -v
```

Expected: 6 PASSED

**Step 5: Commit**

```bash
git add backend/analytics/cost_tracker.py tests/analytics/test_cost_tracker.py
git commit -m "feat: implement CostTracker record() and query methods"
```

---

### Task 3: Implement CostTracker.get_stats()

**Files:**
- Modify: `backend/analytics/cost_tracker.py`
- Modify: `tests/analytics/test_cost_tracker.py`

**Step 1: Write the failing test**

Add to `tests/analytics/test_cost_tracker.py`:

```python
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
```

**Step 2: Run tests to verify they fail**

```bash
pytest tests/analytics/test_cost_tracker.py::test_get_stats_totals -v
```

Expected: `AttributeError: 'CostTracker' object has no attribute 'get_stats'`

**Step 3: Implement get_stats()**

Add to `CostTracker` in `backend/analytics/cost_tracker.py`:

```python
    def get_stats(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict:
        conditions = []
        params: list = []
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
```

**Step 4: Run all cost tracker tests**

```bash
pytest tests/analytics/test_cost_tracker.py -v
```

Expected: All PASSED

**Step 5: Commit**

```bash
git add backend/analytics/cost_tracker.py tests/analytics/test_cost_tracker.py
git commit -m "feat: implement CostTracker.get_stats() with date filtering"
```

---

### Task 4: Implement cost_router.py API endpoints

**Files:**
- Create: `tests/analytics/test_cost_router.py`
- Create: `backend/analytics/cost_router.py`

**Step 1: Write the failing tests**

Create `tests/analytics/test_cost_router.py`:

```python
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
```

**Step 2: Run tests to verify they fail**

```bash
pytest tests/analytics/test_cost_router.py -v
```

Expected: `ModuleNotFoundError`

**Step 3: Implement cost_router.py**

Create `backend/analytics/cost_router.py`:

```python
"""FastAPI router exposing cost tracking endpoints."""

from fastapi import APIRouter, Query
from backend.analytics.cost_tracker import CostTracker

router = APIRouter(prefix="/costs", tags=["costs"])

_tracker: CostTracker | None = None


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
    start_date: str | None = None,
    end_date: str | None = None,
):
    """Cost totals with per-tier, per-model, and per-type breakdowns."""
    return _get_tracker().get_stats(start_date=start_date, end_date=end_date)


@router.get("/daily")
async def get_daily():
    """Daily aggregate rows."""
    return _get_tracker().get_daily_breakdown()
```

**Step 4: Run tests to verify they pass**

```bash
pytest tests/analytics/ -v
```

Expected: All PASSED

**Step 5: Commit**

```bash
git add backend/analytics/cost_router.py tests/analytics/test_cost_router.py
git commit -m "feat: add /costs API endpoints"
```

---

### Task 5: Inject CostTracker into AIClassifier

**Files:**
- Create: `tests/intelligence/test_ai_classifier_cost.py`
- Modify: `backend/intelligence/ai_classifier.py`

**Step 1: Write the failing test**

Create `tests/intelligence/__init__.py` — empty file.

Create `tests/intelligence/test_ai_classifier_cost.py`:

```python
import pytest
from unittest.mock import patch, MagicMock
from backend.analytics.cost_tracker import CostTracker
from backend.intelligence.ai_classifier import AIClassifier


@pytest.fixture
def tracker(tmp_path):
    return CostTracker(db_path=str(tmp_path / "test.db"))


@pytest.mark.asyncio
async def test_classify_records_cost(tracker):
    classifier = AIClassifier(cost_tracker=tracker)

    mock_message = {"role": "assistant", "content": '{"tier": "mid", "confidence": 0.7, "reasoning": "test"}'}
    with patch.object(classifier, "query_ai_endpoint", return_value=(mock_message, 0.0005)):
        await classifier.classify("explain how async works")

    rows = tracker.get_requests()
    assert len(rows) == 1
    assert rows[0]["record_type"] == "classification"
    assert rows[0]["cost"] == pytest.approx(0.0005)
    assert rows[0]["classification_method"] == "ai"


@pytest.mark.asyncio
async def test_classify_without_tracker_does_not_raise(tmp_path):
    classifier = AIClassifier(cost_tracker=None)

    mock_message = {"role": "assistant", "content": '{"tier": "budget", "confidence": 0.8, "reasoning": "simple"}'}
    with patch.object(classifier, "query_ai_endpoint", return_value=(mock_message, 0.001)):
        result = await classifier.classify("what is python?")

    assert result.tier is not None
```

**Step 2: Run tests to verify they fail**

```bash
pytest tests/intelligence/test_ai_classifier_cost.py -v
```

Expected: `TypeError: AIClassifier.__init__() got an unexpected keyword argument 'cost_tracker'`

**Step 3: Modify AIClassifier**

In `backend/intelligence/ai_classifier.py`, modify `__init__` and `classify`:

```python
# Add import at top
from backend.analytics.cost_tracker import CostTracker

class AIClassifier:
    # ... existing CLASSIFICATION_PROMPT and other class attributes ...

    def __init__(self, cost_tracker: "CostTracker | None" = None):
        """Initialize AI classifier."""
        settings = get_settings()
        self.model = "claude-4.5-sonnet"
        self.endpoint_url = "https://api.rdsec.trendmicro.com/prod/aiendpoint/v1/chat/completions"
        self.api_key = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJuYW1lIjoiQUktMTc3NDg5MDkzNTc3NCIsInJvbGVzIjpbIjM1Il0sInVzZXJfaWQiOjI4MDksInVzZXJuYW1lIjoiamFpbmFtcyIsInJvbGVfbmFtZXMiOlsiUk9QLWFpZW5kcG9pbnQtVXNlciJdLCJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzgyNjY2OTM2LCJqdGkiOiIxMGZkOTliZS0yYzVjLTExZjEtYWI2OS0zYWFhMDY3NGFlZDUiLCJ2ZXJzaW9uIjoiMjAyNC0xMS0wMSJ9.x8W6Vo2M4uek18zFmk0o7VN5rQJR3ZsQAImgUaHm7fk"
        self.cost_tracker = cost_tracker

    async def classify(self, prompt: str) -> ClassificationResult:
        try:
            message, cost = self.query_ai_endpoint(
                self.CLASSIFICATION_PROMPT.format(prompt=prompt)
            )
            logger.info(f"AI classification response: {message}")
            print(f"AI classification response: {message}")

            response_text = message["content"].strip()
            classification = self._parse_response(response_text)

            if self.cost_tracker is not None:
                self.cost_tracker.record(
                    record_type="classification",
                    cost=cost,
                    model=self.model,
                    tier=classification["tier"].value,
                    provider="anthropic",
                    classification_method="ai",
                    confidence=classification["confidence"],
                    prompt_length=len(prompt),
                )

            return ClassificationResult(
                tier=classification["tier"],
                confidence=classification["confidence"],
                reasoning=classification["reasoning"],
            )

        except Exception as e:
            return ClassificationResult(
                tier=ModelTier.MID,
                confidence=0.5,
                reasoning=f"AI classification failed: {str(e)}, defaulting to mid tier",
            )
```

Note: the original code had `message.content[0].text` (wrong — message is a dict). The fix above uses `message["content"]` correctly.

**Step 4: Run tests to verify they pass**

```bash
pytest tests/intelligence/test_ai_classifier_cost.py -v
```

Expected: 2 PASSED

**Step 5: Commit**

```bash
git add backend/intelligence/ai_classifier.py \
        tests/intelligence/__init__.py \
        tests/intelligence/test_ai_classifier_cost.py
git commit -m "feat: inject CostTracker into AIClassifier, fix response parsing"
```

---

### Task 6: Pass CostTracker through IntelligenceLayer

**Files:**
- Modify: `backend/intelligence/intelligence_layer.py`

**Step 1: Write the failing test**

Add to `tests/intelligence/test_ai_classifier_cost.py`:

```python
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from backend.analytics.cost_tracker import CostTracker
from backend.intelligence.intelligence_layer import IntelligenceLayer
from backend.intelligence.rule_classifier import ClassificationResult
from backend.routing.config import ModelTier


@pytest.fixture
def tracker(tmp_path):
    return CostTracker(db_path=str(tmp_path / "test.db"))


@pytest.mark.asyncio
async def test_intelligence_layer_passes_tracker_to_ai_classifier(tracker):
    layer = IntelligenceLayer(cost_tracker=tracker)
    assert layer.ai_classifier.cost_tracker is tracker
```

**Step 2: Run test to verify it fails**

```bash
pytest tests/intelligence/test_ai_classifier_cost.py::test_intelligence_layer_passes_tracker_to_ai_classifier -v
```

Expected: `TypeError: IntelligenceLayer.__init__() got an unexpected keyword argument 'cost_tracker'`

**Step 3: Modify IntelligenceLayer**

In `backend/intelligence/intelligence_layer.py`, update `__init__`:

```python
# Add import
from backend.analytics.cost_tracker import CostTracker

class IntelligenceLayer:
    CONFIDENCE_THRESHOLD = 0.6

    def __init__(
        self,
        rule_classifier: RuleBasedClassifier | None = None,
        ai_classifier: AIClassifier | None = None,
        cost_tracker: "CostTracker | None" = None,
        confidence_threshold: float = CONFIDENCE_THRESHOLD,
    ):
        self.rule_classifier = rule_classifier or RuleBasedClassifier()
        self.ai_classifier = ai_classifier or AIClassifier(cost_tracker=cost_tracker)
        self.confidence_threshold = confidence_threshold
```

**Step 4: Run test to verify it passes**

```bash
pytest tests/intelligence/test_ai_classifier_cost.py -v
```

Expected: All PASSED

**Step 5: Commit**

```bash
git add backend/intelligence/intelligence_layer.py tests/intelligence/test_ai_classifier_cost.py
git commit -m "feat: thread CostTracker through IntelligenceLayer to AIClassifier"
```

---

### Task 7: Inject CostTracker into proxy_server.py

**Files:**
- Create: `tests/middleware/__init__.py`
- Create: `tests/middleware/test_proxy_cost.py`
- Modify: `backend/middleware/proxy_server.py`

**Step 1: Write the failing tests**

Create `tests/middleware/__init__.py` — empty file.

Create `tests/middleware/test_proxy_cost.py`:

```python
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from backend.analytics.cost_tracker import CostTracker
from backend.middleware.proxy_server import LLMProxyRouter
from backend.routing.config import ModelTier
from backend.intelligence.intelligence_layer import IntelligenceLayer, IntelligenceResult


@pytest.fixture
def tracker(tmp_path):
    return CostTracker(db_path=str(tmp_path / "test.db"))


@pytest.fixture
def mock_classification():
    return IntelligenceResult(
        tier=ModelTier.BUDGET,
        confidence=0.9,
        reasoning="short prompt",
        method="rules",
        cached=False,
    )


@pytest.mark.asyncio
async def test_complete_response_records_cost(tracker, mock_classification):
    router = LLMProxyRouter(cost_tracker=tracker)

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"x-litellm-response-cost": "0.0008"}
    mock_response.json.return_value = {
        "id": "msg_1",
        "content": [{"type": "text", "text": "hello"}],
        "usage": {"input_tokens": 10, "output_tokens": 20},
    }

    with patch.object(router.intelligence, "classify", new=AsyncMock(return_value=mock_classification)):
        with patch.object(router.client, "post", new=AsyncMock(return_value=mock_response)):
            await router.route_request(
                messages=[{"role": "user", "content": "what is python?"}],
                original_model="claude-sonnet-4",
                stream=False,
            )

    rows = tracker.get_requests()
    assert len(rows) == 1
    assert rows[0]["record_type"] == "user_request"
    assert rows[0]["cost"] == pytest.approx(0.0008)
    assert rows[0]["input_tokens"] == 10
    assert rows[0]["output_tokens"] == 20
    assert rows[0]["tier"] == "budget"
```

**Step 2: Run tests to verify they fail**

```bash
pytest tests/middleware/test_proxy_cost.py -v
```

Expected: `TypeError: LLMProxyRouter.__init__() got an unexpected keyword argument 'cost_tracker'`

**Step 3: Modify proxy_server.py**

Replace the `LLMProxyRouter` class and global setup in `backend/middleware/proxy_server.py`:

```python
# Add imports
from backend.analytics.cost_tracker import CostTracker
from backend.analytics.cost_router import router as costs_router, set_tracker

class LLMProxyRouter:
    """Routes LLM requests through intelligence layer to Trend Micro."""

    def __init__(self, cost_tracker: CostTracker):
        self.intelligence = IntelligenceLayer(cost_tracker=cost_tracker)
        self.client = httpx.AsyncClient(timeout=300.0)
        self.cost_tracker = cost_tracker

    async def route_request(
        self,
        messages: list[dict[str, Any]],
        original_model: str | None = None,
        stream: bool = False,
        **kwargs
    ) -> dict[str, Any] | AsyncGenerator[str, None]:
        user_prompt = self._extract_user_prompt(messages)
        print(f"Extracted user prompt for classification: '{user_prompt}'")

        classification = await self.intelligence.classify(user_prompt)
        print(f"Classification result: {classification}")

        model_config = get_model_config(classification.tier, ModelProvider.ANTHROPIC)
        print(f"Model config for classified tier: {model_config}")

        payload = {
            "model": model_config["name"],
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens", model_config["max_tokens"]),
            "stream": stream,
            **kwargs
        }
        payload["metadata"] = {
            "classified_tier": classification.tier.value,
            "confidence": classification.confidence,
            "reasoning": classification.reasoning,
            "method": classification.method,
            "original_model": original_model,
        }

        context = {
            "model": model_config["name"],
            "tier": classification.tier.value,
            "provider": "anthropic",
            "classification_method": classification.method,
            "confidence": classification.confidence,
            "prompt_length": len(user_prompt),
        }

        if stream:
            return self._stream_response(payload, context)
        else:
            return await self._complete_response(payload, context)

    def _extract_user_prompt(self, messages: list[dict[str, Any]]) -> str:
        for message in reversed(messages):
            if message.get("role") == "user":
                content = message.get("content", "")
                if isinstance(content, str):
                    return content
                elif isinstance(content, list):
                    text_parts = [
                        part["text"] for part in content
                        if part.get("type") == "text"
                    ]
                    return " ".join(text_parts)
        return ""

    async def _complete_response(
        self, payload: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        response = await self.client.post(
            TREND_MICRO_ENDPOINT,
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Trend Micro API error: {response.text}",
            )

        data = response.json()
        cost = float(response.headers.get("x-litellm-response-cost", 0))
        usage = data.get("usage", {})

        self.cost_tracker.record(
            record_type="user_request",
            cost=cost,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            **context,
        )

        return data

    async def _stream_response(
        self, payload: dict[str, Any], context: dict[str, Any]
    ) -> AsyncGenerator[str, None]:
        async with self.client.stream(
            "POST",
            TREND_MICRO_ENDPOINT,
            json=payload,
            headers={"Content-Type": "application/json"},
        ) as response:
            if response.status_code != 200:
                raise HTTPException(
                    status_code=response.status_code,
                    detail=f"Trend Micro API error: {await response.aread()}",
                )

            cost = float(response.headers.get("x-litellm-response-cost", 0))
            self.cost_tracker.record(
                record_type="user_request",
                cost=cost,
                input_tokens=None,
                output_tokens=None,
                **context,
            )

            async for chunk in response.aiter_text():
                yield chunk
```

Update the app startup at module level (after `intelligence_layer` removal):

```python
# Initialize
settings = get_settings()
TREND_MICRO_ENDPOINT = settings.trend_micro_endpoint

cost_tracker = CostTracker()
set_tracker(cost_tracker)
router = LLMProxyRouter(cost_tracker=cost_tracker)

# Mount costs router
app.include_router(costs_router)
```

Remove the old `intelligence_layer = IntelligenceLayer()` global (it's now inside `LLMProxyRouter.__init__`).

**Step 4: Run all tests**

```bash
pytest tests/ -v
```

Expected: All PASSED

**Step 5: Commit**

```bash
git add backend/middleware/proxy_server.py \
        tests/middleware/__init__.py \
        tests/middleware/test_proxy_cost.py
git commit -m "feat: inject CostTracker into proxy, record cost on complete and stream responses"
```

---

### Task 8: Install pytest-asyncio and verify full test suite

**Files:** None (config only)

**Step 1: Check if pytest-asyncio is available**

```bash
pip install pytest pytest-asyncio --break-system-packages
```

**Step 2: Add pytest config for asyncio mode**

Create `pytest.ini` at project root:

```ini
[pytest]
asyncio_mode = auto
```

**Step 3: Run the full test suite**

```bash
pytest tests/ -v
```

Expected: All PASSED with no warnings about event loops.

**Step 4: Commit**

```bash
git add pytest.ini
git commit -m "chore: add pytest config with asyncio_mode=auto"
```

---

### Task 9: Commit design doc

**Step 1: Commit the design document**

```bash
git add docs/plans/
git commit -m "docs: add cost tracking design and implementation plan"
```
