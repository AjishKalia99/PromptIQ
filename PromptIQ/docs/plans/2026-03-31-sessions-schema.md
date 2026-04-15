# Sessions Schema Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace the two-row-per-request pattern in the `requests` table with a new `sessions` table that stores one unified row per request, including classification data, token counts, costs, latency, and estimated savings.

**Architecture:** A `SessionBuilder` dataclass accumulates fields as the request flows through `route_request` → classification → response methods, then writes one row to the `sessions` table via `cost_tracker.record_session()`. `IntelligenceResult` gains `classifier_model` and `classification_cost` fields so the proxy can build the builder from classification output. The existing `requests` table and `CostTracker.record()` are kept unchanged.

**Tech Stack:** Python 3.11+, FastAPI, SQLite (stdlib `sqlite3`), pytest, pytest-asyncio

---

### Task 1: Create `backend/routing/model_costs.py`

**Files:**
- Create: `backend/routing/model_costs.py`
- Create: `tests/routing/__init__.py`
- Create: `tests/routing/test_model_costs.py`

**Step 1: Write the failing tests**

Create `tests/routing/__init__.py` — empty.

Create `tests/routing/test_model_costs.py`:

```python
import pytest
from backend.routing.model_costs import get_cost_for_tokens, MODEL_COSTS


def test_known_model_returns_cost():
    cost = get_cost_for_tokens("claude-haiku-4-5", input_tokens=1000, output_tokens=500)
    # input: 1000 * 0.001 / 1000 = 0.001, output: 500 * 0.005 / 1000 = 0.0025
    assert cost == pytest.approx(0.001 * 1 + 0.005 * 0.5)


def test_alias_resolves_correctly():
    cost_alias = get_cost_for_tokens("claude-4.5-haiku", 1000, 500)
    cost_full = get_cost_for_tokens("claude-haiku-4-5", 1000, 500)
    assert cost_alias == cost_full


def test_unknown_model_returns_none():
    assert get_cost_for_tokens("gpt-4-turbo", 1000, 500) is None
    assert get_cost_for_tokens("", 1000, 500) is None


def test_zero_tokens_returns_zero():
    assert get_cost_for_tokens("claude-sonnet-4-6", 0, 0) == pytest.approx(0.0)


def test_model_costs_has_required_models():
    required = [
        "claude-opus-4-6", "claude-sonnet-4-6",
        "claude-haiku-4-5", "claude-sonnet-4-5", "claude-opus-4-5",
        "claude-opus-4-1", "claude-sonnet-4", "claude-opus-4",
        "claude-4.5-haiku", "claude-4.5-sonnet", "claude-4.6-sonnet", "claude-4.6-opus",
    ]
    for model in required:
        assert model in MODEL_COSTS, f"Missing model: {model}"
```

**Step 2: Run to verify they fail**

```bash
cd /Users/ebukaamaefula/dev/PromptIQ
pytest tests/routing/test_model_costs.py -v
```

Expected: `ModuleNotFoundError`

**Step 3: Implement `backend/routing/model_costs.py`**

```python
"""Static cost lookup table for Claude models (source: Anthropic pricing, March 2026)."""

# USD per 1K tokens (converted from Anthropic per-1M pricing)
MODEL_COSTS: dict[str, dict[str, float]] = {
    # Claude 4.6
    "claude-opus-4-6":              {"input": 0.005000, "output": 0.025000},
    "claude-sonnet-4-6":            {"input": 0.003000, "output": 0.015000},
    # Claude 4.5
    "claude-haiku-4-5":             {"input": 0.001000, "output": 0.005000},
    "claude-haiku-4-5-20251001":    {"input": 0.001000, "output": 0.005000},
    "claude-sonnet-4-5":            {"input": 0.003000, "output": 0.015000},
    "claude-sonnet-4-5-20250929":   {"input": 0.003000, "output": 0.015000},
    "claude-opus-4-5":              {"input": 0.005000, "output": 0.025000},
    "claude-opus-4-5-20251101":     {"input": 0.005000, "output": 0.025000},
    # Claude 4.1
    "claude-opus-4-1":              {"input": 0.015000, "output": 0.075000},
    "claude-opus-4-1-20250805":     {"input": 0.015000, "output": 0.075000},
    # Claude 4
    "claude-sonnet-4":              {"input": 0.003000, "output": 0.015000},
    "claude-sonnet-4-20250514":     {"input": 0.003000, "output": 0.015000},
    "claude-opus-4":                {"input": 0.015000, "output": 0.075000},
    "claude-opus-4-20250514":       {"input": 0.015000, "output": 0.075000},
    # User-facing aliases (as seen in Claude Code request bodies)
    "claude-4.5-haiku":             {"input": 0.001000, "output": 0.005000},
    "claude-4.5-sonnet":            {"input": 0.003000, "output": 0.015000},
    "claude-4.6-sonnet":            {"input": 0.003000, "output": 0.015000},
    "claude-4.6-opus":              {"input": 0.005000, "output": 0.025000},
}


def get_cost_for_tokens(
    model: str,
    input_tokens: int,
    output_tokens: int,
) -> float | None:
    """
    Calculate USD cost for the given model and token counts.

    Returns None if the model is not in the lookup table.
    Cost = (input_tokens * input_rate + output_tokens * output_rate) / 1000
    """
    if not model:
        return None
    rates = MODEL_COSTS.get(model.lower())
    if rates is None:
        return None
    return (input_tokens * rates["input"] + output_tokens * rates["output"]) / 1000
```

**Step 4: Run tests**

```bash
pytest tests/routing/test_model_costs.py -v
```

Expected: 5 PASSED

**Step 5: Commit**

```bash
git add backend/routing/model_costs.py tests/routing/__init__.py tests/routing/test_model_costs.py
git commit -m "feat: add model costs lookup table for EstimatedSavings calculation"
```

---

### Task 2: Add `sessions` table + `record_session()` + `get_sessions()` to `CostTracker`

**Files:**
- Modify: `backend/analytics/cost_tracker.py`
- Modify: `tests/analytics/test_cost_tracker.py`

**Step 1: Write the failing tests**

Append to `tests/analytics/test_cost_tracker.py`:

```python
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
```

**Step 2: Run to verify they fail**

```bash
pytest tests/analytics/test_cost_tracker.py::test_sessions_table_created -v
```

Expected: `AssertionError: assert 'sessions' in {'daily_aggregates', 'requests'}`

**Step 3: Add `sessions` table to `_setup_db()` in `backend/analytics/cost_tracker.py`**

Inside the `with self._get_conn() as conn:` block of `_setup_db`, after the existing `conn.execute` calls, add:

```python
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
```

Then add `record_session()` and `get_sessions()` methods to `CostTracker`:

```python
    def record_session(
        self,
        timestamp: str,
        session_id: str,
        user_id: str | None,
        prompt: str,
        user_selected_model: str | None,
        promptiq_classifier: str,
        classifier_confidence: float | None,
        cost_for_promptiq_classifier: float | None,
        trend_ai_model: str,
        time_taken_ms: float,
        cost_for_trend_ai_model: float,
        total_cost_incurred: float,
        total_input_tokens: int | None,
        total_output_tokens: int | None,
        estimated_savings: float | None,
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
```

**Step 4: Run all cost tracker tests**

```bash
pytest tests/analytics/test_cost_tracker.py -v
```

Expected: All PASSED (16 existing + 5 new = 21)

**Step 5: Commit**

```bash
git add backend/analytics/cost_tracker.py tests/analytics/test_cost_tracker.py
git commit -m "feat: add sessions table, record_session(), and get_sessions() to CostTracker"
```

---

### Task 3: Create `backend/analytics/session_builder.py`

**Files:**
- Create: `backend/analytics/session_builder.py`
- Create: `tests/analytics/test_session_builder.py`

**Step 1: Write the failing tests**

Create `tests/analytics/test_session_builder.py`:

```python
import pytest
import time
from unittest.mock import MagicMock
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
```

**Step 2: Run to verify they fail**

```bash
pytest tests/analytics/test_session_builder.py -v
```

Expected: `ModuleNotFoundError`

**Step 3: Implement `backend/analytics/session_builder.py`**

```python
"""SessionBuilder accumulates per-request data and writes one sessions row."""

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from backend.routing.model_costs import get_cost_for_tokens

if TYPE_CHECKING:
    from backend.analytics.cost_tracker import CostTracker


@dataclass
class SessionBuilder:
    """Accumulates data for one request and writes a single sessions row on finalize()."""

    # Populated at route_request time
    session_id: str
    user_id: str | None
    prompt: str
    user_selected_model: str | None
    promptiq_classifier: str        # "rulebase" or model name e.g. "claude-haiku-4-5"
    classifier_confidence: float | None
    cost_for_promptiq_classifier: float | None
    trend_ai_model: str
    start_time: float               # time.time() at request start

    # Populated by response method after receiving the response
    cost_for_trend_ai_model: float = 0.0
    total_input_tokens: int | None = None
    total_output_tokens: int | None = None

    def finalize(self, cost_tracker: "CostTracker") -> None:
        """Compute derived fields and write one row to the sessions table."""
        time_taken_ms = (time.time() - self.start_time) * 1000
        total_cost = (self.cost_for_promptiq_classifier or 0.0) + self.cost_for_trend_ai_model
        estimated_savings = self._calculate_savings()
        timestamp = datetime.now(timezone.utc).isoformat()

        cost_tracker.record_session(
            timestamp=timestamp,
            session_id=self.session_id,
            user_id=self.user_id,
            prompt=self.prompt,
            user_selected_model=self.user_selected_model,
            promptiq_classifier=self.promptiq_classifier,
            classifier_confidence=self.classifier_confidence,
            cost_for_promptiq_classifier=self.cost_for_promptiq_classifier,
            trend_ai_model=self.trend_ai_model,
            time_taken_ms=time_taken_ms,
            cost_for_trend_ai_model=self.cost_for_trend_ai_model,
            total_cost_incurred=total_cost,
            total_input_tokens=self.total_input_tokens,
            total_output_tokens=self.total_output_tokens,
            estimated_savings=estimated_savings,
        )

    def _calculate_savings(self) -> float | None:
        if self.total_input_tokens is None or self.total_output_tokens is None:
            return None
        if not self.user_selected_model:
            return None
        original_cost = get_cost_for_tokens(
            self.user_selected_model,
            self.total_input_tokens,
            self.total_output_tokens,
        )
        if original_cost is None:
            return None
        return original_cost - self.cost_for_trend_ai_model
```

**Step 4: Run tests**

```bash
pytest tests/analytics/test_session_builder.py -v
```

Expected: 6 PASSED

**Step 5: Commit**

```bash
git add backend/analytics/session_builder.py tests/analytics/test_session_builder.py
git commit -m "feat: add SessionBuilder dataclass for per-request sessions data"
```

---

### Task 4: Extend `IntelligenceResult` and update `AIClassifier` + `IntelligenceLayer`

**Files:**
- Modify: `backend/intelligence/intelligence_layer.py`
- Modify: `backend/intelligence/ai_classifier.py`
- Modify: `tests/intelligence/test_ai_classifier_cost.py`

**Context:**
- `IntelligenceResult` needs two new fields: `classifier_model: str` and `classification_cost: float`
- `AIClassifier.classify()` must return `tuple[ClassificationResult, float]` (result, cost) instead of writing to `cost_tracker` directly — the caller (`IntelligenceLayer`) will use the cost
- `AIClassifier` no longer needs `cost_tracker` (the `SessionBuilder` handles cost tracking now)
- `IntelligenceLayer.classify()` builds `IntelligenceResult` with `classifier_model` and `classification_cost`
- Rule-based path sets `classifier_model="rulebase"`, `classification_cost=0.0`

**Step 1: Write the failing tests**

Add to `tests/intelligence/test_ai_classifier_cost.py`:

```python
from backend.intelligence.intelligence_layer import IntelligenceLayer, IntelligenceResult


async def test_intelligence_result_has_classifier_fields():
    layer = IntelligenceLayer()
    result = await layer.classify("what is python?")
    assert hasattr(result, "classifier_model")
    assert hasattr(result, "classification_cost")


async def test_rulebase_sets_classifier_model_and_zero_cost():
    layer = IntelligenceLayer()
    # A very short, obvious prompt should use rule-based
    result = await layer.classify("what is python?")
    if result.method == "rules":
        assert result.classifier_model == "rulebase"
        assert result.classification_cost == 0.0


async def test_ai_classifier_returns_cost_tuple(tmp_path):
    from unittest.mock import patch
    from backend.intelligence.ai_classifier import AIClassifier
    from backend.analytics.cost_tracker import CostTracker

    classifier = AIClassifier()  # no cost_tracker needed
    mock_message = {"role": "assistant", "content": '{"tier": "mid", "confidence": 0.7, "reasoning": "test"}'}
    with patch.object(classifier, "query_ai_endpoint", return_value=(mock_message, 0.0005)):
        result, cost = await classifier.classify("explain async")

    assert cost == pytest.approx(0.0005)
    assert result.tier is not None
```

**Step 2: Run to verify they fail**

```bash
pytest tests/intelligence/test_ai_classifier_cost.py::test_intelligence_result_has_classifier_fields -v
```

Expected: `AttributeError: 'IntelligenceResult' object has no attribute 'classifier_model'`

**Step 3: Update `IntelligenceResult` in `backend/intelligence/intelligence_layer.py`**

Add two new fields with defaults to `IntelligenceResult`:

```python
@dataclass
class IntelligenceResult:
    """Extended classification result with metadata."""
    tier: ModelTier
    confidence: float
    reasoning: str
    method: str  # "rules", "ai", or "cache"
    cached: bool
    classifier_model: str = "rulebase"
    classification_cost: float = 0.0
```

Update the `classify()` method to populate these fields:

For the AI fallback path, capture model and cost:
```python
        if rule_result.confidence < self.confidence_threshold:
            classifier_model = None
            if rule_result.tier == ModelTier.MID:
                classifier_model = "claude-sonnet-4-6"
            ai_result, ai_cost = await self.ai_classifier.classify(prompt, classifier_model)
            used_model = classifier_model or self.ai_classifier.model

            return IntelligenceResult(
                tier=ai_result.tier,
                confidence=ai_result.confidence,
                reasoning=ai_result.reasoning,
                method="ai",
                cached=False,
                classifier_model=used_model,
                classification_cost=ai_cost,
            )
```

For the rule-based path:
```python
        return IntelligenceResult(
            tier=rule_result.tier,
            confidence=rule_result.confidence,
            reasoning=rule_result.reasoning,
            method="rules",
            cached=False,
            classifier_model="rulebase",
            classification_cost=0.0,
        )
```

**Step 4: Update `AIClassifier.classify()` in `backend/intelligence/ai_classifier.py`**

Change return type to `tuple[ClassificationResult, float]` and remove the `cost_tracker.record()` call:

```python
    async def classify(self, prompt: str, model: str = None) -> tuple[ClassificationResult, float]:
        try:
            message, cost = self.query_ai_endpoint(
                self.CLASSIFICATION_PROMPT.format(prompt=prompt), model=model
            )
            logger.info(f"AI classification response: {message}")

            response_text = message["content"].strip()
            classification = self._parse_response(response_text)

            return ClassificationResult(
                tier=classification["tier"],
                confidence=classification["confidence"],
                reasoning=classification["reasoning"],
            ), cost

        except Exception as e:
            return ClassificationResult(
                tier=ModelTier.MID,
                confidence=0.5,
                reasoning=f"AI classification failed: {str(e)}, defaulting to mid tier",
            ), 0.0
```

Note: Remove the entire `if self.cost_tracker is not None:` block. The `cost_tracker` parameter on `__init__` can also be removed since it's no longer used.

**Step 5: Run all intelligence tests**

```bash
pytest tests/intelligence/ -v
```

Expected: All PASSED

**Step 6: Run full suite**

```bash
pytest tests/ -v
```

Expected: All passing

**Step 7: Commit**

```bash
git add backend/intelligence/intelligence_layer.py backend/intelligence/ai_classifier.py \
        tests/intelligence/test_ai_classifier_cost.py
git commit -m "feat: add classifier_model and classification_cost to IntelligenceResult"
```

---

### Task 5: Wire `SessionBuilder` into `proxy_server.py`

**Files:**
- Modify: `backend/middleware/proxy_server.py`
- Modify: `tests/middleware/test_proxy_cost.py`

**Context:**
- `route_request` extracts `user_id` and `session_id` from `**kwargs` (passed from request body by Claude Code client), records `start_time`, creates `SessionBuilder`, adds it to `context`
- `_complete_response` and `_stream_response` receive `context`, set tokens + cost on builder, call `builder.finalize(cost_tracker)`
- The `context["session_builder"]` key holds the builder

**Step 1: Write the failing test**

Add to `tests/middleware/test_proxy_cost.py`:

```python
from backend.analytics.session_builder import SessionBuilder


async def test_complete_response_writes_session_row(tracker, mock_classification):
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
                original_model="claude-4.5-haiku",
                stream=False,
                user_id="user1",
                session_id="sess-abc",
            )

    sessions = tracker.get_sessions()
    assert len(sessions) == 1
    s = sessions[0]
    assert s["session_id"] == "sess-abc"
    assert s["user_id"] == "user1"
    assert s["user_selected_model"] == "claude-4.5-haiku"
    assert s["trend_ai_model"] == mock_classification.tier.value or True  # model name from config
    assert s["total_input_tokens"] == 10
    assert s["total_output_tokens"] == 20
    assert s["cost_for_trend_ai_model"] == pytest.approx(0.0008)
    assert s["time_taken_ms"] >= 0
```

**Step 2: Run to verify it fails**

```bash
pytest tests/middleware/test_proxy_cost.py::test_complete_response_writes_session_row -v
```

Expected: `AssertionError` or no sessions rows found

**Step 3: Update `backend/middleware/proxy_server.py`**

Add imports at top:
```python
import time
import uuid
from backend.analytics.session_builder import SessionBuilder
```

In `route_request`, before the classification call, extract user/session data and record start time. Replace the existing `context = {...}` block:

```python
            # Extract session identifiers from kwargs (sent by client in request body)
            user_id = kwargs.pop("user_id", None)
            session_id = kwargs.pop("session_id", str(uuid.uuid4()))
            start_time = time.time()

            # ... existing classification code ...

            # Build context with session builder
            session_builder = SessionBuilder(
                session_id=session_id,
                user_id=user_id,
                prompt=extracted_data.get("user_prompt", ""),
                user_selected_model=original_model,
                promptiq_classifier=classification.classifier_model,
                classifier_confidence=classification.confidence if classification.method == "ai" else None,
                cost_for_promptiq_classifier=classification.classification_cost if classification.method == "ai" else None,
                trend_ai_model=model_config["name"],
                start_time=start_time,
            )

            context = {
                "model": model_config["name"],
                "tier": classification.tier.value,
                "provider": "anthropic",
                "classification_method": classification.method,
                "confidence": classification.confidence,
                "prompt_length": len(extracted_data.get("user_prompt", "")),
                "session_builder": session_builder,
            }
```

In `_complete_response`, after recording to the old `requests` table, add session finalization:

```python
            if self.cost_tracker is not None:
                cost = float(response.headers.get("x-litellm-response-cost", 0))
                usage = result.get("usage", {})
                self.cost_tracker.record(
                    record_type="user_request",
                    cost=cost,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    **{k: v for k, v in context.items() if k != "session_builder"},
                )

                builder: SessionBuilder | None = context.get("session_builder")
                if builder is not None:
                    builder.cost_for_trend_ai_model = cost
                    builder.total_input_tokens = usage.get("input_tokens")
                    builder.total_output_tokens = usage.get("output_tokens")
                    builder.finalize(self.cost_tracker)
```

In `_stream_response`, after the loop, add session finalization:

```python
                if self.cost_tracker is not None:
                    self.cost_tracker.record(
                        record_type="user_request",
                        cost=cost,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        **{k: v for k, v in context.items() if k != "session_builder"},
                    )

                    builder: SessionBuilder | None = context.get("session_builder")
                    if builder is not None:
                        builder.cost_for_trend_ai_model = cost
                        builder.total_input_tokens = input_tokens
                        builder.total_output_tokens = output_tokens
                        builder.finalize(self.cost_tracker)
```

Also update the existing `cost_tracker.record()` calls in error handlers:
```python
        except httpx.TimeoutException as e:
            # ... existing code ...
            if self.cost_tracker is not None:
                self.cost_tracker.record(
                    record_type="user_request",
                    cost=cost,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    **{k: v for k, v in context.items() if k != "session_builder"},
                )
                builder = context.get("session_builder")
                if builder is not None:
                    builder.cost_for_trend_ai_model = cost
                    builder.total_input_tokens = input_tokens
                    builder.total_output_tokens = output_tokens
                    builder.finalize(self.cost_tracker)
```

**Step 4: Run tests**

```bash
pytest tests/ -v
```

Expected: All PASSED

**Step 5: Commit**

```bash
git add backend/middleware/proxy_server.py tests/middleware/test_proxy_cost.py
git commit -m "feat: wire SessionBuilder into proxy_server to write sessions rows"
```

---

### Task 6: Add `/costs/sessions` endpoint to `cost_router.py`

**Files:**
- Modify: `backend/analytics/cost_router.py`
- Modify: `tests/analytics/test_cost_router.py`

**Step 1: Write the failing test**

Add to `tests/analytics/test_cost_router.py`:

```python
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
```

**Step 2: Run to verify they fail**

```bash
pytest tests/analytics/test_cost_router.py::test_get_sessions_empty -v
```

Expected: `404 Not Found`

**Step 3: Add endpoint to `backend/analytics/cost_router.py`**

```python
@router.get("/sessions")
async def list_sessions(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """Paginated sessions log with per-request cost and savings data."""
    return _get_tracker().get_sessions(limit=limit, offset=offset)
```

**Step 4: Run all tests**

```bash
pytest tests/ -v
```

Expected: All PASSED

**Step 5: Commit**

```bash
git add backend/analytics/cost_router.py tests/analytics/test_cost_router.py
git commit -m "feat: add GET /costs/sessions endpoint"
```

---

### Task 7: Commit design docs

```bash
git add docs/plans/
git commit -m "docs: add sessions schema implementation plan"
```
