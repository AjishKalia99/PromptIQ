#!/usr/bin/env python
"""
Basic usage examples for PromptIQ middleware.
"""

import asyncio
from backend.middleware.client import PromptIQClient, classify_and_route


async def example_simple_prompt():
    """Example: Single simple prompt."""
    print("Example 1: Simple prompt classification")
    print("=" * 60)

    result = await classify_and_route("What is Python?")

    print(f"Response: {result.get('content', 'N/A')}")
    print(f"\nClassification:")
    metadata = result.get("promptiq_metadata", {})
    print(f"  Tier: {metadata.get('classified_tier')}")
    print(f"  Model: {metadata.get('selected_model')}")
    print(f"  Confidence: {metadata.get('confidence')}")
    print(f"  Reasoning: {metadata.get('reasoning')}")
    print()


async def example_complex_prompt():
    """Example: Complex debugging prompt."""
    print("Example 2: Complex debugging prompt")
    print("=" * 60)

    async with PromptIQClient() as client:
        result = await client.create_message(
            messages=[{
                "role": "user",
                "content": "Debug and optimize this distributed system architecture"
            }],
            max_tokens=2048
        )

        print(f"Response: {result.get('content', 'N/A')}")
        print(f"\nClassification:")
        metadata = result.get("promptiq_metadata", {})
        print(f"  Tier: {metadata.get('classified_tier')}")
        print(f"  Model: {metadata.get('selected_model')}")
        print(f"  Confidence: {metadata.get('confidence')}")
        print(f"  Reasoning: {metadata.get('reasoning')}")
        print()


async def example_conversation():
    """Example: Multi-turn conversation."""
    print("Example 3: Multi-turn conversation")
    print("=" * 60)

    async with PromptIQClient() as client:
        # First message
        messages = [
            {"role": "user", "content": "Explain React hooks"}
        ]

        result1 = await client.create_message(messages=messages, max_tokens=500)
        metadata1 = result1.get("promptiq_metadata", {})

        print(f"Turn 1 - Classified as: {metadata1.get('classified_tier')}")

        # Add assistant response and follow-up
        messages.append({
            "role": "assistant",
            "content": result1.get("content", [{}])[0].get("text", "")
        })
        messages.append({
            "role": "user",
            "content": "Now debug this useState error in my component"
        })

        result2 = await client.create_message(messages=messages, max_tokens=500)
        metadata2 = result2.get("promptiq_metadata", {})

        print(f"Turn 2 - Classified as: {metadata2.get('classified_tier')}")
        print(f"\nNote: Classification based on latest user message")
        print()


async def example_streaming():
    """Example: Streaming response."""
    print("Example 4: Streaming response")
    print("=" * 60)

    async with PromptIQClient() as client:
        stream = await client.create_message(
            messages=[{
                "role": "user",
                "content": "Write a Python function to calculate Fibonacci numbers"
            }],
            stream=True
        )

        print("Streaming response:")
        async for chunk in stream:
            print(chunk, end="", flush=True)

        print("\n")


async def example_health_check():
    """Example: Health and stats check."""
    print("Example 5: Health and stats")
    print("=" * 60)

    async with PromptIQClient() as client:
        health = await client.health()
        stats = await client.stats()

        print(f"Health: {health}")
        print(f"Stats: {stats}")
        print()


async def main():
    """Run all examples."""
    print("\n🎯 PromptIQ Middleware Usage Examples\n")

    examples = [
        example_simple_prompt,
        example_complex_prompt,
        example_conversation,
        # example_streaming,  # Uncomment if streaming is implemented
        example_health_check,
    ]

    for example in examples:
        try:
            await example()
        except Exception as e:
            print(f"❌ Error in {example.__name__}: {e}\n")

    print("✨ Examples complete!\n")


if __name__ == "__main__":
    # Note: Make sure the proxy server is running first!
    # Run: python run_proxy.py
    asyncio.run(main())
