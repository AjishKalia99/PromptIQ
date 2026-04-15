# PromptIQ Middleware API Layer

This middleware intercepts LLM calls from Claude Code, uses the intelligence layer to classify prompts, and routes them to the Trend Micro AI endpoint.

## Architecture

```
Claude Code → MCP Connector → Intelligence Layer → Trend Micro AI Endpoint
                    ↓
              (Classification)
                    ↓
         Budget/Mid/Premium Tier
```

## Components

### 1. **MCP Connector** (`backend/middleware/mcp_connector.py`)
- MCP (Model Context Protocol) server that Claude Code connects to
- Acts as an intelligent proxy
- Exposes tools and resources to Claude Code

### 2. **Proxy Server** (`backend/middleware/proxy_server.py`)
- FastAPI-based HTTP proxy
- Anthropic-compatible `/v1/messages` endpoint
- Can be used standalone or via MCP

### 3. **Intelligence Layer** (`backend/intelligence/intelligence_layer.py`)
- Rule-based prompt classification
- Determines optimal model tier (budget/mid/premium)
- Returns confidence score and reasoning

## Setup

### Install Dependencies

```bash
cd /Users/jainamshah/Desktop/Hackthons/Spring\ 2026/code/PromptIQ
pip install -r requirements.txt
```

### Configuration

1. **Environment Variables** (optional `.env` file):
```env
PROXY_HOST=0.0.0.0
PROXY_PORT=8000
TREND_MICRO_ENDPOINT=https://api.rdsec.trendmicro.com/prod/aiendpoint
CLASSIFICATION_CONFIDENCE_THRESHOLD=0.7
```

2. **Claude Code MCP Configuration**:

Add to your `~/.claude/settings.json`:

```json
{
  "mcpServers": {
    "promptiq": {
      "command": "python",
      "args": [
        "-m",
        "backend.middleware.mcp_connector"
      ],
      "cwd": "/Users/jainamshah/Desktop/Hackthons/Spring 2026/code/PromptIQ",
      "env": {}
    }
  }
}
```

## Usage

### Option 1: MCP Server (Recommended for Claude Code)

1. **Start Claude Code** - it will automatically connect to the MCP server

2. **Use the tool** in your prompts:
```
Use the route_llm_call tool to process this request through PromptIQ
```

### Option 2: Standalone HTTP Proxy

1. **Start the proxy server**:
```bash
python -m uvicorn backend.middleware.proxy_server:app --host 0.0.0.0 --port 8000
```

2. **Send requests** to `http://localhost:8000/v1/messages`:
```bash
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {"role": "user", "content": "Explain how React hooks work"}
    ],
    "model": "claude-sonnet-4",
    "max_tokens": 1024
  }'
```

3. **Check health**:
```bash
curl http://localhost:8000/health
```

## How It Works

### Request Flow

1. **Incoming Request**: Claude Code makes an LLM call
2. **Prompt Extraction**: Latest user message is extracted
3. **Classification**: Intelligence layer analyzes the prompt:
   - Keywords (debug, analyze, etc. → premium)
   - Length (short → budget, long → premium)
   - Code presence
   - Complexity indicators
4. **Model Selection**: Based on classification tier:
   - Budget → `claude-haiku-4.5`
   - Mid → `claude-sonnet-4-6`
   - Premium → `claude-opus-4-6`
5. **Routing**: Request forwarded to Trend Micro endpoint
6. **Response**: LLM response returned with metadata

### Classification Example

**Input Prompt**: "Debug this authentication error in my React app"

**Classification**:
- Tier: `premium`
- Confidence: `0.8`
- Reasoning: "contains premium keywords (debug); contains code requiring analysis"
- Model Selected: `claude-opus-4-6`

### Response Metadata

All responses include classification metadata:

```json
{
  "content": [...],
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

## API Endpoints

### POST `/v1/messages`
Anthropic-compatible messages endpoint.

**Request**:
```json
{
  "messages": [
    {"role": "user", "content": "Your prompt here"}
  ],
  "model": "claude-sonnet-4",
  "max_tokens": 1024,
  "stream": false
}
```

**Response**:
```json
{
  "id": "msg_123",
  "content": [...],
  "model": "claude-opus-4-6",
  "promptiq_metadata": {...}
}
```

### GET `/health`
Health check endpoint.

### GET `/stats`
Classification statistics.

## Testing

### Test Classification

```python
from backend.intelligence.intelligence_layer import IntelligenceLayer

intelligence = IntelligenceLayer()

# Test different prompts
prompts = [
    "What is Python?",  # → budget
    "Explain how async/await works in Python",  # → mid
    "Debug this complex algorithm and optimize performance"  # → premium
]

for prompt in prompts:
    result = await intelligence.classify(prompt)
    print(f"Prompt: {prompt}")
    print(f"Tier: {result.tier}")
    print(f"Confidence: {result.confidence}")
    print(f"Reasoning: {result.reasoning}\n")
```

### Test Proxy

```bash
# Simple query (should route to budget)
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "What is AI?"}]}'

# Complex query (should route to premium)
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Debug and optimize this distributed system architecture"}]}'
```

## Troubleshooting

### MCP Server Not Connecting

1. Check Claude Code settings: `~/.claude/settings.json`
2. Verify Python path in MCP config
3. Check logs: Claude Code → Help → Show Logs

### Trend Micro Endpoint Errors

- Verify endpoint URL is correct
- Check network connectivity
- Ensure proper authentication (if required)

### Classification Not Working

- Check `intelligence_layer.py` imports
- Verify `ModelTier` enum values
- Test classifier independently

## Future Enhancements

- [ ] AI-based fallback classifier (when confidence < threshold)
- [ ] Classification caching
- [ ] Request/response logging and analytics
- [ ] A/B testing different classifiers
- [ ] Custom classification rules per user
- [ ] Cost tracking and optimization metrics
