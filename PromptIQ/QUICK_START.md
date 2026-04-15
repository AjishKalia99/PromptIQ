# PromptIQ Middleware - Quick Start Guide

## What This Does

PromptIQ intercepts LLM calls from Claude Code, intelligently classifies them by complexity, and routes them to your Trend Micro AI endpoint with the optimal model tier.

```
┌─────────────┐
│ Claude Code │
└──────┬──────┘
       │ LLM Request
       ▼
┌─────────────────────┐
│ PromptIQ Middleware │
│  (MCP Connector)    │
└──────┬──────────────┘
       │
       ▼
┌──────────────────────┐
│ Intelligence Layer   │
│ • Analyzes prompt    │
│ • Keywords           │
│ • Length             │
│ • Code presence      │
└──────┬───────────────┘
       │
       ▼
   Classification
   ┌─────────────┐
   │   Budget    │ → claude-haiku-4.5
   │    Mid      │ → claude-sonnet-4-6
   │  Premium    │ → claude-opus-4-6
   └─────┬───────┘
         │
         ▼
┌────────────────────────────┐
│ Trend Micro AI Endpoint    │
│ api.rdsec.trendmicro.com   │
└────────────────────────────┘
```

## Installation

```bash
cd /Users/jainamshah/Desktop/Hackthons/Spring\ 2026/code/PromptIQ
./setup.sh
```

Or manually:
```bash
pip install -r requirements.txt
```

## Quick Test

Test the classification logic:
```bash
python test_middleware.py
```

## Usage Options

### Option 1: Standalone HTTP Proxy ⚡

**Start the server:**
```bash
python run_proxy.py
```

**Send requests:**
```bash
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {"role": "user", "content": "Debug this authentication error"}
    ]
  }'
```

**Use the Python client:**
```python
from backend.middleware.client import classify_and_route

result = await classify_and_route("Debug this auth error")
print(result["promptiq_metadata"]["classified_tier"])  # → "premium"
```

### Option 2: Claude Code MCP Integration 🔌

**1. Add to Claude Code settings** (`~/.claude/settings.json`):

```json
{
  "mcpServers": {
    "promptiq": {
      "command": "python",
      "args": ["-m", "backend.middleware.mcp_connector"],
      "cwd": "/Users/jainamshah/Desktop/Hackthons/Spring 2026/code/PromptIQ"
    }
  }
}
```

**2. Restart Claude Code**

**3. Use in prompts:**
```
Use the route_llm_call tool to process this through PromptIQ
```

## Classification Examples

| Prompt | Tier | Model | Reasoning |
|--------|------|-------|-----------|
| "What is Python?" | Budget | haiku-4.5 | Short, simple question |
| "Explain async/await in Python" | Mid | sonnet-4-6 | Explanation request, medium complexity |
| "Debug this distributed system" | Premium | opus-4-6 | Contains "debug", complex topic |
| "List top 5 languages" | Budget | haiku-4.5 | Simple list request |
| "Implement binary search tree" | Mid | sonnet-4-6 | Code implementation |
| "Analyze and refactor architecture" | Premium | opus-4-6 | Architecture, refactor keywords |

## Configuration

Create `.env` file (optional):
```env
PROXY_HOST=0.0.0.0
PROXY_PORT=8000
TREND_MICRO_ENDPOINT=https://api.rdsec.trendmicro.com/prod/aiendpoint
CLASSIFICATION_CONFIDENCE_THRESHOLD=0.7
```

## API Endpoints

- `POST /v1/messages` - Send LLM request (Anthropic-compatible)
- `GET /health` - Health check
- `GET /stats` - Classification statistics

## Response Format

All responses include classification metadata:

```json
{
  "id": "msg_123",
  "content": [...],
  "model": "claude-opus-4-6",
  "promptiq_metadata": {
    "classified_tier": "premium",
    "selected_model": "claude-opus-4-6",
    "confidence": 0.8,
    "reasoning": "contains premium keywords (debug)",
    "classification_method": "rules",
    "original_model": "claude-sonnet-4"
  }
}
```

## File Structure

```
PromptIQ/
├── backend/
│   ├── intelligence/
│   │   ├── intelligence_layer.py   # Main classification logic
│   │   └── rule_classifier.py      # Rule-based classifier
│   ├── middleware/
│   │   ├── proxy_server.py         # FastAPI HTTP proxy
│   │   ├── mcp_connector.py        # MCP server for Claude Code
│   │   └── client.py               # Python client
│   ├── routing/
│   │   └── config.py               # Model tier configuration
│   └── config.py                   # Application settings
├── examples/
│   └── basic_usage.py              # Usage examples
├── run_proxy.py                    # Start proxy server
├── test_middleware.py              # Test suite
└── requirements.txt                # Dependencies
```

## Customization

### Add Custom Classification Rules

Edit `backend/intelligence/rule_classifier.py`:

```python
PREMIUM_KEYWORDS = [
    "debug", "analyze", "architecture",
    "your-custom-keyword"  # Add here
]
```

### Change Model Mappings

Edit `backend/routing/config.py`:

```python
MODEL_TIERS = {
    ModelTier.PREMIUM: {
        ModelProvider.ANTHROPIC: {
            "name": "claude-opus-4-6",  # Change model
            "max_tokens": 8192,
            ...
        }
    }
}
```

### Adjust Confidence Threshold

Edit `backend/intelligence/intelligence_layer.py`:

```python
CONFIDENCE_THRESHOLD = 0.7  # Change threshold
```

## Troubleshooting

**Proxy won't start:**
- Check if port 8000 is already in use
- Verify all dependencies installed: `pip list`

**Classification seems wrong:**
- Check keywords in `rule_classifier.py`
- Test directly: `python test_middleware.py`
- Adjust confidence threshold

**Trend Micro endpoint errors:**
- Verify endpoint URL is correct
- Check if authentication is required
- Test with curl directly

## Next Steps

1. ✅ Test classification: `python test_middleware.py`
2. ✅ Run proxy: `python run_proxy.py`
3. ✅ Try examples: `python examples/basic_usage.py`
4. ✅ Integrate with Claude Code (MCP config)
5. 🔄 Monitor and tune classification rules

## Support

For detailed documentation, see `README_MIDDLEWARE.md`
