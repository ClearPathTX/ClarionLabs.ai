#!/usr/bin/env python3
"""
Quick test script to verify Anthropic Claude API connection
"""
import os
from dotenv import load_dotenv

# Load environment variables (override any existing env vars)
load_dotenv(override=True)

# Get API key
api_key = os.getenv("ANTHROPIC_API_KEY")

print("=" * 60)
print("Testing Anthropic Claude API Connection")
print("=" * 60)

if not api_key:
    print("❌ ERROR: ANTHROPIC_API_KEY not found in .env file")
    exit(1)

print(f"✓ API Key found: {api_key[:20]}...")

try:
    import anthropic
    print("✓ Anthropic SDK imported successfully")
except ImportError:
    print("❌ ERROR: Anthropic SDK not installed")
    print("   Run: pip3 install anthropic")
    exit(1)

# Test connection
try:
    print("\nTesting API connection...")
    client = anthropic.Anthropic(api_key=api_key)

    model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929")
    print(f"Using model: {model}")

    response = client.messages.create(
        model=model,
        max_tokens=50,
        messages=[{
            "role": "user",
            "content": "Say 'Hello from ClearPath!' if you can hear me."
        }]
    )

    print("✓ Connection successful!")
    print(f"\nClaude's response:")
    print(f"  {response.content[0].text}")
    print(f"\nModel: {response.model}")
    print(f"Tokens used: {response.usage.input_tokens} input, {response.usage.output_tokens} output")

    print("\n" + "=" * 60)
    print("✅ SUCCESS! Your Anthropic Claude API is connected!")
    print("=" * 60)
    print("\nYou can now use the LLM endpoints:")
    print("  - POST /llm/insights")
    print("  - POST /llm/insights/stream")
    print("  - POST /llm/analyze/campaign")
    print("  - POST /llm/analyze/keywords")
    print("\nNext: Start your FastAPI server to use these endpoints")

except anthropic.APIError as e:
    print(f"❌ API Error: {e}")
    print("\nPossible issues:")
    print("  - Invalid API key")
    print("  - Network connectivity problem")
    print("  - API quota exceeded")
    exit(1)
except Exception as e:
    print(f"❌ Unexpected error: {e}")
    exit(1)
