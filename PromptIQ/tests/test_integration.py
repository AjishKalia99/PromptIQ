"""
Integration tests for the full PromptIQ flow.

Tests the complete pipeline: message extraction → classification → routing
"""

import pytest
from backend.middleware.proxy_server import LLMProxyRouter
from backend.routing.config import ModelTier


class TestPromptIQIntegration:
    """Integration tests for the complete PromptIQ system."""

    def setup_method(self):
        """Initialize router for each test."""
        self.router = LLMProxyRouter()

    def test_extract_and_classify_simple_question(self):
        """Test extraction and classification of a simple question."""
        # Simulate Claude Code message with system context
        messages = [
            {
                "role": "user",
                "content": """<system-reminder>
SessionStart:startup hook success
</system-reminder>

# claudeMd
Contents of CLAUDE.md...

# currentDate
Today's date is 2026-03-30.

What is Python?"""
            }
        ]

        # Extract user prompt (returns dict with structured data)
        result = self.router._extract_user_prompt(messages)
        user_prompt = result["user_prompt"]

        # Should extract just the actual question
        assert "What is Python?" in user_prompt
        assert "system-reminder" not in user_prompt
        assert "claudeMd" not in user_prompt
        assert "currentDate" not in user_prompt

    def test_extract_and_classify_code_debug_request(self):
        """Test extraction and classification of a debug request with code."""
        messages = [
            {
                "role": "user",
                "content": """<system-reminder>
Token usage: 1000/200000
</system-reminder>

# claudeMd
# Rules...

# currentDate
Today's date is 2026-03-30.

Debug this authentication error:

```python
def login(username, password):
    user = User.find(username)
    return user.password == password  # Bug here
```"""
            }
        ]

        result = self.router._extract_user_prompt(messages)
        user_prompt = result["user_prompt"]

        # Should extract the request text and remove system context
        assert "Debug this authentication error" in user_prompt
        assert "system-reminder" not in user_prompt
        assert "claudeMd" not in user_prompt
        assert "currentDate" not in user_prompt

        # Result should have the expected structure
        assert isinstance(result, dict)
        assert "user_prompt" in result
        assert "code_context" in result
        assert "selected_context" in result

    def test_extract_with_git_status(self):
        """Test extraction removes git status information."""
        messages = [
            {
                "role": "user",
                "content": """<system-reminder>
SessionStart success
</system-reminder>

gitStatus: This is the git status
Current branch: main
Status: (clean)

Implement a rate limiter for my API"""
            }
        ]

        result = self.router._extract_user_prompt(messages)
        user_prompt = result["user_prompt"]

        # Git status should be removed
        assert "gitStatus" not in user_prompt
        assert "Current branch" not in user_prompt
        assert "Status:" not in user_prompt

        # Actual request should be preserved
        assert "Implement a rate limiter" in user_prompt

    def test_empty_message(self):
        """Test handling of empty messages."""
        messages = []

        result = self.router._extract_user_prompt(messages)

        # Should return empty dict structure
        assert result["user_prompt"] == ""
        assert result["selected_context"] is None
        assert result["code_context"] is None
        assert result["urls"] == []
        assert result["file_paths"] == []
        assert result["attachments"] == []

    def test_multimodal_message(self):
        """Test extraction from multimodal content (text + images)."""
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": """<system-reminder>
System info
</system-reminder>

What's in this screenshot?"""
                    },
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": "..."}
                    }
                ]
            }
        ]

        result = self.router._extract_user_prompt(messages)
        user_prompt = result["user_prompt"]

        assert "What's in this screenshot?" in user_prompt
        assert "system-reminder" not in user_prompt

        # Should also extract attachment metadata
        assert len(result["attachments"]) == 1
        assert result["attachments"][0]["type"] == "image"
        assert result["attachments"][0]["media_type"] == "image/png"

    def test_extraction_metrics(self):
        """Test that extraction significantly reduces message size."""
        # Large message with lots of system context
        large_system_context = """<system-reminder>
SessionStart:startup hook success: Project type: {"languages":["python"]}
</system-reminder><system-reminder>
The following skills are available for use:
- python-testing: Python testing strategies
- fastapi-patterns: FastAPI best practices
- django-patterns: Django architecture patterns
(... 50+ more skills ...)
</system-reminder>

# claudeMd
Contents of /Users/user/.claude/CLAUDE.md:

# Coding Standards
Always write tests first
... (lots more content) ...

# Testing Requirements
80% minimum coverage
... (lots more content) ...

# currentDate
Today's date is 2026-03-30.

gitStatus: git status info
Current branch: main
Status: (clean)

Create a simple hello world API endpoint"""

        messages = [{"role": "user", "content": large_system_context}]

        result = self.router._extract_user_prompt(messages)
        user_prompt = result["user_prompt"]

        # Extracted prompt should be much smaller
        original_length = len(large_system_context)
        extracted_length = len(user_prompt)

        # Should reduce by at least 70%
        reduction_ratio = extracted_length / original_length
        assert reduction_ratio < 0.3, f"Extraction only reduced by {(1-reduction_ratio)*100:.1f}%"

        # Should still contain the actual request
        assert "hello world API endpoint" in user_prompt

    def test_falls_back_to_previous_user_when_latest_assistant_is_tool_only(self):
        """Should ignore tool-only assistant messages and use prior user prompt."""
        messages = [
            {
                "role": "user",
                "content": "read this: https://adc.github.trendmicro.com/jainam-shah/PromptIQ"
            },
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "toolu_1", "name": "ToolSearch", "input": {"query": "abc"}}
                ]
            }
        ]

        result = self.router._extract_user_prompt(messages)
        assert result["user_prompt"] == "read this: https://adc.github.trendmicro.com/jainam-shah/PromptIQ"
        assert result["message_role"] == "user"

    def test_skips_empty_recent_user_message_and_uses_previous_user(self):
        """Should skip interrupted/empty recent user message and use previous valid one."""
        messages = [
            {
                "role": "user",
                "content": "read this wiki: https://adc.github.trendmicro.com/wiki/page"
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "[Request interrupted by user]"}
                ]
            }
        ]

        result = self.router._extract_user_prompt(messages)
        assert result["user_prompt"] == "read this wiki: https://adc.github.trendmicro.com/wiki/page"
        assert result["message_role"] == "user"

    def test_returns_empty_when_only_assistant_messages_exist(self):
        """Should not classify assistant/tool messages as user intent."""
        messages = [
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "Let me use the GitHub tool."},
                    {"type": "tool_use", "id": "toolu_2", "name": "ToolSearch", "input": {"query": "repo"}}
                ]
            }
        ]

        result = self.router._extract_user_prompt(messages)
        assert result["user_prompt"] == ""
        assert result["message_role"] is None

    def test_extracts_request_metadata_from_kwargs(self):
        """Should normalize metadata fields from kwargs and incoming metadata payload."""
        result = self.router._extract_request_metadata(
            messages=[],
            kwargs={
                "userId": "user-123",
                "metadata": {
                    "sessionID": "session-456",
                    "promptId": "prompt-789",
                    "request_id": "req-0001",
                },
            },
        )

        assert result["user_id"] == "user-123"
        assert result["session_id"] == "session-456"
        assert result["prompt_id"] == "prompt-789"
        assert result["request_id"] == "req-0001"

    def test_extracts_request_metadata_from_prompt_text(self):
        """Should parse metadata-like keys from prompt text when explicit kwargs are missing."""
        messages = [
            {
                "role": "user",
                "content": """Please process this request.
userId: user-from-text
sessionID=session-from-text
promptID: prompt-from-text
conversationId: convo-from-text
"""
            }
        ]

        result = self.router._extract_request_metadata(messages=messages, kwargs={})

        assert result["user_id"] == "user-from-text"
        assert result["session_id"] == "session-from-text"
        assert result["prompt_id"] == "prompt-from-text"
        assert result["conversation_id"] == "convo-from-text"

    def test_derives_session_id_from_composite_user_id(self):
        """Should derive session_id when Claude sends it inside user_id."""
        result = self.router._extract_request_metadata(
            messages=[],
            kwargs={
                "metadata": {
                    "user_id": "user_b10de9040cd73905c0a04d3e870f304d92ea58f4276f8eeb116a713086e508a1_account__session_f2941680-9145-469f-bc66-98c55caca791"
                }
            },
        )

        assert result["user_id"] == "b10de9040cd73905c0a04d3e870f304d92ea58f4276f8eeb116a713086e508a1"
        assert result["session_id"] == "f2941680-9145-469f-bc66-98c55caca791"
