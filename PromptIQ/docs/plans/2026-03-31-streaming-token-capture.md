# Streaming Token Capture Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Capture `input_tokens` and `output_tokens` for streaming LLM requests by parsing Anthropic SSE events and deferring `cost_tracker.record()` until after the stream completes.

**Architecture:** `_stream_response` in `proxy_server.py` currently records cost at stream start with null tokens. Change it to: accumulate token counts by parsing `message_start` and `message_delta` SSE events as chunks are yielded, then call `record()` once after the loop with the captured counts. Cost from the `x-litellm-response-cost` header is still read at stream start (available before the body).

**Tech Stack:** Python 3.11+, FastAPI, httpx, pytest, pytest-asyncio

---

### Task 1: Update `_stream_response` to defer recording and parse SSE tokens

**Files:**
- Modify: `backend/middleware/proxy_server.py` (lines 489–502)
- Test: `tests/middleware/test_proxy_cost.py`

**Step 1: Write the failing test**

Add to `tests/middleware/test_proxy_cost.py`:

```python
from contextlib import asynccontextmanager


async def test_stream_response_records_tokens(tracker, mock_classification):
    router = LLMProxyRouter(cost_tracker=tracker)

    chunks = [
        'event: message_start\ndata: {"type": "message_start", "message": {"usage": {"input_tokens": 15}}}\n\n',
        'event: content_block_delta\ndata: {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hello"}}\n\n',
        'event: message_delta\ndata: {"type": "message_delta", "usage": {"output_tokens": 5}}\n\n',
        'event: message_stop\ndata: {"type": "message_stop"}\n\n',
    ]

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"x-litellm-response-cost": "0.0003"}

    async def mock_aiter_text():
        for chunk in chunks:
            yield chunk

    mock_response.aiter_text = mock_aiter_text

    @asynccontextmanager
    async def mock_stream(*args, **kwargs):
        yield mock_response

    with patch.object(router.intelligence, "classify", new=AsyncMock(return_value=mock_classification)):
        with patch.object(router.client, "stream", mock_stream):
            gen = await router.route_request(
                messages=[{"role": "user", "content": "what is python?"}],
                original_model="claude-sonnet-4",
                stream=True,
            )
            async for _ in gen:
                pass

    rows = tracker.get_requests()
    assert len(rows) == 1
    assert rows[0]["input_tokens"] == 15
    assert rows[0]["output_tokens"] == 5
    assert rows[0]["cost"] == pytest.approx(0.0003)


async def test_stream_response_partial_tokens_on_interrupted_stream(tracker, mock_classification):
    """Records input_tokens even if stream ends before message_delta."""
    router = LLMProxyRouter(cost_tracker=tracker)

    chunks = [
        'event: message_start\ndata: {"type": "message_start", "message": {"usage": {"input_tokens": 10}}}\n\n',
        # stream ends here — no message_delta
    ]

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"x-litellm-response-cost": "0.0001"}

    async def mock_aiter_text():
        for chunk in chunks:
            yield chunk

    mock_response.aiter_text = mock_aiter_text

    @asynccontextmanager
    async def mock_stream(*args, **kwargs):
        yield mock_response

    with patch.object(router.intelligence, "classify", new=AsyncMock(return_value=mock_classification)):
        with patch.object(router.client, "stream", mock_stream):
            gen = await router.route_request(
                messages=[{"role": "user", "content": "hi"}],
                original_model="claude-sonnet-4",
                stream=True,
            )
            async for _ in gen:
                pass

    rows = tracker.get_requests()
    assert len(rows) == 1
    assert rows[0]["input_tokens"] == 10
    assert rows[0]["output_tokens"] is None
```

**Step 2: Run tests to verify they fail**

```bash
cd /Users/ebukaamaefula/dev/PromptIQ
pytest tests/middleware/test_proxy_cost.py::test_stream_response_records_tokens -v
```

Expected: `AssertionError` — `input_tokens` is `None` (current behaviour records null)

**Step 3: Update `_stream_response` in `backend/middleware/proxy_server.py`**

Replace the block from `if self.cost_tracker is not None:` through `yield chunk` (currently lines 489–502) with:

```python
                cost = float(response.headers.get("x-litellm-response-cost", 0))
                input_tokens = None
                output_tokens = None

                # Stream chunks and parse SSE token events
                async for chunk in response.aiter_text():
                    if chunk.strip():
                        yield chunk
                        for line in chunk.splitlines():
                            if line.startswith("data: "):
                                try:
                                    data = json.loads(line[6:])
                                    if data.get("type") == "message_start":
                                        usage = data.get("message", {}).get("usage", {})
                                        input_tokens = usage.get("input_tokens")
                                    elif data.get("type") == "message_delta":
                                        usage = data.get("usage", {})
                                        if "output_tokens" in usage:
                                            output_tokens = usage.get("output_tokens")
                                except (json.JSONDecodeError, AttributeError):
                                    pass

                if self.cost_tracker is not None:
                    self.cost_tracker.record(
                        record_type="user_request",
                        cost=cost,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        **context,
                    )
```

Note: `json` is already imported at the top of `proxy_server.py`. The `record()` call stays inside the `async with self.client.stream(...)` block so `response` is still in scope when we read the header.

**Step 4: Run all tests**

```bash
pytest tests/ -v
```

Expected: All passing including the 2 new tests.

**Step 5: Commit**

```bash
git add backend/middleware/proxy_server.py tests/middleware/test_proxy_cost.py
git commit -m "feat: capture input/output tokens for streaming requests via SSE parsing"
```

---

### Task 2: Commit design docs

```bash
git add docs/plans/
git commit -m "docs: add streaming token capture design and implementation plan"
```
