# Sessions Schema Design

**Date:** 2026-03-31
**Status:** Approved

## Overview

Replace the two-row-per-request pattern in the current `requests` table with a new `sessions` table that stores one unified row per request, combining classification data, routing data, token counts, costs, latency, and estimated savings. The existing `requests` table is kept as-is.

## Approach: SessionBuilder pattern

`route_request` creates a `SessionBuilder` at request start, populates it progressively as data becomes available, and passes it through the `context` dict to the response methods. The response method calls `builder.finalize(cost_tracker)` once after the response is complete — writing exactly one row to `sessions`.

## `sessions` Table Schema

```sql
CREATE TABLE IF NOT EXISTS sessions (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp                   TEXT NOT NULL,          -- ISO-8601 UTC
    session_id                  TEXT NOT NULL,          -- UUID from request context
    user_id                     TEXT,                   -- nullable
    prompt                      TEXT NOT NULL,          -- extracted user prompt
    user_selected_model         TEXT,                   -- original_model from context
    promptiq_classifier         TEXT NOT NULL,          -- "rulebase" or model name e.g. "claude-haiku-4-5"
    classifier_confidence       REAL,                   -- null for rulebase
    cost_for_promptiq_classifier REAL,                  -- null for rulebase
    trend_ai_model              TEXT NOT NULL,          -- selected/routed model
    time_taken_ms               REAL NOT NULL,          -- end-to-end wall-clock ms
    cost_for_trend_ai_model     REAL NOT NULL,          -- from x-litellm-response-cost header
    total_cost_incurred         REAL NOT NULL,          -- classifier_cost + model_cost
    total_input_tokens          INTEGER,                -- nullable (streaming: from message_start SSE)
    total_output_tokens         INTEGER,                -- nullable (streaming: from message_delta SSE)
    estimated_savings           REAL                    -- nullable if tokens unavailable or model unknown
)
```

## New Files

### `backend/analytics/session_builder.py`

```python
@dataclass
class SessionBuilder:
    # Populated at route_request time
    session_id: str
    user_id: str | None
    prompt: str
    user_selected_model: str | None
    promptiq_classifier: str
    classifier_confidence: float | None
    cost_for_promptiq_classifier: float | None
    trend_ai_model: str
    start_time: float           # time.time() at request start

    # Populated by response method
    cost_for_trend_ai_model: float = 0.0
    total_input_tokens: int | None = None
    total_output_tokens: int | None = None

    def finalize(self, cost_tracker: CostTracker) -> None:
        """Compute derived fields and write one row to sessions table."""
        time_taken_ms = (time.time() - self.start_time) * 1000
        total_cost = (self.cost_for_promptiq_classifier or 0.0) + self.cost_for_trend_ai_model
        estimated_savings = self._calculate_savings()
        cost_tracker.record_session(...)

    def _calculate_savings(self) -> float | None:
        if self.total_input_tokens is None or self.total_output_tokens is None:
            return None
        original_cost = get_cost_for_tokens(
            self.user_selected_model, self.total_input_tokens, self.total_output_tokens
        )
        if original_cost is None:
            return None
        return original_cost - self.cost_for_trend_ai_model
```

### `backend/routing/model_costs.py`

Static lookup table of all current Claude models with USD per-1K-token rates (sourced from Anthropic pricing, March 2026):

```python
MODEL_COSTS: dict[str, dict] = {
    # Claude 4.6
    "claude-opus-4-6":           {"input": 0.005000, "output": 0.025000},
    "claude-sonnet-4-6":         {"input": 0.003000, "output": 0.015000},
    # Claude 4.5
    "claude-haiku-4-5":          {"input": 0.001000, "output": 0.005000},
    "claude-haiku-4-5-20251001": {"input": 0.001000, "output": 0.005000},
    "claude-sonnet-4-5":         {"input": 0.003000, "output": 0.015000},
    "claude-opus-4-5":           {"input": 0.005000, "output": 0.025000},
    # Claude 4 / 4.1
    "claude-opus-4-1":           {"input": 0.015000, "output": 0.075000},
    "claude-sonnet-4":           {"input": 0.003000, "output": 0.015000},
    "claude-opus-4":             {"input": 0.015000, "output": 0.075000},
    # User-facing aliases
    "claude-4.5-haiku":          {"input": 0.001000, "output": 0.005000},
    "claude-4.5-sonnet":         {"input": 0.003000, "output": 0.015000},
    "claude-4.6-sonnet":         {"input": 0.003000, "output": 0.015000},
    "claude-4.6-opus":           {"input": 0.005000, "output": 0.025000},
}

def get_cost_for_tokens(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Returns USD cost for the given token counts, or None if model unknown."""
    rates = MODEL_COSTS.get(model.lower())
    if rates is None:
        return None
    return (input_tokens * rates["input"] + output_tokens * rates["output"]) / 1000
```

## Modified Files

### `backend/intelligence/intelligence_layer.py`

`IntelligenceResult` gains two new fields:
- `classifier_model: str` — `"rulebase"` or the AI model name
- `classification_cost: float` — `0.0` for rulebase, actual cost for AI calls

### `backend/intelligence/ai_classifier.py`

- Remove direct `cost_tracker.record()` call (no longer writes to `requests` table)
- Return `(ClassificationResult, cost)` from classify so `IntelligenceLayer` can set `classification_cost` on `IntelligenceResult`

### `backend/analytics/cost_tracker.py`

- Add `sessions` table creation in `_setup_db()`
- Add `record_session(...)` method
- Add `get_sessions(limit, offset)` query method
- Add `/sessions/requests`, `/sessions/stats` to `cost_router.py`

### `backend/middleware/proxy_server.py`

- `route_request`: record `start_time = time.time()`, create `SessionBuilder`, add to `context`
- `_complete_response` / `_stream_response`: read builder from context, set tokens + cost, call `builder.finalize(cost_tracker)`

## Data Flow Summary

```
route_request
  ├── start_time = time.time()
  ├── classify() → IntelligenceResult(classifier_model, classification_cost, ...)
  ├── SessionBuilder created with all known fields
  ├── builder added to context dict
  └── → _complete_response(payload, context) or _stream_response(payload, context)
           ├── get response / stream
           ├── builder.cost_for_trend_ai_model = cost from header
           ├── builder.total_input_tokens / total_output_tokens = from response
           └── builder.finalize(cost_tracker)  ← writes one sessions row
```

## EstimatedSavings Formula

```
estimated_savings = get_cost_for_tokens(user_selected_model, input_tokens, output_tokens)
                    - cost_for_trend_ai_model
```

Returns `None` if:
- `input_tokens` or `output_tokens` is `None`
- `user_selected_model` not in `MODEL_COSTS` lookup

## Out of Scope

- Migrating historical `requests` rows to `sessions`
- Removing the `requests` table or `daily_aggregates`
- Caching cost rates (static lookup is sufficient)
- Multi-provider cost rates (OpenAI etc.)
