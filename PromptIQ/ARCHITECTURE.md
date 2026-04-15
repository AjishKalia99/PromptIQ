# PromptIQ Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                         Claude Code                             │
│                    (LLM Request Initiator)                      │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             │ Anthropic Messages API Format
                             │
                    ┌────────▼────────┐
                    │  Integration    │
                    │    Options      │
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
        ▼                    ▼                    ▼
┌───────────────┐   ┌───────────────┐   ┌──────────────┐
│  MCP Server   │   │  HTTP Proxy   │   │ Python Client│
│  (stdio)      │   │ (localhost)   │   │  (SDK)       │
└───────┬───────┘   └───────┬───────┘   └──────┬───────┘
        │                   │                   │
        └───────────────────┼───────────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │   PromptIQ Middleware Core    │
            │  (LLM Request Interceptor)    │
            └───────────────┬───────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │    Intelligence Layer         │
            │                               │
            │  ┌─────────────────────────┐  │
            │  │ Rule-Based Classifier   │  │
            │  │                         │  │
            │  │ • Keyword Analysis      │  │
            │  │ • Length Analysis       │  │
            │  │ • Code Detection        │  │
            │  │ • Complexity Scoring    │  │
            │  └────────────┬────────────┘  │
            │               │               │
            │               ▼               │
            │  ┌─────────────────────────┐  │
            │  │ Classification Result   │  │
            │  │                         │  │
            │  │ • Tier (Budget/Mid/     │  │
            │  │   Premium)              │  │
            │  │ • Confidence (0-1)      │  │
            │  │ • Reasoning             │  │
            │  └────────────┬────────────┘  │
            └───────────────┼───────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │      Model Tier Mapper        │
            │                               │
            │  Budget  → claude-haiku-4.5   │
            │  Mid     → claude-sonnet-4-6  │
            │  Premium → claude-opus-4-6    │
            └───────────────┬───────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │    Request Builder            │
            │                               │
            │  • Selected Model             │
            │  • Original Messages          │
            │  • Max Tokens                 │
            │  • Metadata                   │
            └───────────────┬───────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │   Trend Micro AI Endpoint     │
            │                               │
            │  api.rdsec.trendmicro.com     │
            │  /prod/aiendpoint             │
            └───────────────┬───────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │      LLM Response             │
            │                               │
            │  + Classification Metadata    │
            └───────────────┬───────────────┘
                            │
                            ▼
            ┌───────────────────────────────┐
            │    Return to Claude Code      │
            └───────────────────────────────┘
```

## Component Details

### 1. Integration Layer (3 Options)

#### A. MCP Server (Recommended for Claude Code)
- **File**: `backend/middleware/mcp_connector.py`
- **Protocol**: Model Context Protocol (stdio)
- **Usage**: Configured in `~/.claude/settings.json`
- **Pros**: Native Claude Code integration, seamless UX
- **Cons**: Requires Claude Code restart to reload

#### B. HTTP Proxy Server
- **File**: `backend/middleware/proxy_server.py`
- **Protocol**: HTTP/REST (Anthropic-compatible)
- **Port**: 8000 (default)
- **Endpoints**:
  - `POST /v1/messages` - Main LLM endpoint
  - `GET /health` - Health check
  - `GET /stats` - Classification stats
- **Pros**: Universal, can be used by any HTTP client
- **Cons**: Requires separate server process

#### C. Python Client SDK
- **File**: `backend/middleware/client.py`
- **Usage**: Import and use programmatically
- **Pros**: Simple programmatic access
- **Cons**: Requires proxy server to be running

### 2. Intelligence Layer

#### Rule-Based Classifier
- **File**: `backend/intelligence/rule_classifier.py`
- **Algorithm**:
  1. Extract prompt features (keywords, length, code presence)
  2. Score each tier (budget/mid/premium)
  3. Select highest scoring tier
  4. Return with confidence and reasoning

**Scoring Logic**:

```python
Premium Score:
  + 0.2 per premium keyword (debug, analyze, architecture)
  + 0.2 if length > 200 chars
  + 0.2 if code detected
  + 0.1 if multiple questions

Mid Score:
  Base: 0.3
  + 0.15 per mid keyword (explain, implement)
  + 0.1 if medium length (50-200 chars)
  + 0.1 if code present

Budget Score:
  + 0.25 per budget keyword (summarize, what is)
  + 0.2 if length < 50 chars
  + 0.1 if single simple question
```

#### Intelligence Layer Orchestrator
- **File**: `backend/intelligence/intelligence_layer.py`
- **Strategy**:
  1. Check cache (future)
  2. Run rule-based classifier
  3. If confidence < threshold → AI fallback (future)
  4. Cache result (future)

### 3. Model Configuration

#### Tier Mappings
- **File**: `backend/routing/config.py`
- **Structure**:

```python
MODEL_TIERS = {
    ModelTier.BUDGET: {
        ModelProvider.ANTHROPIC: {
            "name": "claude-haiku-4.5-20251001",
            "max_tokens": 8192,
            "cost_per_1k_input": 0.0008,
            "cost_per_1k_output": 0.0040
        }
    },
    ModelTier.MID: {...},
    ModelTier.PREMIUM: {...}
}
```

### 4. Request Flow

1. **Incoming Request**
   - Claude Code makes LLM call
   - Intercepted by middleware

2. **Prompt Extraction**
   - Extract latest user message
   - Handle multimodal content (text/images)

3. **Classification**
   - Analyze prompt with rule-based classifier
   - Get tier, confidence, reasoning

4. **Model Selection**
   - Map tier → model name
   - Use provider config (default: Anthropic)

5. **Request Building**
   - Original messages
   - Selected model
   - Max tokens from tier config
   - Add metadata

6. **Routing**
   - POST to Trend Micro endpoint
   - Include classification metadata

7. **Response**
   - LLM response
   - + `promptiq_metadata` object
   - Return to Claude Code

## Data Flow

### Request Payload to Trend Micro

```json
{
  "model": "claude-opus-4-6",
  "messages": [
    {"role": "user", "content": "Debug this auth error"}
  ],
  "max_tokens": 8192,
  "metadata": {
    "classified_tier": "premium",
    "confidence": 0.8,
    "reasoning": "contains premium keywords (debug)",
    "method": "rules",
    "original_model": "claude-sonnet-4"
  }
}
```

### Response from Trend Micro (Enhanced)

```json
{
  "id": "msg_123",
  "type": "message",
  "role": "assistant",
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

## Classification Examples

| Input | Tier | Confidence | Reasoning |
|-------|------|------------|-----------|
| "What is Python?" | Budget | 0.95 | Short, simple question with budget keyword |
| "Explain async/await in Python" | Mid | 0.75 | Mid keyword (explain), medium length |
| "Debug this authentication error in my React app" | Premium | 0.8 | Premium keyword (debug), code context |
| "List the top 5 programming languages" | Budget | 0.85 | Budget keyword (list), short prompt |
| "Implement a binary search tree with balancing" | Mid | 0.7 | Mid keyword (implement), code task |
| "Analyze and refactor this microservices architecture" | Premium | 0.9 | Multiple premium keywords |

## Future Enhancements

### Phase 2: AI Fallback Classifier
- Use LLM to classify when rule confidence < threshold
- Learn from user feedback
- More nuanced understanding

### Phase 3: Caching
- Cache classification results
- Key: prompt hash
- TTL: configurable (default 1 hour)
- Reduce classification overhead

### Phase 4: Analytics
- Track classification accuracy
- Cost optimization metrics
- Model performance comparison
- User preference learning

### Phase 5: Multi-Provider
- Support OpenAI models
- Support other providers
- Dynamic provider selection
- Fallback chains

## Security Considerations

1. **API Key Management**
   - Trend Micro endpoint may require authentication
   - Store API keys in environment variables
   - Never commit keys to version control

2. **Rate Limiting**
   - Implement request rate limiting
   - Prevent abuse
   - Cost control

3. **Input Validation**
   - Validate message formats
   - Sanitize metadata
   - Prevent injection attacks

4. **Monitoring**
   - Log classification decisions
   - Track errors and failures
   - Alert on anomalies

## Performance

### Latency Breakdown

```
Total Request Time: ~1-5s (depending on LLM)
├── Classification: ~1-5ms
├── Model Mapping: <1ms
├── Network (Trend Micro): ~50-200ms
└── LLM Generation: ~1-5s
```

### Optimization Strategies

1. **Caching**: Reduce repeated classifications
2. **Async Processing**: Non-blocking I/O
3. **Connection Pooling**: Reuse HTTP connections
4. **Batching**: Group requests when possible

## Deployment

### Development
```bash
python run_proxy.py
```

### Production
```bash
uvicorn backend.middleware.proxy_server:app \
  --host 0.0.0.0 \
  --port 8000 \
  --workers 4 \
  --log-level info
```

### Docker (Future)
```dockerfile
FROM python:3.11-slim
COPY . /app
WORKDIR /app
RUN pip install -r requirements.txt
CMD ["uvicorn", "backend.middleware.proxy_server:app", "--host", "0.0.0.0"]
```

## Testing Strategy

1. **Unit Tests**: Test classifier logic
2. **Integration Tests**: Test end-to-end flow
3. **Load Tests**: Verify performance under load
4. **Classification Accuracy**: Measure against ground truth
