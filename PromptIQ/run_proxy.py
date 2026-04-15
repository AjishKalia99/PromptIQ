#!/usr/bin/env python
"""
Convenience script to run the PromptIQ middleware proxy server.
"""

import uvicorn
from backend.middleware.proxy_server import app

if __name__ == "__main__":
    print("🚀 Starting PromptIQ Middleware Proxy Server...")
    print("📍 Endpoint: http://localhost:8000")
    print("📊 Health: http://localhost:8000/health")
    print("📈 Stats: http://localhost:8000/stats")
    print("\n✨ Intelligence Layer: Active")
    print("🎯 Routing to: https://api.rdsec.trendmicro.com/prod/aiendpoint\n")

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=80,
        log_level="info"
    )
