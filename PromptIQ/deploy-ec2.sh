#!/bin/bash

EC2_USER=ec2-user
EC2_IP=13.57.230.181
KEY=promptIq_key.pem
APP_NAME=PromptIQ

echo "📦 Syncing files to EC2..."
rsync -avz -e "ssh -i $KEY" --exclude '.git' --exclude 'venv' --exclude '__pycache__' --exclude '*.pyc' --exclude '*.pem' --exclude '*.db' . $EC2_USER@$EC2_IP:~/$APP_NAME 

echo "🚀 Deploying on EC2..."

ssh -i $KEY $EC2_USER@$EC2_IP << 'EOF'
set -e

cd ~/PromptIQ

echo "🐍 Setting up Python environment..."
python3 -m venv venv || true
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

echo "🧠 Setting PYTHONPATH..."
export PYTHONPATH=$(pwd)

echo "🔥 Killing old servers..."
sudo pkill -f uvicorn || true
sudo pkill -f "streamlit run" || true

sudo rm -f app.log dashboard.log

echo "🚀 Starting FastAPI server..."
sudo PYTHONPATH=$(pwd) nohup venv/bin/uvicorn backend.middleware.proxy_server:app \
--host 0.0.0.0 \
--port 80 \
--log-level info \
> app.log 2>&1 &

echo "📊 Starting Streamlit dashboard..."
sudo nohup venv/bin/streamlit run dashboard.py \
--server.port 443 \
--server.address 0.0.0.0 \
--server.headless true \
> dashboard.log 2>&1 &

echo "✅ Deployment complete"
EOF

echo "🌍 API live at: http://$EC2_IP:80"
echo "📊 Dashboard live at: http://$EC2_IP:443"
