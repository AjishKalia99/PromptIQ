"""
Prompt extraction module for parsing actual user requests from Claude Code messages.

Claude Code messages contain extensive system context (CLAUDE.md, system-reminder,
skills, git status, etc.). This module extracts just the actual user request for
accurate classification.
"""

import re
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any


@dataclass
class AttachmentInfo:
    """Information about attached files/documents/images."""
    type: str  # "image", "document", "pdf"
    media_type: Optional[str] = None  # "image/jpeg", "application/pdf", etc.
    name: Optional[str] = None  # filename if available
    size_hint: Optional[str] = None  # "base64" indicates attachment present


@dataclass
class ExtractedPrompt:
    """Result of prompt extraction."""
    actual_request: str
    selected_context: Optional[str] = None  # IDE selection metadata (e.g., "The user selected lines 23-226 from file.py")
    code_context: Optional[str] = None  # Unified: file type classification OR pasted content type (e.g., "text block selected in python file" or "python error traceback")
    attachments: List[AttachmentInfo] = field(default_factory=list)  # Attached files/images
    urls: List[str] = field(default_factory=list)  # URLs in the request
    file_paths: List[str] = field(default_factory=list)  # File paths mentioned
    has_context: bool = False
    raw_message_length: int = 0
    extracted_length: int = 0


class PromptExtractor:
    """
    Extracts actual user requests from Claude Code messages.

    Claude Code sends messages with structure:
    1. <system-reminder> tags with various metadata (INCLUDING IDE CONTEXT!)
    2. claudeMd context (CLAUDE.md files, rules, settings)
    3. currentDate
    4. gitStatus
    5. Selected code/context (if any)
    6. **Actual user request** (usually at the very end)
    """

    # Compiled regex patterns (class-level for performance)
    SELECTED_CODE_PATTERN = re.compile(r'```[\w]*\n.*?```', re.DOTALL)
    SYSTEM_REMINDER_PATTERN = re.compile(r'<system-reminder>(.*?)</system-reminder>', re.DOTALL | re.IGNORECASE)
    SYSTEM_REMINDER_REMOVE_PATTERN = re.compile(r'<system-reminder>.*?</system-reminder>', re.DOTALL | re.IGNORECASE)

    # Pattern for IDE context in system-reminder tags
    IDE_CONTEXT_PATTERNS = [
        re.compile(r'The user opened the file ([^\s]+)', re.IGNORECASE),
        re.compile(r'The user selected.*?lines (\d+) to (\d+) from ([^\s]+)', re.IGNORECASE),
        re.compile(r'The user selected.*?from ([^\s]+)', re.IGNORECASE),
    ]

    # Patterns for pasted content detection
    TRACEBACK_PATTERN = re.compile(r'Traceback \(most recent call last\)|File ".*?", line \d+')
    ERROR_PATTERN = re.compile(r'(Error:|Exception:|ERROR:|WARN:|WARNING:)\s*\w+')
    LOG_PATTERN = re.compile(r'(INFO:|DEBUG:|TRACE:|FATAL:)')
    CODE_PATTERN = re.compile(r'(def \w+\(|class \w+|function \w+\(|import \w+|from \w+ import)')
    ERROR_TYPE_PATTERN = re.compile(r'(\w+Error|\w+Exception):')
    JAVA_STACK_PATTERN = re.compile(r'at \w+\.\w+\(.*?:\d+\)')
    JS_ERROR_PATTERN = re.compile(r'at .*? \(.*?:\d+:\d+\)')
    SQL_PATTERN = re.compile(r'\b(SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP)\b', re.IGNORECASE)
    QUESTION_STOP_PATTERN = re.compile(r'^(Traceback|File "|ERROR:|INFO:|DEBUG:|at \w+\.|def \w+|class \w+|function \w+)')

    # Pattern for URLs (http, https, ftp)
    URL_PATTERN = re.compile(r'https?://[^\s<>"{}|\\^`\[\]]+|ftp://[^\s<>"{}|\\^`\[\]]+')

    # Pattern for file paths (Unix and Windows)
    FILE_PATH_PATTERN = re.compile(r'(?:/[a-zA-Z0-9_\-./]+)|(?:[A-Z]:\\[a-zA-Z0-9_\-\\./]+)|(?:~/[a-zA-Z0-9_\-./]+)')

    # Common system context markers (non-IDE related)
    SYSTEM_MARKERS = [
        "You are Claude Code",
        "SessionStart:",
        "The following skills are available",
        "You have been invoked in the following environment",
        "IMPORTANT: this context may or may not be relevant",
        "Token usage:",
        "Today's date is",
        "Current branch:",
        "Main branch",
        "Status:",
        "Recent commits:",
        "gitStatus:",
    ]

    # IDE context keywords for detection
    IDE_KEYWORDS = ['opened the file', 'selected', 'cursor at', 'viewing']

    # Question indicator keywords
    QUESTION_INDICATORS = [
        'can you', 'could you', 'please', 'help', 'fix', 'error', 'issue',
        'getting', 'trying to', 'how do', 'what', 'why', 'explain', 'review'
    ]

    # File type mappings
    FILE_TYPE_MAP = {
        'py': 'python file',
        'js': 'javascript file',
        'jsx': 'react file',
        'ts': 'typescript file',
        'tsx': 'react typescript file',
        'java': 'java file',
        'kt': 'kotlin file',
        'go': 'go file',
        'rs': 'rust file',
        'cpp': 'c++ file',
        'cc': 'c++ file',
        'cxx': 'c++ file',
        'c': 'c file',
        'h': 'header file',
        'hpp': 'c++ header file',
        'cs': 'c# file',
        'rb': 'ruby file',
        'php': 'php file',
        'swift': 'swift file',
        'html': 'html file',
        'css': 'css file',
        'scss': 'scss file',
        'sass': 'sass file',
        'json': 'json file',
        'xml': 'xml file',
        'yaml': 'yaml file',
        'yml': 'yaml file',
        'md': 'markdown file',
        'txt': 'text file',
        'sh': 'shell script',
        'bash': 'bash script',
        'sql': 'sql file',
        'vue': 'vue file',
        'svelte': 'svelte file',
    }

    def extract(self, raw_message: str) -> ExtractedPrompt:
        """
        Extract actual user request from raw Claude Code message.

        Args:
            raw_message: Full message from Claude Code (includes system context)

        Returns:
            ExtractedPrompt with actual user request and optional selected context
        """
        if not raw_message or not raw_message.strip():
            return ExtractedPrompt(
                actual_request="",
                raw_message_length=0,
                extracted_length=0
            )

        original_length = len(raw_message)

        # Step 1: Extract IDE selection metadata from system-reminder tags (BEFORE removing them)
        # Returns: "The user selected lines 23-226 from /path/to/file.py"
        selected_context = self._extract_ide_context(raw_message)

        # Step 2: Extract file type classification from system-reminder tags (BEFORE removing them)
        # Returns something like "text block selected in python file"
        code_context_from_selection = self._extract_selected_code_from_reminders(raw_message)

        # Step 3: Remove system-reminder tags
        cleaned = self._remove_system_reminders(raw_message)

        # Step 4: Remove claudeMd section
        cleaned = self._remove_claude_md_section(cleaned)

        # Step 5: Remove currentDate section
        cleaned = self._remove_current_date_section(cleaned)

        # Step 6: Remove gitStatus section
        cleaned = self._remove_git_status_section(cleaned)

        # Step 7: Remove system markers
        cleaned = self._remove_system_markers(cleaned)

        # Step 8: Clean up whitespace
        cleaned = self._clean_whitespace(cleaned)

        # Step 9: Extract the actual user request
        # Usually the last meaningful text after all system context
        actual_request = self._extract_user_request(cleaned)

        # Step 10: Detect and classify pasted code/logs in the user's request
        # If user pasted code/logs, extract just their question and classify the pasted content
        pasted_content_classification = self._detect_and_classify_pasted_content(actual_request)

        # If pasted content was detected, extract the clean question
        if pasted_content_classification:
            actual_request = self._extract_question_from_pasted_content(actual_request)

        # Step 11: Unify code_context: prefer pasted content classification, fall back to IDE selection
        code_context = pasted_content_classification or code_context_from_selection

        # Step 12: Extract URLs and file paths ONLY from the user's actual request
        # (not from system context that was removed)
        urls = self._extract_urls(actual_request)
        file_paths = self._extract_file_paths(actual_request)

        return ExtractedPrompt(
            actual_request=actual_request,
            selected_context=selected_context,  # IDE selection metadata
            code_context=code_context,  # Unified: file type classification OR pasted content type
            urls=urls,
            file_paths=file_paths,
            has_context=(
                code_context is not None or
                selected_context is not None or
                len(urls) > 0 or
                len(file_paths) > 0
            ),
            raw_message_length=original_length,
            extracted_length=len(actual_request)
        )

    def _extract_ide_context(self, text: str) -> Optional[str]:
        """
        Extract IDE context from system-reminder tags.

        IDE context includes:
        - Currently opened file
        - Selected lines/ranges
        - Other IDE state information

        This is CRITICAL for understanding user intent in requests like:
        - "fix this bug" → needs to know which file/lines
        - "add a test for this" → needs to know what "this" refers to
        - "explain this code" → needs the code context

        Returns only the metadata (e.g., "The user selected lines 41 to 273 from file.py")
        NOT the actual code content.
        """
        reminders = self.SYSTEM_REMINDER_PATTERN.findall(text)
        ide_context_parts = []

        for reminder in reminders:
            # Check if this reminder contains IDE context
            reminder_lower = reminder.lower()
            if not any(keyword in reminder_lower for keyword in self.IDE_KEYWORDS):
                continue

            # Extract the relevant IDE context
            for ide_pattern in self.IDE_CONTEXT_PATTERNS:
                match = ide_pattern.search(reminder)
                if match:
                    # Extract only the metadata line (before the colon if present)
                    lines = reminder.strip().split('\n', 1)  # Only split on first newline
                    if lines:
                        metadata_line = lines[0].rstrip(':').strip()
                        if metadata_line:  # Only add non-empty lines
                            ide_context_parts.append(metadata_line)
                    break

        return "\n".join(ide_context_parts) if ide_context_parts else None

    def _remove_system_reminders(self, text: str) -> str:
        """Remove <system-reminder> tags and their content."""
        return self.SYSTEM_REMINDER_REMOVE_PATTERN.sub('', text)

    def _remove_claude_md_section(self, text: str) -> str:
        """
        Remove claudeMd section.

        Finds "# claudeMd" and removes everything until:
        - "# currentDate"
        - "gitStatus:"
        - Or a line that looks like a user request (starts with capital letter at beginning of line)
        """
        # Split by "# claudeMd" marker
        if '# claudeMd' not in text and '# claudemd' not in text.lower():
            return text

        # Find the start of claudeMd section
        match = re.search(r'# claudeMd', text, re.IGNORECASE)
        if not match:
            return text

        start_idx = match.start()

        # Find the end: look for next major section or user content
        # End markers: "# currentDate", "gitStatus:", or text that looks like a user request
        end_markers = [
            (r'\n# currentDate', re.IGNORECASE),
            (r'\ngitStatus:', re.IGNORECASE),
        ]

        end_idx = len(text)
        for pattern, flags in end_markers:
            end_match = re.search(pattern, text[start_idx:], flags)
            if end_match:
                end_idx = start_idx + end_match.start()
                break

        # If no marker found, look for user content (sentence starting at beginning of line)
        if end_idx == len(text):
            # Look for a line that starts with a capital letter and ends with punctuation
            user_content_match = re.search(
                r'\n\n([A-Z][^#\n][^\n]*[.?!])',
                text[start_idx:]
            )
            if user_content_match:
                end_idx = start_idx + user_content_match.start()

        return text[:start_idx] + text[end_idx:]

    def _remove_current_date_section(self, text: str) -> str:
        """Remove currentDate section."""
        # Match "# currentDate" until the next section or user content
        pattern = re.compile(
            r'# currentDate.*?(?=\n\s*(?:gitStatus:|[A-Z][a-z].*?[.?!])|$)',
            re.DOTALL | re.IGNORECASE
        )
        return pattern.sub('', text)

    def _remove_git_status_section(self, text: str) -> str:
        """
        Remove gitStatus section.

        Removes from "gitStatus:" until we find text that looks like a user request.
        """
        if 'gitStatus:' not in text:
            return text

        # Find start of gitStatus
        match = re.search(r'gitStatus:', text, re.IGNORECASE)
        if not match:
            return text

        start_idx = match.start()

        # Find end: look for text that looks like a user request
        # User requests typically start with a capital letter and form a sentence
        # Try double newline first (more common)
        end_match = re.search(
            r'\n\n([A-Z][^#\n][^\n]*)',  # Double newline + capital letter + not a heading
            text[start_idx:]
        )

        if not end_match:
            # Try single newline followed by a question or statement
            end_match = re.search(
                r'\n([A-Z][^#\n][^\n]*[.?!])',  # Single newline + sentence
                text[start_idx:]
            )

        if end_match:
            end_idx = start_idx + end_match.start()
            # Keep the user content
            return text[:start_idx] + text[end_idx:]
        else:
            # No user content found after gitStatus, remove everything
            return text[:start_idx]

    def _classify_file_type(self, file_path: str) -> str:
        """
        Classify file type from file extension.

        Args:
            file_path: Path to the file

        Returns:
            Human-readable file type description
        """
        if '.' not in file_path:
            return "text file"

        ext = file_path.rsplit('.', 1)[-1].lower()
        return self.FILE_TYPE_MAP.get(ext, f"{ext} file")

    def _extract_selected_code_from_reminders(self, text: str) -> Optional[str]:
        """
        Extract file type classification from system-reminder tags.

        Instead of returning the actual code, returns a simple classification
        like "text block selected in python file".
        """
        reminders = self.SYSTEM_REMINDER_PATTERN.findall(text)
        file_types = []

        for reminder in reminders:
            # Check if this reminder contains selected code
            reminder_lower = reminder.lower()
            if 'selected' not in reminder_lower or 'lines' not in reminder_lower:
                continue

            # Extract file path from the reminder
            # Pattern: "The user selected lines X to Y from /path/to/file.py:"
            file_match = re.search(r'from\s+([^\s:]+)', reminder)
            if file_match:
                file_path = file_match.group(1)
                file_type = self._classify_file_type(file_path)
                file_types.append(f"text block selected is in {file_type}")

        return ", ".join(self._unique_list(file_types)) if file_types else None

    @staticmethod
    def _unique_list(items: List[str]) -> List[str]:
        """Remove duplicates while preserving order."""
        seen = set()
        result = []
        for item in items:
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result

    def _remove_system_markers(self, text: str) -> str:
        """Remove lines containing system markers."""
        lines = text.split('\n')
        filtered_lines = []

        for line in lines:
            # Skip lines that start with or contain system markers
            is_system_line = any(
                marker.lower() in line.lower()
                for marker in self.SYSTEM_MARKERS
            )

            if not is_system_line:
                filtered_lines.append(line)

        return '\n'.join(filtered_lines)

    def _clean_whitespace(self, text: str) -> str:
        """Clean up excessive whitespace and empty lines."""
        # Remove multiple consecutive newlines
        text = re.sub(r'\n\s*\n\s*\n+', '\n\n', text)

        # Remove leading/trailing whitespace
        text = text.strip()

        return text

    def _extract_user_request(self, text: str) -> str:
        """
        Extract the actual user request.

        After removing all system context, what remains should be:
        1. User's actual question/request
        2. Any code they selected

        The user request is typically the non-code text.
        """
        # Remove code blocks temporarily to get just the request
        text_without_code = self.SELECTED_CODE_PATTERN.sub('', text)

        # Clean up
        text_without_code = self._clean_whitespace(text_without_code)

        # If nothing left, return original text
        if not text_without_code:
            return text.strip()

        return text_without_code.strip()

    def _extract_urls(self, text: str) -> List[str]:
        """
        Extract URLs from text.

        Finds http://, https://, and ftp:// URLs.

        Args:
            text: Text to search for URLs

        Returns:
            List of URLs found (duplicates removed, order preserved)
        """
        urls = self.URL_PATTERN.findall(text)
        return self._unique_list(urls)

    def _extract_file_paths(self, text: str) -> List[str]:
        """
        Extract file paths from text.

        Finds Unix-style paths (/path/to/file), Windows paths (C:\\path\\to\\file),
        and home directory paths (~/path/to/file).

        Args:
            text: Text to search for file paths

        Returns:
            List of file paths found (excludes URLs, duplicates removed)
        """
        # Remove all URLs from the text to avoid false matches
        text_without_urls = self.URL_PATTERN.sub('', text)
        paths = self.FILE_PATH_PATTERN.findall(text_without_urls)

        # Filter out very short matches and remove duplicates
        valid_paths = [p for p in paths if len(p) > 3]
        return self._unique_list(valid_paths)

    def _detect_and_classify_pasted_content(self, text: str) -> Optional[str]:
        """
        Detect if user pasted code, logs, or error traces in their message.
        Returns a classification if pasted content is detected, None otherwise.

        Detects:
        - Python/Java/JS stack traces
        - Log lines (ERROR:, INFO:, DEBUG:)
        - Code patterns (function/class definitions, imports)

        Returns:
            Classification string or None
            Examples: "python error traceback", "javascript code snippet", "server logs"
        """
        # Don't classify short messages
        if len(text) < 200:
            return None

        # Count indicators using pre-compiled patterns
        traceback_count = len(self.TRACEBACK_PATTERN.findall(text))
        error_count = len(self.ERROR_PATTERN.findall(text))
        log_count = len(self.LOG_PATTERN.findall(text))
        code_count = len(self.CODE_PATTERN.findall(text))

        # Python traceback detection
        if traceback_count >= 2 or (traceback_count >= 1 and error_count >= 1):
            error_match = self.ERROR_TYPE_PATTERN.search(text)
            if error_match:
                return f"python error traceback ({error_match.group(1)})"
            return "python error traceback"

        # Java stack trace detection
        if self.JAVA_STACK_PATTERN.search(text) and error_count >= 1:
            return "java stack trace"

        # JavaScript error detection
        if self.JS_ERROR_PATTERN.search(text) and error_count >= 1:
            return "javascript error trace"

        # Log lines detection
        if log_count >= 3 or (log_count >= 2 and error_count >= 1):
            return "application logs"

        # Code snippet detection (2+ indicators)
        if code_count >= 2:
            return self._classify_code_snippet(text)

        # SQL queries detection
        if len(self.SQL_PATTERN.findall(text)) >= 2:
            return "SQL query"

        return None

    def _classify_code_snippet(self, text: str) -> str:
        """Classify the type of code snippet based on language-specific keywords."""
        if 'def ' in text or 'class ' in text:
            return "python code snippet"
        elif 'function ' in text or 'const ' in text:
            return "javascript code snippet"
        elif 'public class' in text or 'private ' in text:
            return "java code snippet"
        return "code snippet"

    def _extract_question_from_pasted_content(self, text: str) -> str:
        """
        Extract the user's actual question from a message containing pasted code/logs.

        The question is usually in the first 1-3 sentences before the pasted content.

        Args:
            text: Full message with pasted content

        Returns:
            Just the user's question, without the pasted content
        """
        lines = text.split('\n')
        question_lines = []
        question_text = ''

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Stop at traceback or log patterns
            if self.QUESTION_STOP_PATTERN.match(line):
                break

            # Check if line looks like a question or request
            line_lower = line.lower()
            is_question = (
                any(indicator in line_lower for indicator in self.QUESTION_INDICATORS) or
                line.endswith('?')
            )

            if is_question or question_lines:
                question_lines.append(line)
                question_text = ' '.join(question_lines)

                # Stop after 3 sentences or 200 chars
                if len(question_lines) >= 3 or len(question_text) > 200:
                    break

        if question_lines:
            return question_text.strip()

        # Fallback: take first sentence
        sentences = re.split(r'[.!?]\s+', text, maxsplit=1)
        return sentences[0].strip() if sentences else text[:200].strip()

    def extract_from_multimodal_content(self, content_blocks: List[Dict[str, Any]]) -> ExtractedPrompt:
        """
        Extract prompt from multimodal content blocks (text + images + documents).

        Claude Code sends messages with content as a list of blocks:
        [
            {"type": "text", "text": "..."},
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", ...}},
            {"type": "document", "source": {...}, "title": "file.pdf"}
        ]

        This method extracts:
        - Text content (combined from all text blocks)
        - Attachment metadata (images, PDFs, documents)
        - URLs in the text
        - File paths in the text

        Args:
            content_blocks: List of content blocks from Claude API message

        Returns:
            ExtractedPrompt with text, attachments, URLs, and file paths
        """
        text_parts = []
        attachments = []

        for block in content_blocks:
            block_type = block.get("type", "")

            if block_type == "text":
                text_parts.append(block.get("text", ""))

            elif block_type == "image":
                # Extract image metadata
                source = block.get("source", {})
                attachments.append(AttachmentInfo(
                    type="image",
                    media_type=source.get("media_type"),
                    size_hint=source.get("type")  # "base64" indicates it's attached
                ))

            elif block_type == "document":
                # Extract document metadata
                source = block.get("source", {})
                attachments.append(AttachmentInfo(
                    type="document",
                    media_type=source.get("media_type", "application/pdf"),
                    name=block.get("title"),
                    size_hint=source.get("type")
                ))

        # Combine all text parts
        combined_text = "\n".join(text_parts)

        # Extract using existing text extraction logic
        base_extraction = self.extract(combined_text)

        # Extract URLs and file paths ONLY from the actual user request
        # (not from system context, CLAUDE.md, etc.)
        urls = self._extract_urls(base_extraction.actual_request)
        file_paths = self._extract_file_paths(base_extraction.actual_request)

        # Update the extraction with attachment info
        return ExtractedPrompt(
            actual_request=base_extraction.actual_request,
            selected_context=base_extraction.selected_context,
            code_context=base_extraction.code_context,
            attachments=attachments,
            urls=urls,
            file_paths=file_paths,
            has_context=(
                base_extraction.has_context or
                len(attachments) > 0 or
                len(urls) > 0 or
                len(file_paths) > 0
            ),
            raw_message_length=base_extraction.raw_message_length,
            extracted_length=base_extraction.extracted_length
        )

    def get_classification_dict(self, extracted: ExtractedPrompt) -> dict:
        """
        Get a clean dict for classification with only relevant context.

        Returns:
            Dict with:
            - user_prompt: The actual user request (cleaned of boilerplate)
            - selected_context: IDE selection metadata (e.g., "The user selected lines 23-226 from file.py")
            - code_context: Unified classification (file type OR pasted content type)
            - urls: URLs mentioned in the user's prompt
            - file_paths: File paths mentioned in the user's prompt
            - attachments: Attached files/images/documents
        """
        return {
            "user_prompt": extracted.actual_request,
            "selected_context": extracted.selected_context,
            "code_context": extracted.code_context,
            "urls": extracted.urls,
            "file_paths": extracted.file_paths,
            "attachments": [
                {
                    "type": att.type,
                    "media_type": att.media_type,
                    "name": att.name
                }
                for att in extracted.attachments
            ] if extracted.attachments else []
        }

    def get_full_context(self, extracted: ExtractedPrompt) -> str:
        """
        Get full context for classification.

        Combines actual request with all available context:
        - IDE context (opened file, selected lines)
        - Code context (file type or pasted content type)
        - Attachments (images, PDFs, documents)
        - URLs referenced
        - File paths mentioned

        This gives the classifier complete context to understand requests like:
        - "fix this" → knows which file and lines
        - "explain this PDF" → knows PDF is attached
        - "summarize this image" → knows image is attached
        - "download from https://api.example.com" → knows it's an API task
        - "read /path/to/config.json" → knows file path is mentioned

        Args:
            extracted: ExtractedPrompt result

        Returns:
            Full prompt context for classification
        """
        parts = []

        # 1. Add IDE selection context (file/lines metadata)
        if extracted.selected_context:
            parts.append(f"[IDE Context]\n{extracted.selected_context}")

        # 2. Add code context classification
        if extracted.code_context:
            parts.append(f"[Code Context]\n{extracted.code_context}")

        # 3. Add attachment context (images, PDFs, documents)
        if extracted.attachments:
            attachment_info = [
                f"- {att.type}: {att.name} ({att.media_type})" if att.name
                else f"- {att.type} ({att.media_type})"
                for att in extracted.attachments
            ]
            parts.append(f"[Attachments]\n" + "\n".join(attachment_info))

        # 4. Add URLs if any
        if extracted.urls:
            parts.append(f"[URLs Referenced]\n" + "\n".join(f"- {url}" for url in extracted.urls))

        # 5. Add file paths if any
        if extracted.file_paths:
            parts.append(f"[File Paths Mentioned]\n" + "\n".join(f"- {path}" for path in extracted.file_paths))

        # 6. Add actual user request
        parts.append(f"[User Request]\n{extracted.actual_request}")

        return "\n\n".join(parts)
