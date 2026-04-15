#!/bin/bash

echo "🚀 Setting up PromptIQ Middleware"
echo "=================================="
echo ""

# Install dependencies
echo "📦 Installing dependencies..."
pip install -r requirements.txt

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo ""
echo "1. Test the intelligence layer:"
echo "   python test_middleware.py"
echo ""
echo "2. Start the proxy server:"
echo "   python run_proxy.py"
echo ""
echo "3. Configure Claude Code to use the MCP connector:"
echo "   Add the contents of claude_code_mcp_config.json to ~/.claude/settings.json"
echo ""
echo "For detailed instructions, see README_MIDDLEWARE.md"
echo ""
