"""
Unit tests for prompt extraction module.

Tests extraction of actual user requests from Claude Code messages containing
system context, CLAUDE.md files, skills lists, etc.
"""

import pytest
from backend.intelligence.prompt_extractor import PromptExtractor, ExtractedPrompt


class TestPromptExtractor:
    """Test suite for PromptExtractor."""

    def setup_method(self):
        """Initialize extractor for each test."""
        self.extractor = PromptExtractor()

    def test_simple_message_no_system_context(self):
        """Test extraction from simple message without system context."""
        raw_message = "What is Python?"

        result = self.extractor.extract(raw_message)

        assert result.actual_request == "What is Python?"
        assert result.has_context is False
        assert result.selected_context is None
        assert result.extracted_length == 15

    def test_message_with_system_reminder(self):
        """Test extraction removes system-reminder tags."""
        raw_message = """<system-reminder>
SessionStart:startup hook success
</system-reminder>

How do I implement authentication?"""

        result = self.extractor.extract(raw_message)

        assert "system-reminder" not in result.actual_request
        assert "SessionStart" not in result.actual_request
        assert "How do I implement authentication?" in result.actual_request

    def test_message_with_claude_md(self):
        """Test extraction removes CLAUDE.md content."""
        raw_message = """<system-reminder>
Token usage: 33394/200000; 166606 remaining
</system-reminder>

# claudeMd
Contents of /Users/user/.claude/CLAUDE.md:

# Git Workflow
Always use conventional commits

# currentDate
Today's date is 2026-03-30.

Create a FastAPI endpoint for user login"""

        result = self.extractor.extract(raw_message)

        assert "claudeMd" not in result.actual_request
        assert "CLAUDE.md" not in result.actual_request
        assert "Git Workflow" not in result.actual_request
        assert "currentDate" not in result.actual_request
        assert "Create a FastAPI endpoint for user login" in result.actual_request

    def test_message_with_selected_code(self):
        """Test extraction filters out code blocks from user message.

        Note: Code blocks in user messages are filtered out during extraction.
        Only IDE-selected code (from system-reminders) is preserved in selected_context.
        """
        raw_message = """Fix this bug:

```python
def calculate(x, y):
    return x / y  # Bug: division by zero
```

The function crashes when y is 0"""

        result = self.extractor.extract(raw_message)

        # Code blocks are filtered out, only text remains
        assert "Fix this bug" in result.actual_request
        assert "The function crashes when y is 0" in result.actual_request
        # Code block is removed
        assert "def calculate" not in result.actual_request

    def test_complex_real_world_message(self):
        """Test extraction from realistic Claude Code message."""
        raw_message = """<system-reminder>
SessionStart:startup hook success: Project type: {"languages":["python"],"frameworks":["fastapi"]}
</system-reminder><system-reminder>
The following skills are available for use:

- python-testing: Python testing strategies
- fastapi-patterns: FastAPI best practices
</system-reminder>

# claudeMd
Contents of /Users/user/.claude/CLAUDE.md:

# Coding Standards
Always write tests first

# Testing Requirements
80% minimum coverage

# currentDate
Today's date is 2026-03-30.

gitStatus: This is the git status at the start of the conversation.
Current branch: main
Status: (clean)

I need help implementing a rate limiter for my API endpoints"""

        result = self.extractor.extract(raw_message)

        # System context should be removed
        assert "system-reminder" not in result.actual_request
        assert "SessionStart" not in result.actual_request
        assert "skills are available" not in result.actual_request
        assert "claudeMd" not in result.actual_request
        assert "Coding Standards" not in result.actual_request
        assert "currentDate" not in result.actual_request
        assert "gitStatus" not in result.actual_request

        # Actual request should be preserved
        assert "I need help implementing a rate limiter" in result.actual_request

    def test_empty_message(self):
        """Test extraction from empty message."""
        result = self.extractor.extract("")

        assert result.actual_request == ""
        assert result.has_context is False
        assert result.extracted_length == 0

    def test_only_system_context(self):
        """Test extraction when message is only system context."""
        raw_message = """<system-reminder>
Token usage: 1000/200000
</system-reminder>

# claudeMd
Contents of CLAUDE.md

# currentDate
Today's date is 2026-03-30."""

        result = self.extractor.extract(raw_message)

        # Should return empty or minimal string
        assert len(result.actual_request) < 50  # Mostly cleaned up

    def test_message_with_multiple_code_blocks(self):
        """Test extraction filters out multiple code blocks from user message.

        Note: All code blocks in user messages are filtered out during extraction.
        """
        raw_message = """Review these two functions:

```python
def add(a, b):
    return a + b
```

```python
def subtract(a, b):
    return a - b
```

Which one is more efficient?"""

        result = self.extractor.extract(raw_message)

        # Code blocks are filtered out, only text remains
        assert "Review these two functions" in result.actual_request
        assert "Which one is more efficient?" in result.actual_request
        # Code blocks are removed
        assert "def add" not in result.actual_request
        assert "def subtract" not in result.actual_request

    def test_get_full_context_without_code(self):
        """Test get_full_context when no code or IDE context."""
        extracted = ExtractedPrompt(
            actual_request="What is FastAPI?",
            selected_context=None,
            has_context=False,
            raw_message_length=100,
            extracted_length=16
        )

        full_context = self.extractor.get_full_context(extracted)

        # get_full_context always wraps with [User Request] header
        assert full_context == "[User Request]\nWhat is FastAPI?"

    def test_get_full_context_with_code(self):
        """Test get_full_context when code is selected (no IDE context)."""
        extracted = ExtractedPrompt(
            actual_request="Fix this bug",
            selected_context="```python\ndef foo():\n    pass\n```",
            has_context=True,
            raw_message_length=200,
            extracted_length=12
        )

        full_context = self.extractor.get_full_context(extracted)

        assert "Fix this bug" in full_context
        assert "def foo" in full_context

    def test_extraction_metrics(self):
        """Test that extraction metrics are correctly calculated."""
        raw_message = """<system-reminder>
System info here (100 chars long)
</system-reminder>

What is Python?"""

        result = self.extractor.extract(raw_message)

        # Raw message should be longer than extracted
        assert result.raw_message_length > result.extracted_length
        assert result.extracted_length > 0

    def test_message_with_git_status(self):
        """Test extraction removes git status information."""
        raw_message = """gitStatus: This is the git status at the start of the conversation.
Current branch: main

Main branch (you will usually use this for PRs): main

Status:
(clean)

Recent commits:
8012125 initial commit

How do I create a new branch?"""

        result = self.extractor.extract(raw_message)

        assert "gitStatus" not in result.actual_request
        assert "Current branch" not in result.actual_request
        assert "Recent commits" not in result.actual_request
        assert "How do I create a new branch?" in result.actual_request

    def test_preserves_user_code_examples(self):
        """Test extraction of user question with code example.

        Note: Code blocks are filtered out, only the question text is preserved.
        """
        raw_message = """How do I use `async` and `await` in Python?

For example, with something like:

```python
async def fetch_data():
    result = await api_call()
    return result
```"""

        result = self.extractor.extract(raw_message)

        # The question text is preserved
        assert "How do I use" in result.actual_request
        assert "async" in result.actual_request
        assert "For example, with something like" in result.actual_request

        # Code block is filtered out
        assert "async def fetch_data" not in result.actual_request

    def test_extract_ide_context_opened_file(self):
        """Test extraction of IDE context when file is opened."""
        raw_message = """<system-reminder>
The user opened the file /path/to/file.py in the IDE.
This may or may not be related to the current task.
</system-reminder>

fix this bug"""

        result = self.extractor.extract(raw_message)

        # IDE context should be extracted
        assert result.selected_context is not None
        assert "/path/to/file.py" in result.selected_context
        assert "opened the file" in result.selected_context.lower()
        assert result.has_context is True

        # System reminder should be removed from actual request
        assert "system-reminder" not in result.actual_request
        assert "fix this bug" in result.actual_request

    def test_extract_ide_context_selected_lines(self):
        """Test extraction of IDE context when lines are selected."""
        raw_message = """<system-reminder>
The user selected the lines 22 to 35 from /Users/user/project/app.py:

def calculate_total(items):
    total = 0
    for item in items:
        total += item.price
    return total

This may or may not be related to the current task.
</system-reminder>

add error handling to this function"""

        result = self.extractor.extract(raw_message)

        # IDE context should be extracted
        assert result.selected_context is not None
        assert "lines 22 to 35" in result.selected_context.lower()
        assert "/Users/user/project/app.py" in result.selected_context
        assert result.has_context is True

        # Actual request should be clean
        assert "add error handling" in result.actual_request

    def test_extract_ide_context_multiple_reminders(self):
        """Test extraction when multiple system reminders exist."""
        raw_message = """<system-reminder>
SessionStart:startup hook success
</system-reminder>
<system-reminder>
The user opened the file /path/to/config.py in the IDE.
This may or may not be related to the current task.
</system-reminder>
<parameter name="Token usage: 1000/200000
</system-reminder>

explain this configuration"""

        result = self.extractor.extract(raw_message)

        # IDE context should be extracted (only IDE-related reminder)
        assert result.selected_context is not None
        assert "/path/to/config.py" in result.selected_context
        assert result.has_context is True

        # Non-IDE reminders should NOT be in IDE context
        assert "SessionStart" not in (result.selected_context or "")
        assert "Token usage" not in (result.selected_context or "")

        # Actual request should be clean
        assert "explain this configuration" in result.actual_request

    def test_get_full_context_with_ide_context(self):
        """Test get_full_context includes IDE context for classification."""
        extracted = ExtractedPrompt(
            actual_request="fix this bug",
            selected_context="The user opened the file /path/to/file.py in the IDE.\n\n```python\ndef foo():\n    pass\n```",
            has_context=True,
            raw_message_length=500,
            extracted_length=12
        )

        full_context = self.extractor.get_full_context(extracted)

        # Should include all context for classifier
        assert "/path/to/file.py" in full_context
        assert "fix this bug" in full_context
        assert "def foo" in full_context

    def test_get_full_context_ide_only(self):
        """Test get_full_context with only IDE context (no selected code)."""
        extracted = ExtractedPrompt(
            actual_request="what does this file do?",
            selected_context="The user opened the file /path/to/utils.py in the IDE.",
            has_context=True,
            raw_message_length=200,
            extracted_length=24
        )

        full_context = self.extractor.get_full_context(extracted)

        # Should include IDE context and request
        assert "/path/to/utils.py" in full_context
        assert "what does this file do?" in full_context

    def test_no_ide_context_extraction(self):
        """Test that non-IDE system reminders don't get extracted as IDE context."""
        raw_message = """<system-reminder>
SessionStart:startup hook success: Success
</system-reminder>
<system-reminder>
The following skills are available for use with the Skill tool
</system-reminder>

how do I write a test?"""

        result = self.extractor.extract(raw_message)

        # Should NOT have IDE context
        assert result.selected_context is None

        # has_context should be False (no code or IDE context)
        assert result.has_context is False

        # Actual request should be extracted
        assert "how do I write a test?" in result.actual_request
