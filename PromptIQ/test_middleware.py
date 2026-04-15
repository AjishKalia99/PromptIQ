#!/usr/bin/env python
"""
Test script for the PromptIQ middleware.
"""

import asyncio
import httpx


async def test_classification():
    """Test the intelligence layer classification."""
    from backend.intelligence.intelligence_layer import IntelligenceLayer

    intelligence = IntelligenceLayer()

    test_prompts = [
        # === BUDGET: simple lookups, conversions, extractions ===
        ("What is Python?", "budget"),
        ("List the top 5 programming languages", "budget"),
        ("Summarize this paragraph in one sentence", "budget"),
        ("Translate this JSON to YAML", "budget"),
        ("Extract the email addresses from this text", "budget"),
        ("Is Python interpreted? Yes or no", "budget"),

        # === MID: explanations, implementations, comparisons ===
        ("Explain how async/await works", "mid"),
        ("How does garbage collection work in Java?", "mid"),
        ("Compare SQL and NoSQL databases", "mid"),
        ("Implement a binary search tree in Python", "mid"),
        ("Write code for a bubble sort algorithm", "mid"),
        ("Best practices for error handling in Python", "mid"),

        # === PREMIUM: debugging, architecture, optimization, deep analysis ===
        ("Debug this memory leak in my application", "premium"),
        ("Analyze the architecture of this microservices system", "premium"),
        ("Optimize this database query for better performance", "premium"),
        ("Refactor this legacy code to use modern practices", "premium"),
        ("Code review this pull request for security issues", "premium"),
        ("Deep dive into JavaScript's event loop", "premium"),

        # === EDGE CASES ===

        # Keyword conflicts - higher tier should win
        ("Debug and summarize this error", "premium"),  # premium vs budget
        ("Analyze why this basic function fails", "premium"),  # premium vs budget
        ("Explain what is a variable", "mid"),  # mid vs budget

        # Code detection patterns
        ("```python\ndef foo(): pass\n``` What does this do?", "mid"),  # fenced block
        ("Check this: `const x = await fetch()`", "mid"),  # inline code
        ("class MyClass:\n    pass", "mid"),  # class keyword
        ("from collections import defaultdict", "mid"),  # import statement

        # Multiple questions (3+ question marks boost premium)
        ("What is wrong? Why failing? How to fix? What caused this?", "premium"),
        ("Is this correct? Does it work?", "budget"),  # only 2 questions

        # Stacking keywords same tier (higher confidence)
        ("Debug, analyze, and optimize this algorithm", "premium"),  # 4 premium keywords
        ("Explain how to implement with best practices", "mid"),  # 3 mid keywords

        # No keywords - relies on base scores (mid has 0.3 base)
        ("Help me with my code", "mid"),
        ("I have a problem", "mid"),

        # Very short prompts (length < 5000 boosts budget)
        ("Hi", "budget"),
        ("Fix this", "mid"),  # implies context + corrective action

        # Case insensitivity check
        ("DEBUG THIS ERROR", "premium"),
        ("SUMMARIZE the document", "budget"),

        # Keyword as substring (should still match)
        ("I'm refactoring the codebase", "premium"),
        ("Implementing a new feature", "mid"),

        #Negation (keyword present but negated):                                                                                                                                       
        ("Don't debug this, just summarize", "budget"),  # Intent is budget despite "debug"                                                                                           
        ("No need to optimize, just list the options", "budget"),   
    ]

    print("🧪 Testing Intelligence Layer Classification\n")
    print("=" * 80)

    for prompt, expected_tier in test_prompts:
        result = await intelligence.classify(prompt)
        status = "✅" if result.tier.value == expected_tier else "❌"

        print(f"\n{status} Prompt: {prompt[:60]}...")
        print(f"   Expected: {expected_tier} | Got: {result.tier.value}")
        print(f"   Confidence: {result.confidence:.2f}")
        print(f"   Reasoning: {result.reasoning}")
        print(f"   Method: {result.method}")

    print("\n" + "=" * 80)


async def test_proxy_endpoint():
    """Test the proxy server endpoint (requires server running)."""
    print("\n🌐 Testing Proxy Endpoint\n")
    print("=" * 80)
    print("Note: This requires the proxy server to be running on http://localhost:8000")
    print("Run: python run_proxy.py\n")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Test health endpoint
            health_response = await client.get("http://localhost:8000/health")
            print(f"✅ Health Check: {health_response.status_code}")
            print(f"   {health_response.json()}\n")

            # Test stats endpoint
            stats_response = await client.get("http://localhost:8000/stats")
            print(f"✅ Stats: {stats_response.status_code}")
            print(f"   {stats_response.json()}\n")

            # Test classification through proxy
            test_message = {
                "messages": [
                    {"role": "user", "content": "Debug this authentication error"}
                ],
                "model": "claude-sonnet-4",
                "max_tokens": 100
            }

            print("📤 Sending test request...")
            print(f"   Prompt: {test_message['messages'][0]['content']}")

            # Note: This will fail if Trend Micro endpoint requires auth
            # But we can see the classification in action
            try:
                response = await client.post(
                    "http://localhost:8000/v1/messages",
                    json=test_message
                )
                print(f"\n✅ Response: {response.status_code}")
                if response.status_code == 200:
                    data = response.json()
                    if "promptiq_metadata" in data:
                        metadata = data["promptiq_metadata"]
                        print(f"\n📊 Classification Metadata:")
                        print(f"   Tier: {metadata['classified_tier']}")
                        print(f"   Model: {metadata['selected_model']}")
                        print(f"   Confidence: {metadata['confidence']}")
                        print(f"   Reasoning: {metadata['reasoning']}")
            except Exception as e:
                print(f"\n⚠️  Proxy request failed (expected if Trend Micro needs auth):")
                print(f"   {str(e)}")

    except httpx.ConnectError:
        print("❌ Could not connect to proxy server")
        print("   Make sure to start it with: python run_proxy.py")
    except Exception as e:
        print(f"❌ Error: {e}")

    print("\n" + "=" * 80)


async def main():
    """Run all tests."""
    print("\n🎯 PromptIQ Middleware Tests\n")

    # Test 1: Classification
    await test_classification()

    # Test 2: Proxy endpoint (if running)
    await test_proxy_endpoint()

    print("\n✨ Tests complete!\n")


if __name__ == "__main__":
    asyncio.run(main())
