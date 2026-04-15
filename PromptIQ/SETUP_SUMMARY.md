# PromptIQ Setup Summary

## What You Have

A middleware proxy server that intercepts Claude Code's LLM requests, intelligently classifies them by complexity, and routes them to your Trend Micro AI endpoint with the optimal model tier.

## Quick Start (3 Steps)

### 1. Install & Start Server

```bash
cd /Users/jainamshah/Desktop/Hackthons/Spring\ 2026/code/PromptIQ
./setup.sh
python run_proxy.py
```

### 2. Configure Claude Code

Edit `~/.claude/settings.json`:

```json
{
  "api": {
    "baseUrl": "http://localhost:8000"
  }
}
```

### 3. Restart Claude Code

Close and reopen Claude Code. All LLM requests now route through PromptIQ!

## How It Works

```
┌──────────────┐
│  Claude Code │  Makes LLM request
└──────┬───────┘
       │
       ▼
┌─────────────────────────┐
│  PromptIQ Server        │  http://localhost:8000/v1/messages
│  (localhost:8000)       │
└──────┬──────────────────┘
       │
       ▼
┌─────────────────────────┐
│  Intelligence Layer     │  Analyzes prompt:
│                         │  • Keywords (debug, analyze → premium)
│                         │  • Length (short → budget, long → premium)
│                         │  • Code presence
│                         │
│  Classification:        │
│  Budget  → haiku-4.5    │
│  Mid     → sonnet-4-6   │
│  Premium → opus-4-6     │
└──────┬──────────────────┘
       │
       ▼
┌─────────────────────────────────────────┐
│  Trend Micro AI Endpoint                │
│  api.rdsec.trendmicro.com/prod/aiendpoint │
└─────────────────────────────────────────┘
```

## Example Classifications

| Your Prompt | Tier | Model |
|-------------|------|-------|
| "What is Python?" | Budget | claude-haiku-4.5 |
| "Explain React hooks" | Mid | claude-sonnet-4-6 |
| "Debug this authentication error" | Premium | claude-opus-4-6 |

## Project Structure

```
PromptIQ/
├── backend/
│   ├── intelligence/
│   │   ├── intelligence_layer.py    ← Main orchestrator
│   │   └── rule_classifier.py       ← Classification logic
│   ├── middleware/
│   │   ├── proxy_server.py          ← FastAPI HTTP server ⭐
│   │   └── client.py                ← Python client SDK
│   ├── routing/
│   │   └── config.py                ← Model tier mappings
│   └── config.py                    ← Settings
├── examples/
│   └── basic_usage.py               ← Usage examples
├── run_proxy.py                     ← Start server script
├── test_middleware.py               ← Test suite
├── requirements.txt                 ← Dependencies
├── CLAUDE_CODE_SETUP.md            ← Detailed setup guide
├── QUICK_START.md                  ← Quick reference
└── ARCHITECTURE.md                 ← Technical details
```

## Key Files

### `/v1/messages` Endpoint
**File:** `backend/middleware/proxy_server.py:157`

Anthropic-compatible endpoint that Claude Code will call. It:
1. Receives LLM request from Claude Code
2. Extracts user prompt
3. Classifies using intelligence layer
4. Selects appropriate model tier
5. Routes to Trend Micro endpoint
6. Returns response with metadata

### Intelligence Layer
**File:** `backend/intelligence/intelligence_layer.py:61`

Orchestrates classification:
- Rule-based classifier (active)
- AI fallback (future, when confidence < threshold)
- Caching (future)

### Rule Classifier
**File:** `backend/intelligence/rule_classifier.py:46`

Classification algorithm:
- Analyzes keywords, length, code presence
- Scores each tier (budget/mid/premium)
- Returns tier with highest score + confidence

### Model Configuration
**File:** `backend/routing/config.py:30`

Defines tier → model mappings:
```python
ModelTier.PREMIUM → "claude-opus-4-6"
ModelTier.MID → "claude-sonnet-4-6"
ModelTier.BUDGET → "claude-haiku-4.5"
```

## Testing

### Test Classification Logic

```bash
python test_middleware.py
```

Expected output:
```
🧪 Testing Intelligence Layer Classification

✅ Prompt: What is Python?
   Expected: budget | Got: budget
   Confidence: 0.95
   Reasoning: contains budget keywords (what is); short, simple prompt

✅ Prompt: Debug this complex distributed system...
   Expected: premium | Got: premium
   Confidence: 0.8
   Reasoning: contains premium keywords (debug); long prompt suggests complexity
```

### Test Server Endpoints

```bash
# Health check
curl http://localhost:8000/health

# Stats
curl http://localhost:8000/stats

# Test classification
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Debug this error"}]}'
```

## Customization

### Add Custom Keywords

Edit `backend/intelligence/rule_classifier.py:20`:

```python
PREMIUM_KEYWORDS = [
    "debug", "analyze", "architecture",
    "your-keyword"  # Add here
]
```

### Change Model Mappings

Edit `backend/routing/config.py:63`:

```python
ModelTier.PREMIUM: {
    ModelProvider.ANTHROPIC: {
        "name": "claude-opus-4-6",  # Change this
        ...
    }
}
```

### Configure via Environment

Create `.env`:
```env
PROXY_HOST=0.0.0.0
PROXY_PORT=8000
TREND_MICRO_ENDPOINT=https://api.rdsec.trendmicro.com/prod/aiendpoint
CLASSIFICATION_CONFIDENCE_THRESHOLD=0.7
```

## Monitoring

### View Server Logs

```bash
# Terminal running proxy shows:
INFO:     127.0.0.1:51234 - "POST /v1/messages HTTP/1.1" 200 OK
```

### Check Classification Stats

```bash
curl http://localhost:8000/stats | jq
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Claude Code not using proxy | Check `~/.claude/settings.json` has `"baseUrl": "http://localhost:8000"` |
| Server won't start | Check port 8000 not in use: `lsof -i :8000` |
| Import errors | Run `pip install -r requirements.txt` |
| Trend Micro errors | Verify endpoint URL and authentication |

## Next Steps

1. ✅ **Start server:** `python run_proxy.py`
2. ✅ **Configure Claude Code:** Add `baseUrl` to settings.json
3. ✅ **Test:** Make a request in Claude Code
4. ✅ **Monitor:** Watch server logs for classifications
5. ✅ **Customize:** Tune classification rules for your use case

## Documentation

- **Setup Guide:** `CLAUDE_CODE_SETUP.md` - Detailed setup instructions
- **Quick Start:** `QUICK_START.md` - Quick reference guide
- **Architecture:** `ARCHITECTURE.md` - Technical deep dive
- **Middleware Docs:** `README_MIDDLEWARE.md` - Full documentation

## Support

Test suite: `python test_middleware.py`
Examples: `python examples/basic_usage.py`
Logs: Check server terminal output

---

**You're all set! 🚀**

The middleware is ready to intelligently route your Claude Code requests through your Trend Micro AI endpoint with optimal model selection.
