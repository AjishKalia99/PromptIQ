# Cost Tracking System Design

**Date:** 2026-03-30
**Status:** Approved

## Overview

Add a cost tracking system to PromptIQ that monitors and logs API usage costs across LLM providers. Costs come from the `x-litellm-response-cost` response header already used by the Trend Micro endpoint.

## Architecture

Dedicated `CostTracker` service in a new `backend/analytics/` module. The proxy server and AI classifier both call `cost_tracker.record(...)` after each Trend Micro API call.

## Data Model (SQLite)

### `requests` table
Per-request log, one row per API call.

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| timestamp | TEXT | ISO-8601 |
| record_type | TEXT | `"user_request"` or `"classification"` |
| model | TEXT | e.g. `claude-opus-4-6` |
| tier | TEXT | `budget`, `mid`, `premium` |
| provider | TEXT | `anthropic`, `openai` |
| cost | REAL | from `x-litellm-response-cost` header |
| input_tokens | INTEGER | nullable, from response body `usage` |
| output_tokens | INTEGER | nullable, from response body `usage` |
| classification_method | TEXT | `rules`, `ai`, `cache` |
| confidence | REAL | 0.0–1.0 |
| prompt_length | INTEGER | characters |

### `daily_aggregates` table
Pre-rolled aggregates, upserted after each request insert.

| Column | Type |
|---|---|
| date | TEXT (YYYY-MM-DD) |
| model | TEXT |
| tier | TEXT |
| provider | TEXT |
| total_requests | INTEGER |
| total_input_tokens | INTEGER |
| total_output_tokens | INTEGER |
| total_cost | REAL |

Primary key: `(date, model, tier, provider)`

## Record Types

- **`user_request`** — the routed user prompt, recorded by `LLMProxyRouter` from the main response header
- **`classification`** — the AI fallback classifier call, recorded by `AIClassifier` from `query_ai_endpoint` response header

## Data Flow

### Non-streaming (proxy)
```
_complete_response(payload, context)
  → POST Trend Micro
  → extract x-litellm-response-cost header
  → extract usage.input_tokens / usage.output_tokens from body (if present)
  → cost_tracker.record(..., record_type="user_request")
  → return response json
```

### Streaming (proxy)
```
_stream_response(payload, context)
  → POST Trend Micro (stream)
  → extract x-litellm-response-cost header at stream start (before body)
  → cost_tracker.record(..., record_type="user_request", tokens=None)
  → yield chunks
```

### AI classifier
```
AIClassifier.classify(prompt)
  → query_ai_endpoint(prompt)  → returns (message, cost)
  → cost_tracker.record(..., record_type="classification")
```

## `CostTracker` Interface

```python
class CostTracker:
    def __init__(self, db_path: str = "promptiq_costs.db")

    def record(
        self,
        record_type: str,       # "user_request" | "classification"
        cost: float,
        model: str,
        tier: str,
        provider: str,
        classification_method: str,
        confidence: float,
        prompt_length: int,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None

    def get_requests(self, limit: int = 100, offset: int = 0) -> list[dict]
    def get_stats(self, start_date: str | None = None, end_date: str | None = None) -> dict
    def get_daily_breakdown(self) -> list[dict]
```

`record()` is synchronous. It inserts into `requests` and upserts into `daily_aggregates` in a single transaction.

## API Endpoints

Mounted at `/costs` via a FastAPI `APIRouter` in `backend/analytics/cost_router.py`.

| Method | Path | Description |
|---|---|---|
| GET | `/costs/requests` | Paginated raw log (`limit`, `offset` query params) |
| GET | `/costs/stats` | Totals: overall spend, per-tier, per-model, per-type breakdowns |
| GET | `/costs/daily` | Daily aggregate rows |

## New Files

```
backend/analytics/__init__.py
backend/analytics/cost_tracker.py
backend/analytics/cost_router.py
```

## Modified Files

```
backend/middleware/proxy_server.py   — inject CostTracker, thread context into _complete_response/_stream_response
backend/intelligence/ai_classifier.py — inject CostTracker, record classification cost
backend/intelligence/intelligence_layer.py — pass CostTracker to AIClassifier
```

## Dependency Injection

`CostTracker` is a singleton created at app startup in `proxy_server.py`, passed into `LLMProxyRouter` and `IntelligenceLayer` (which passes it to `AIClassifier`).

## Out of Scope

- Caching layer (planned Phase 3)
- Authentication on cost endpoints
- Cost alerting / budget thresholds
