# Streaming Token Capture Design

**Date:** 2026-03-31
**Status:** Approved
**Branch:** feature/streaming-token-capture

## Problem

Non-streaming requests already capture `input_tokens` and `output_tokens` from the response body's `usage` field. Streaming requests currently record `input_tokens=None, output_tokens=None` because token counts are embedded inside SSE events that arrive during the stream body, not in headers.

## Goal

Capture input and output token counts for streaming requests so every row in the `requests` table has complete token data — enabling accurate cost-per-token comparisons across model tiers.

## Approach: Defer recording until stream ends

Do not call `cost_tracker.record()` at stream start. Instead, parse each SSE chunk as it is yielded, accumulate token counts from the two events that carry them, and call `record()` once after the final chunk with full data.

## SSE Token Events (Anthropic format)

```
event: message_start
data: {"type": "message_start", "message": {"usage": {"input_tokens": 25, ...}}}

event: message_delta
data: {"type": "message_delta", "usage": {"output_tokens": 195}}
```

`input_tokens` comes from `message_start`, `output_tokens` from `message_delta`.

## Data Flow

**Before (stream start record):**
1. Open stream → extract cost from `x-litellm-response-cost` header
2. `cost_tracker.record(cost=cost, input_tokens=None, output_tokens=None)`
3. Yield chunks

**After (deferred record):**
1. Open stream → extract cost from `x-litellm-response-cost` header
2. Initialise `input_tokens = None`, `output_tokens = None`
3. For each chunk:
   - Yield chunk to caller
   - Parse `data:` lines for JSON
   - If `type == "message_start"` → capture `input_tokens`
   - If `type == "message_delta"` and `usage` present → capture `output_tokens`
4. After loop ends: `cost_tracker.record(cost=cost, input_tokens=input_tokens, output_tokens=output_tokens)`

## Edge Cases

- **Stream interrupted before `message_delta`**: record with `input_tokens` captured so far, `output_tokens=None`
- **Stream interrupted before `message_start`**: record with both null (same as today, but rare)
- **Chunk contains multiple SSE events**: parse all `data:` lines in each chunk
- **Malformed JSON in data line**: skip silently, don't interrupt the stream
- **`cost_tracker` is None**: skip recording entirely (existing guard)

## Changed Files

- `backend/middleware/proxy_server.py` — `_stream_response`: move `record()` call to post-loop, add SSE parsing
- `tests/middleware/test_proxy_cost.py` — add test verifying tokens are recorded from a mocked SSE stream

## Out of Scope

- Backfilling historical null-token streaming records
- Parsing token counts from non-Anthropic SSE formats
