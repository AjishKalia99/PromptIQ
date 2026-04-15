import pytest
from contextlib import asynccontextmanager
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


async def test_stream_response_handles_split_sse_chunks(tracker, mock_classification):
    """Token parsing is correct even when an SSE event is split across two chunks."""
    router = LLMProxyRouter(cost_tracker=tracker)

    # message_start split across two chunks at a mid-JSON boundary
    chunks = [
        'event: message_start\ndata: {"type": "message_start", "message": {"usage": {"input_to',
        'kens": 12}}}\n\nevent: message_delta\ndata: {"type": "message_delta", "usage": {"output_tokens": 8}}\n\n',
    ]

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"x-litellm-response-cost": "0.0002"}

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
    assert rows[0]["input_tokens"] == 12
    assert rows[0]["output_tokens"] == 8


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
    assert s["total_input_tokens"] == 10
    assert s["total_output_tokens"] == 20
    assert s["cost_for_trend_ai_model"] == pytest.approx(0.0008)
    assert s["time_taken_ms"] >= 0
