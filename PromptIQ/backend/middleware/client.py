"""
Python client for PromptIQ middleware.
Use this to programmatically send requests through the intelligence layer.
"""
from __future__ import annotations
import os

import httpx
from typing import Any, AsyncIterator, Union
from backend.config import get_settings

settings = get_settings()  # Ensure settings are loaded and token is available

class PromptIQClient:
    """Client for interacting with PromptIQ middleware proxy."""

    def __init__(self, base_url: str = "http://localhost:8000"):
        """
        Initialize PromptIQ client.

        Args:
            base_url: Base URL of the PromptIQ proxy server
        """
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(timeout=300.0)
        self.token = settings.promptiq_token
        # if self.token:
        #     self.client.headers["Authorization"] = f"Bearer {self.token}"

    async def create_message(
        self,
        messages: list[dict[str, Any]],
        model: str = "claude-sonnet-4",
        max_tokens: int = 1024,
        stream: bool = False,
        **kwargs
    ) -> Union[dict[str, Any], AsyncIterator[str]]:
        """
        Send a message through PromptIQ intelligence layer.

        Args:
            messages: Conversation messages
            model: Model to request (will be overridden by classification)
            max_tokens: Maximum tokens to generate
            stream: Whether to stream the response
            **kwargs: Additional parameters

        Returns:
            Response from LLM with classification metadata
        """
        payload = {
            "messages": messages,
            "model": model,
            "max_tokens": max_tokens,
            "stream": stream,
            **kwargs
        }
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"} if self.token else {"Content-Type": "application/json"}

        if stream:
            return self._stream_message(payload)
        else:
            response = await self.client.post(
                f"{self.base_url}/v1/messages",
                json=payload,
                headers=headers
            )
            response.raise_for_status()
            return response.json()

    async def _stream_message(self, payload: dict[str, Any]) -> AsyncIterator[str]:
        """Stream message response."""
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"} if self.token else {"Content-Type": "application/json"}
        async with self.client.stream(
            "POST",
            f"{self.base_url}/v1/messages",
            json=payload,
            headers=headers
        ) as response:
            response.raise_for_status()
            async for chunk in response.aiter_text():
                yield chunk

    async def health(self) -> dict[str, Any]:
        """Check proxy health."""
        response = await self.client.get(f"{self.base_url}/health")
        response.raise_for_status()
        return response.json()

    async def stats(self) -> dict[str, Any]:
        """Get classification statistics."""
        response = await self.client.get(f"{self.base_url}/stats")
        response.raise_for_status()
        return response.json()

    async def close(self):
        """Close the client connection."""
        await self.client.aclose()

    async def __aenter__(self):
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()


# Convenience function for simple use cases
async def classify_and_route(
    prompt: str,
    base_url: str = "http://localhost:8000"
) -> dict[str, Any]:
    """
    Simple helper to classify and route a single prompt.

    Args:
        prompt: User prompt
        base_url: PromptIQ proxy URL

    Returns:
        Response with classification metadata

    Example:
        >>> result = await classify_and_route("Debug this authentication error")
        >>> print(result["promptiq_metadata"]["classified_tier"])
        'premium'
    """
    async with PromptIQClient(base_url) as client:
        return await client.create_message(
            messages=[{"role": "user", "content": prompt}]
        )
