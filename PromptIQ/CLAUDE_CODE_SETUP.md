# Claude Code Setup Guide

## Overview

Configure Claude Code to route ALL LLM requests through PromptIQ middleware for intelligent model selection and routing to Trend Micro AI endpoint.

## Architecture

```
Claude Code → PromptIQ Server → Intelligence Layer → Trend Micro AI Endpoint
            (localhost:8000)    (Classification)
```

## Step-by-Step Setup

### 1. Install Dependencies

```bash
cd /Users/jainamshah/Desktop/Hackthons/Spring\ 2026/code/PromptIQ
pip install -r requirements.txt
```

### 2. Start PromptIQ Server

```bash
python run_proxy.py
```

You should see:
```
🚀 Starting PromptIQ Middleware Proxy Server...
📍 Endpoint: http://localhost:8000
📊 Health: http://localhost:8000/health
📈 Stats: http://localhost:8000/stats

✨ Intelligence Layer: Active
🎯 Routing to: https://api.rdsec.trendmicro.com/prod/aiendpoint

INFO:     Started server process [xxxxx]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

### 3. Configure Claude Code

Open or create `~/.claude/settings.json` and add:

```json
{
  "api": {
    "baseUrl": "http://localhost:8000"
  }
}
```

**Full example with other settings:**
```json
{
  "api": {
    "baseUrl": "http://localhost:8000",
    "key": "your-api-key-if-needed"
  },
  "other-settings": "..."
}
```

### 4. Restart Claude Code

Close and reopen Claude Code for settings to take effect.

### 5. Verify Setup

Test that requests are going through PromptIQ:

**In Claude Code, type:**
```
Hello, are you routing through PromptIQ?
```

**Check PromptIQ server logs:**
You should see:
```
INFO:     127.0.0.1:xxxxx - "POST /v1/messages HTTP/1.1" 200 OK
```

**Check classification:**
```bash
# In another terminal
curl http://localhost:8000/stats
```

## How It Works

### Request Flow

1. **Claude Code makes LLM request** → `http://localhost:8000/v1/messages`
2. **PromptIQ intercepts** → Extracts user prompt
3. **Intelligence Layer classifies** → Budget/Mid/Premium tier
4. **Model selected** → Maps tier to model (haiku/sonnet/opus)
5. **Routes to Trend Micro** → `https://api.rdsec.trendmicro.com/prod/aiendpoint`
6. **Response returned** → Claude Code receives response + metadata

### Classification Examples

| Your Prompt in Claude Code | Classified Tier | Model Used |
|----------------------------|-----------------|------------|
| "What is Python?" | Budget | claude-haiku-4.5 |
| "Explain async/await" | Mid | claude-sonnet-4-6 |
| "Debug this complex system" | Premium | claude-opus-4-6 |

### Viewing Classification Metadata

The PromptIQ server adds metadata to responses, visible in logs:

```json
{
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

## Configuration Options

### Change Port

Edit `backend/config.py`:
```python
proxy_port: int = 8080  # Change from 8000
```

Then update Claude Code settings:
```json
{
  "api": {
    "baseUrl": "http://localhost:8080"
  }
}
```

### Change Trend Micro Endpoint

Create `.env` file:
```env
TREND_MICRO_ENDPOINT=https://your-custom-endpoint.com/api
```

### Adjust Classification Threshold

Edit `backend/intelligence/intelligence_layer.py`:
```python
CONFIDENCE_THRESHOLD = 0.6  # Lower = more AI fallback (when implemented)
```

### Customize Classification Rules

Edit `backend/intelligence/rule_classifier.py`:
```python
PREMIUM_KEYWORDS = [
    "debug", "analyze", "architecture",
    "your-custom-keyword"  # Add your keywords
]
```

## Troubleshooting

### Claude Code Not Using PromptIQ

**Symptoms:**
- No logs in PromptIQ server
- Requests not being classified

**Solutions:**
1. Verify `~/.claude/settings.json` has correct `baseUrl`
2. Restart Claude Code completely
3. Check PromptIQ server is running on correct port
4. Try: `curl http://localhost:8000/health`

### PromptIQ Server Won't Start

**Error: "Address already in use"**
```bash
# Find what's using port 8000
lsof -i :8000

# Kill the process or change port in config
```

**Error: "Module not found"**
```bash
# Reinstall dependencies
pip install -r requirements.txt
```

### Trend Micro Endpoint Errors

**Error: "Connection refused" or "401 Unauthorized"**
- Verify Trend Micro endpoint URL is correct
- Check if authentication is required
- Add API key to `.env` if needed:
```env
TREND_MICRO_API_KEY=your-key-here
```

### Classification Not Working as Expected

**View classification decisions:**
```bash
# Enable debug logging
# Edit run_proxy.py and change:
log_level="debug"
```

**Test classifier directly:**
```bash
python test_middleware.py
```

## Advanced Configuration

### Run on Different Host

To allow external connections:

```bash
# Edit run_proxy.py
uvicorn.run(
    app,
    host="0.0.0.0",  # Listen on all interfaces
    port=8000
)
```

Update Claude Code settings:
```json
{
  "api": {
    "baseUrl": "http://your-server-ip:8000"
  }
}
```

### Add Authentication

Edit `backend/middleware/proxy_server.py`:

```python
from fastapi import Header

@app.post("/v1/messages")
async def create_message(
    request: Request,
    x_api_key: str = Header(...)
):
    # Validate API key
    if x_api_key != "your-secret-key":
        raise HTTPException(status_code=401, detail="Invalid API key")

    # ... rest of code
```

### Enable HTTPS

Use a reverse proxy like nginx or run with SSL:

```bash
uvicorn backend.middleware.proxy_server:app \
  --host 0.0.0.0 \
  --port 8443 \
  --ssl-keyfile=./key.pem \
  --ssl-certfile=./cert.pem
```

Update Claude Code:
```json
{
  "api": {
    "baseUrl": "https://localhost:8443"
  }
}
```

## Monitoring

### Real-time Logs

```bash
# Terminal 1: Run server
python run_proxy.py

# Terminal 2: Watch logs
tail -f logs/promptiq.log  # If logging to file
```

### Health Checks

```bash
# Check server health
curl http://localhost:8000/health

# Get statistics
curl http://localhost:8000/stats

# Expected output:
{
  "status": "healthy",
  "service": "PromptIQ Middleware Proxy",
  "endpoint": "https://api.rdsec.trendmicro.com/prod/aiendpoint"
}
```

### Classification Metrics

Track classification decisions:

```bash
# View recent classifications
curl http://localhost:8000/stats | jq
```

## Production Deployment

### Using systemd (Linux)

Create `/etc/systemd/system/promptiq.service`:

```ini
[Unit]
Description=PromptIQ Middleware Proxy
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/PromptIQ
Environment="PATH=/path/to/venv/bin"
ExecStart=/path/to/venv/bin/python run_proxy.py
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable promptiq
sudo systemctl start promptiq
```

### Using Docker

```bash
# Build image
docker build -t promptiq .

# Run container
docker run -d \
  -p 8000:8000 \
  --name promptiq \
  promptiq
```

### Environment Variables

Production `.env`:
```env
PROXY_HOST=0.0.0.0
PROXY_PORT=8000
TREND_MICRO_ENDPOINT=https://api.rdsec.trendmicro.com/prod/aiendpoint
CLASSIFICATION_CONFIDENCE_THRESHOLD=0.7
LOG_LEVEL=info
```

## Uninstalling

To remove PromptIQ routing:

1. **Stop the server:** `Ctrl+C` in terminal
2. **Remove from Claude Code:** Delete `baseUrl` from `~/.claude/settings.json`
3. **Restart Claude Code**

Your original settings will be restored.

## Support

- **Documentation:** See `README_MIDDLEWARE.md` and `ARCHITECTURE.md`
- **Test Suite:** `python test_middleware.py`
- **Examples:** `python examples/basic_usage.py`

## Quick Reference

| Action | Command |
|--------|---------|
| Start server | `python run_proxy.py` |
| Test classification | `python test_middleware.py` |
| Check health | `curl http://localhost:8000/health` |
| View stats | `curl http://localhost:8000/stats` |
| Update rules | Edit `backend/intelligence/rule_classifier.py` |
| Change endpoint | Edit `.env` file |

---

**Next Steps:**
1. ✅ Start PromptIQ server
2. ✅ Configure Claude Code settings.json
3. ✅ Restart Claude Code
4. ✅ Test with a simple prompt
5. ✅ Monitor classifications in server logs
