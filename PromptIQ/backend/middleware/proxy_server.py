"""
Middleware proxy server that intercepts LLM calls, classifies them,
and routes to Trend Micro AI endpoint.

This server mimics the Anthropic API and can be set as the base URL
in Claude Code settings.json to intercept all LLM requests.
"""
from __future__ import annotations
import json
import os
import re
import time
import uuid

import httpx
import logging
from typing import Any, AsyncGenerator, Optional, List, Dict, Union
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from backend.analytics.cost_tracker import CostTracker
from backend.analytics.cost_router import router as costs_router, set_tracker
from backend.analytics.session_builder import SessionBuilder
from backend.feedback.feedback_tracker import FeedbackTracker
from backend.feedback.feedback_router import router as feedback_router, set_tracker as set_feedback_tracker
from backend.intelligence.intelligence_layer import IntelligenceLayer
from backend.intelligence.prompt_extractor import PromptExtractor, ExtractedPrompt
from backend.routing.config import ModelProvider, get_model_config
from backend.routing.model_costs import get_cost_for_tokens
from backend.config import get_settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="PromptIQ Middleware Proxy",
    description="Intelligent LLM request routing middleware for Claude Code",
    version="1.0.0"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize
settings = get_settings()
TREND_MICRO_ENDPOINT = settings.trend_micro_endpoint
TREND_MICRO_URL = f"{TREND_MICRO_ENDPOINT}/v1/messages"

cost_tracker = CostTracker()
set_tracker(cost_tracker)
feedback_tracker = FeedbackTracker()
set_feedback_tracker(feedback_tracker)
intelligence_layer = IntelligenceLayer()


class LLMProxyRouter:
    """Routes LLM requests through intelligence layer to Trend Micro."""

    # Constants for content filtering
    IDE_KEYWORDS = ['selected', 'opened the file', 'cursor at', 'viewing']
    BOILERPLATE_KEYWORDS = [
        'SessionStart:',
        'ECC:SUMMARY',
        'superpowers',
        'The following skills are available',
        'You are Claude Code',
        'Available Agents'
    ]
    FILTER_MESSAGES = ['[Request interrupted by user]']
    METADATA_VALUE_MAX_LENGTH = 256
    METADATA_ALIASES = {
        "user_id": ("user_id", "userId", "userID", "userid"),
        "session_id": ("session_id", "sessionId", "sessionID", "sessionid"),
        "prompt_id": ("prompt_id", "promptId", "promptID", "promptid"),
        "request_id": ("request_id", "requestId", "requestID", "requestid"),
        "conversation_id": ("conversation_id", "conversationId", "conversationID", "conversationid"),
        "trace_id": ("trace_id", "traceId", "traceID", "traceid"),
    }

    def __init__(self, cost_tracker: CostTracker | None = None):
        self.intelligence = intelligence_layer
        self.prompt_extractor = PromptExtractor()
        self.client = httpx.AsyncClient(timeout=300.0)
        self.token = settings.promptiq_token
        self.headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json", "Accept": "application/json"} if self.token else {"Content-Type": "application/json", "Accept": "application/json"}
        self.cost_tracker = cost_tracker

    async def __aenter__(self):
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup resources."""
        await self.client.aclose()
    
    async def route_request(
        self,
        messages: List[Dict[str, Any]],
        original_model: Optional[str] = None,
        stream: bool = False,
        **kwargs
    ) -> Union[Dict[str, Any], AsyncGenerator[str, None]]:
        """
        Route LLM request through intelligence layer.

        Args:
            messages: Conversation messages
            original_model: Original model requested by Claude Code
            stream: Whether to stream the response
            **kwargs: Additional parameters

        Returns:
            LLM response (streamed or complete)

        Raises:
            HTTPException: If classification fails or request is invalid
        """
        try:
            # Start timer: extraction + classification latency
            _t_start = time.monotonic()

            # Extract and validate user prompt
            extracted_data = self._extract_user_prompt(messages)

            # Validate extraction result
            if not extracted_data.get("user_prompt"):
                logger.warning("Empty user prompt extracted from messages")
                raise HTTPException(
                    status_code=400,
                    detail="No valid user prompt found in request"
                )

            # Capture optional explicit identifiers from request body.
            explicit_user_id = kwargs.get("user_id")
            explicit_session_id = kwargs.get("session_id")
            start_time = time.time()

            logger.info(
                "Extracted user prompt",
                extra={
                    "has_selected_context": bool(extracted_data.get("selected_context")),
                    "has_code_context": bool(extracted_data.get("code_context")),
                    "has_urls": bool(extracted_data.get("urls")),
                    "has_attachments": bool(extracted_data.get("attachments")),
                    "prompt_length": len(extracted_data.get("user_prompt", ""))
                }
            )

            # Build classification input using ExtractedPrompt structure
            # Convert dict back to ExtractedPrompt for get_full_context()
            from backend.intelligence.prompt_extractor import AttachmentInfo

            extracted_prompt = ExtractedPrompt(
                actual_request=extracted_data.get("user_prompt", ""),
                selected_context=extracted_data.get("selected_context"),
                code_context=extracted_data.get("code_context"),
                urls=extracted_data.get("urls", []),
                file_paths=extracted_data.get("file_paths", []),
                attachments=[
                    AttachmentInfo(**att) for att in extracted_data.get("attachments", [])
                ] if extracted_data.get("attachments") else []
            )

            # Use get_full_context() to build proper classification input
            classification_input = self.prompt_extractor.get_full_context(extracted_prompt)

            logger.info(f"Classification input: {classification_input}...")

            # Classify using intelligence layer
            classification = await self.intelligence.classify(classification_input)
            extraction_classification_latency_ms = (time.monotonic() - _t_start) * 1000

            logger.info(
                "Classification complete",
                extra={
                    "tier": classification.tier.value,
                    "confidence": classification.confidence,
                    "method": classification.method
                }
            )

            # Get model config for the classified tier
            model_config = get_model_config(
                classification.tier,
                ModelProvider.ANTHROPIC
            )

            logger.info(f"Selected model: {model_config['name']} for tier {classification.tier.value}")

            request_metadata = self._extract_request_metadata(messages=messages, kwargs=kwargs)

            # Resolve canonical identifiers for DB/session tracking.
            resolved_user_id = request_metadata.get("user_id") or explicit_user_id
            resolved_session_id = (
                request_metadata.get("session_id")
                or explicit_session_id
                or str(uuid.uuid4())
            )

            # Don't forward local tracking identifiers upstream.
            kwargs.pop("user_id", None)
            kwargs.pop("session_id", None)

            # Build request payload for Trend Micro
            payload = {
                "model": model_config["name"],
                "messages": messages,
                "max_tokens": kwargs.get("max_tokens", model_config["max_tokens"]),
                "stream": stream,
                **kwargs
            }

            if "tools" in payload:
                payload["tools"] = self._sanitize_tools_for_trend(payload["tools"])

            # Add metadata about classification
            payload["metadata"] = {
                "classified_tier": classification.tier.value,
                "confidence": classification.confidence,
                "reasoning": classification.reasoning,
                "method": classification.method,
                "original_model": original_model,
                "has_context": extracted_prompt.has_context,
            }

            session_builder = SessionBuilder(
                session_id=resolved_session_id,
                user_id=resolved_user_id,
                prompt=extracted_data.get("user_prompt", ""),
                user_selected_model=original_model,
                promptiq_classifier=classification.classifier_model,
                classifier_confidence=classification.confidence if classification.method == "ai" else None,
                cost_for_promptiq_classifier=classification.classification_cost if classification.method == "ai" else None,
                trend_ai_model=model_config["name"],
                start_time=start_time,
            )

            context = {
                "original_model": original_model,
                "model": model_config["name"],
                "tier": classification.tier.value,
                "provider": "anthropic",
                "classification_method": classification.method,
                "confidence": classification.confidence,
                "user_prompt": classification_input,
                "prompt_length": len(extracted_data.get("user_prompt", "")),
                "user_id": resolved_user_id,
                "session_id": resolved_session_id,
                "latency_ms": extraction_classification_latency_ms,
                "session_builder": session_builder,
            }

            logger.info(f"context: {context}")
            # Route to Trend Micro endpoint
            if stream:
                return self._stream_response(payload, context)
            else:
                return await self._complete_response(payload, context)

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error in route_request: {str(e)}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Internal routing error: {str(e)}"
            )

    def _extract_user_prompt(self, messages: List[Dict[str, Any]]) -> dict:
        """
        Extract the actual user request from Claude Code messages.

        Claude Code messages contain extensive system context (CLAUDE.md,
        system-reminder, skills, git status, etc.) and may include attachments
        (images, PDFs, documents), URLs, and file paths.

        This method extracts ONLY relevant context:
        - user_prompt: The actual user request (cleaned of system context)
        - selected_context: IDE selection metadata (e.g., "The user selected lines 23-226 from file.py")
        - code_context: Unified classification (file type or pasted content type)
        - urls: URLs mentioned in the user's prompt
        - file_paths: File paths mentioned in the user's prompt
        - attachments: Attached files/images/documents

        Returns:
            Dict with structured classification context
        """
        # Find the most recent user message that has real prompt content.
        for message in reversed(messages):
            if message.get("role") != "user":
                continue

            result_dict, has_prompt = self._extract_prompt_from_message(message)
            if has_prompt:
                result_dict["message_role"] = "user"
                return result_dict

        return {
            "user_prompt": "",
            "selected_context": None,
            "code_context": None,
            "urls": [],
            "file_paths": [],
            "attachments": [],
            "message_role": None
        }

    def _extract_prompt_from_message(self, message: Dict[str, Any]) -> tuple[Dict[str, Any], bool]:
        """Extract prompt data from one message and report whether it has user prompt text."""
        content = message.get("content", "")

        if isinstance(content, list):
            combined_text, attachments = self._filter_and_combine_blocks(content)
            extracted = self.prompt_extractor.extract(combined_text)
            result_dict = self.prompt_extractor.get_classification_dict(extracted)
            result_dict["attachments"] = attachments
            has_prompt = bool(result_dict.get("user_prompt", "").strip())
            return result_dict, has_prompt

        if isinstance(content, str):
            extracted = self.prompt_extractor.extract(content)
            result_dict = self.prompt_extractor.get_classification_dict(extracted)
            has_prompt = bool(result_dict.get("user_prompt", "").strip())
            return result_dict, has_prompt

        return {
            "user_prompt": "",
            "selected_context": None,
            "code_context": None,
            "urls": [],
            "file_paths": [],
            "attachments": [],
            "message_role": None
        }, False

    def _filter_and_combine_blocks(self, content_blocks: List[Dict[str, Any]]) -> tuple[str, List[Dict[str, Any]]]:
        """
        Filter out unnecessary Claude Code system messages and combine relevant blocks.

        Keeps:
        - System-reminder blocks with IDE context (selected code, opened files)
        - User's actual prompt blocks
        - Attachments metadata

        Filters out:
        - Early system-reminder blocks (SessionStart, ECC summary, superpowers, etc.)
        - claudeMd, currentDate, gitStatus (handled by prompt_extractor)

        Args:
            content_blocks: List of content blocks from Claude API message

        Returns:
            Tuple of (combined_text, attachments_list)
        """
        relevant_text_blocks = []
        attachments = []

        for block in content_blocks:
            block_type = block.get("type", "")

            if block_type == "text":
                text = block.get("text", "")

                # Skip empty blocks
                if not text.strip():
                    continue

                # Check if this is a filter message
                if text.strip() in self.FILTER_MESSAGES:
                    continue

                # Check if this is a system-reminder block
                if '<system-reminder>' in text:
                    if self._should_keep_system_reminder(text):
                        relevant_text_blocks.append(text)
                else:
                    # Not a system-reminder, likely user's actual prompt
                    relevant_text_blocks.append(text)

            elif block_type == "image":
                attachments.append(self._extract_image_metadata(block))

            elif block_type == "document":
                attachments.append(self._extract_document_metadata(block))

        # Combine all relevant text blocks
        combined_text = "\n\n".join(relevant_text_blocks)

        logger.debug(
            f"Filtered {len(content_blocks)} blocks to {len(relevant_text_blocks)} text blocks "
            f"and {len(attachments)} attachments"
        )

        return combined_text, attachments

    def _should_keep_system_reminder(self, text: str) -> bool:
        """
        Determine if a system-reminder block should be kept.

        Args:
            text: System-reminder text content

        Returns:
            True if block should be kept, False otherwise
        """
        # Keep if it contains IDE context
        has_ide_context = any(keyword in text for keyword in self.IDE_KEYWORDS)
        is_boilerplate = any(keyword in text for keyword in self.BOILERPLATE_KEYWORDS)

        if has_ide_context and not is_boilerplate:
            return True

        # Skip boilerplate system-reminders
        if is_boilerplate:
            return False

        # Keep other system-reminders that might be relevant (if short)
        return len(text) < 500

    @staticmethod
    def _extract_image_metadata(block: Dict[str, Any]) -> Dict[str, Any]:
        """Extract metadata from image block."""
        source = block.get("source", {})
        return {
            "type": "image",
            "media_type": source.get("media_type"),
            "name": None
        }

    @staticmethod
    def _extract_document_metadata(block: Dict[str, Any]) -> Dict[str, Any]:
        """Extract metadata from document block."""
        source = block.get("source", {})
        return {
            "type": "document",
            "media_type": source.get("media_type", "application/pdf"),
            "name": block.get("title")
        }

    def _finalize_session(
        self,
        context: dict,
        cost: float,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> None:
        """Write one session row if a SessionBuilder is present in context."""
        if self.cost_tracker is None:
            return
        builder = context.get("session_builder")
        if builder is not None:
            builder.cost_for_trend_ai_model = cost
            builder.total_input_tokens = input_tokens
            builder.total_output_tokens = output_tokens
            builder.finalize(self.cost_tracker)

    def _resolve_response_cost(
        self,
        response_headers: Dict[str, Any],
        model: Optional[str],
        input_tokens: Optional[int],
        output_tokens: Optional[int],
    ) -> float:
        """Resolve cost from response headers with token-based fallback."""
        for header_name in ("x-litellm-response-cost-original", "x-litellm-response-cost"):
            raw_header_cost = response_headers.get(header_name)
            logger.info(f"Checking response header for cost: {header_name}={raw_header_cost}")
            if raw_header_cost in (None, "0.0"):
                continue
            try:
                return float(raw_header_cost)
            except (TypeError, ValueError):
                logger.warning(
                    "Invalid response cost header value",
                    extra={"header": header_name, "value": raw_header_cost},
                )

        if model and (input_tokens is not None or output_tokens is not None):
            safe_input_tokens = input_tokens if input_tokens is not None else 0
            safe_output_tokens = output_tokens if output_tokens is not None else 0
            try:
                calculated_cost = get_cost_for_tokens(model, safe_input_tokens, safe_output_tokens)
            except ValueError:
                calculated_cost = None
            if calculated_cost is not None:
                return calculated_cost

        return 0.0

    @staticmethod
    def _sanitize_tools_for_trend(payload_tools: Any) -> Any:
        """Remove unsupported tool fields before sending requests upstream."""
        if not isinstance(payload_tools, list):
            return payload_tools

        sanitized_tools = []
        for tool in payload_tools:
            if not isinstance(tool, dict):
                sanitized_tools.append(tool)
                continue

            tool_copy = dict(tool)
            custom_cfg = tool_copy.get("custom")
            if isinstance(custom_cfg, dict):
                custom_copy = dict(custom_cfg)
                custom_copy.pop("defer_loading", None)
                tool_copy["custom"] = custom_copy

            sanitized_tools.append(tool_copy)

        return sanitized_tools

    def _extract_request_metadata(self, messages: List[Dict[str, Any]], kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """Extract user/session/prompt identifiers from request kwargs and prompt text."""
        metadata: Dict[str, Any] = {}
        incoming_metadata = kwargs.get("metadata") if isinstance(kwargs.get("metadata"), dict) else {}

        # Prefer explicit fields from kwargs and incoming metadata.
        for canonical_key, aliases in self.METADATA_ALIASES.items():
            value = self._get_first_non_empty_value(kwargs, aliases)
            if value is None:
                value = self._get_first_non_empty_value(incoming_metadata, aliases)
            if value is not None:
                metadata[canonical_key] = value

        # Fallback: parse metadata-like key/value patterns from prompt text blocks.
        key_pattern = r"(?:user[_\-\s]?id|session[_\-\s]?id|prompt[_\-\s]?id|request[_\-\s]?id|conversation[_\-\s]?id|trace[_\-\s]?id)"
        text_metadata_pattern = re.compile(
            rf"(?i)\b(?P<key>{key_pattern})\b\s*[:=]\s*[\"']?(?P<value>[A-Za-z0-9._:/\-]+)"
        )

        for text_block in self._iter_message_text(messages):
            for match in text_metadata_pattern.finditer(text_block):
                canonical_key = self._canonicalize_metadata_key(match.group("key"))
                if canonical_key and canonical_key not in metadata:
                    value = match.group("value")
                    if len(value) <= self.METADATA_VALUE_MAX_LENGTH:
                        metadata[canonical_key] = value

        # Session fallback from conversation id when session id is not provided.
        if "session_id" not in metadata and "conversation_id" in metadata:
            metadata["session_id"] = metadata["conversation_id"]

        # Claude may embed session in user_id like:
        # user_<hash>_account__session_<uuid>
        if "user_id" in metadata:
            composite_match = re.match(
                r"^(?P<user>.+?)__session_(?P<session>[A-Za-z0-9\-]+)$",
                metadata["user_id"],
            )
            if composite_match:
                if "session_id" not in metadata:
                    metadata["session_id"] = composite_match.group("session")
                metadata["user_id"] = self._normalize_user_id(composite_match.group("user"))
            else:
                metadata["user_id"] = self._normalize_user_id(metadata["user_id"])

        return metadata

    @staticmethod
    def _normalize_user_id(user_id: str) -> str:
        """Extract the hash segment from Claude composite user identifiers."""
        value = user_id.strip()
        # Example: user_<64 hex>_account -> <64 hex>
        match = re.search(r"[a-f0-9]{16,128}", value, flags=re.IGNORECASE)
        return match.group(0) if match else value

    @staticmethod
    def _get_first_non_empty_value(source: Dict[str, Any], keys: tuple[str, ...]) -> Optional[str]:
        """Return the first non-empty value found in source for the provided keys."""
        for key in keys:
            raw_value = source.get(key)
            if raw_value is None:
                continue
            value = str(raw_value).strip()
            if value and len(value) <= LLMProxyRouter.METADATA_VALUE_MAX_LENGTH:
                return value
        return None

    @staticmethod
    def _canonicalize_metadata_key(raw_key: str) -> Optional[str]:
        """Normalize metadata keys extracted from prompt text to canonical names."""
        normalized = re.sub(r"[^a-z0-9]", "", raw_key.lower())
        normalized_map = {
            "userid": "user_id",
            "sessionid": "session_id",
            "promptid": "prompt_id",
            "requestid": "request_id",
            "conversationid": "conversation_id",
            "traceid": "trace_id",
        }
        return normalized_map.get(normalized)

    @staticmethod
    def _iter_message_text(messages: List[Dict[str, Any]]) -> List[str]:
        """Collect text content from all message blocks for metadata extraction."""
        text_blocks: List[str] = []
        for message in messages:
            content = message.get("content")
            if isinstance(content, str):
                if content.strip():
                    text_blocks.append(content)
                continue

            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text":
                        text = block.get("text", "")
                        if isinstance(text, str) and text.strip():
                            text_blocks.append(text)
        return text_blocks

    async def _complete_response(
        self,
        payload: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Send non-streaming request to Trend Micro.

        Args:
            payload: Request payload including model, messages, and metadata

        Returns:
            Complete LLM response in Anthropic format

        Raises:
            HTTPException: If Trend Micro API request fails
        """
        try:
            logger.debug(f"Sending non-streaming request to {TREND_MICRO_ENDPOINT}")

            response = await self.client.post(
                TREND_MICRO_URL,
                json=payload,
                headers=self.headers,
                timeout=300.0
            )

            if response.status_code != 200:
                error_detail = response.text
                logger.error(
                    f"Trend Micro API error: {response.status_code}",
                    extra={"detail": error_detail}
                )
                raise HTTPException(
                    status_code=response.status_code,
                    detail=f"Trend Micro API error: {error_detail}"
                )

            try:
                result = response.json()
            except json.JSONDecodeError:
                raise HTTPException(
                    status_code=502,
                    detail=f"Invalid JSON response from Trend Micro API: {response.text}"
                )

            logger.info("Successfully received complete response from Trend Micro")

            if self.cost_tracker is not None:
                usage = result.get("usage", {})
                response_model = result.get("model") or payload.get("model") or (context or {}).get("model")
                cost = self._resolve_response_cost(
                    response_headers=response.headers,
                    model=response_model,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                )
                RECORD_KEYS = {"model", "tier", "provider", "classification_method", "confidence", "prompt_length"}; safe_context = {k: v for k, v in (context or {}).items() if k in RECORD_KEYS}
                self.cost_tracker.record(
                    record_type="user_request",
                    cost=cost,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    **safe_context,
                )
                self._finalize_session(context, cost, usage.get("input_tokens"), usage.get("output_tokens"))

            return result

        except httpx.TimeoutException as e:
            logger.error(f"Timeout calling Trend Micro API: {str(e)}")
            raise HTTPException(
                status_code=504,
                detail="Trend Micro API request timed out"
            )
        except httpx.RequestError as e:
            logger.error(f"Request error calling Trend Micro API: {str(e)}")
            raise HTTPException(
                status_code=502,
                detail=f"Failed to connect to Trend Micro API: {str(e)}"
            )

    async def _stream_response(
        self,
        payload: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[str, None]:
        """
        Stream response from Trend Micro using Server-Sent Events (SSE).

        Implements Anthropic's Messages API streaming format:
        - message_start event
        - content_block_start event
        - content_block_delta events (streaming text)
        - content_block_stop event
        - message_delta event (usage info)
        - message_stop event

        Args:
            payload: Request payload including model, messages, and metadata

        Yields:
            SSE-formatted chunks in Anthropic format

        Raises:
            HTTPException: If Trend Micro API streaming fails
        """
        cost = 0.0
        input_tokens = None
        output_tokens = None

        try:
            logger.debug(f"Starting streaming request to {TREND_MICRO_ENDPOINT}")

            async with self.client.stream(
                "POST",
                TREND_MICRO_URL,
                json=payload,
                headers=self.headers,
                timeout=300.0
            ) as response:
                if response.status_code != 200:
                    error_detail = await response.aread()
                    logger.error(
                        f"Trend Micro streaming API error: {response.status_code}",
                        extra={"detail": error_detail.decode()}
                    )
                    error_data = {
                        "status": response.status_code,
                        "error": error_detail.decode()
                    }
                    yield f"event: error\\ndata: {json.dumps(error_data)}\\n\\n"
                    return

                logger.info("Successfully connected to Trend Micro streaming API")
                buffer = ""

                # Stream chunks, buffer for complete SSE events
                async for chunk in response.aiter_text():
                    if chunk:
                        yield chunk
                        buffer += chunk
                        # SSE events are separated by double newlines
                        while "\n\n" in buffer:
                            event, buffer = buffer.split("\n\n", 1)
                            for line in event.splitlines():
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
                    response_model = payload.get("model") or (context or {}).get("model")
                    cost = self._resolve_response_cost(
                        response_headers=response.headers,
                        model=response_model,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                    )
                    RECORD_KEYS = {"model", "tier", "provider", "classification_method", "confidence", "prompt_length"}; safe_context = {k: v for k, v in (context or {}).items() if k in RECORD_KEYS}
                    self.cost_tracker.record(
                        record_type="user_request",
                        cost=cost,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        **safe_context,
                    )
                    self._finalize_session(context, cost, input_tokens, output_tokens)

        except httpx.TimeoutException as e:
            logger.error(f"Timeout in Trend Micro streaming: {str(e)}")
            if self.cost_tracker is not None:
                RECORD_KEYS = {"model", "tier", "provider", "classification_method", "confidence", "prompt_length"}; safe_context = {k: v for k, v in (context or {}).items() if k in RECORD_KEYS}
                self.cost_tracker.record(
                    record_type="user_request",
                    cost=cost,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    **safe_context,
                )
                self._finalize_session(context, cost, input_tokens, output_tokens)
            yield f'event: error\ndata: {{"error": "Trend Micro API timeout"}}\n\n'
        except httpx.RequestError as e:
            logger.error(f"Request error in Trend Micro streaming: {str(e)}")
            if self.cost_tracker is not None:
                RECORD_KEYS = {"model", "tier", "provider", "classification_method", "confidence", "prompt_length"}; safe_context = {k: v for k, v in (context or {}).items() if k in RECORD_KEYS}
                self.cost_tracker.record(
                    record_type="user_request",
                    cost=cost,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    **safe_context,
                )
                self._finalize_session(context, cost, input_tokens, output_tokens)
            yield f'event: error\ndata: {{"error": "Failed to connect to Trend Micro API"}}\n\n'


# Initialize router
router = LLMProxyRouter(cost_tracker=cost_tracker)
app.include_router(costs_router)
app.include_router(feedback_router)


@app.post("/v1/messages")
async def create_message(request: Request):
    """
    Anthropic Messages API compatible endpoint.
    This endpoint intercepts Claude Code LLM requests, classifies them
    using the intelligence layer, and routes to Trend Micro AI endpoint.

    Claude Code Configuration:
    In ~/.claude/settings.json, set:
    {
      "api": {
        "baseUrl": "http://localhost:8000"
      }
    }
    """
    try:
        body = await request.json()
        messages = body.get("messages", [])
        model = body.get("model", "claude-sonnet-4")
        stream = body.get("stream", False)

        # Extract other parameters
        kwargs = {
            k: v for k, v in body.items()
            if k not in ["messages", "model", "stream"]
        }

        logger.info(
            "Received request",
            extra={
                "model": model,
                "stream": stream,
                "message_count": len(messages),
                "has_additional_params": bool(kwargs)
            }
        )
        logger.debug(f"Request messages: {messages}")

        # Route through intelligence layer
        result = await router.route_request(
            messages=messages,
            original_model=model,
            stream=stream,
            **kwargs
        )

        if stream:
            return StreamingResponse(
                result,
                media_type="text/event-stream"
            )
        else:
            return result

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "PromptIQ Middleware Proxy",
        "endpoint": TREND_MICRO_ENDPOINT
    }


@app.get("/stats")
async def get_stats():
    """Get classification statistics."""
    # This could be extended to track classification metrics
    return {
        "intelligence_layer": "active",
        "classifier": "rule-based",
        "confidence_threshold": intelligence_layer.confidence_threshold
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
