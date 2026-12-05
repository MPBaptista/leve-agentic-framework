#!/bin/bash

# leve-agentic-framework Launcher: Start llama.cpp and Pi

# Configuration
REPO_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
SETUP_SCRIPT="$REPO_DIR/setup.sh"
LLAMA_CMD="$REPO_DIR/scripts/start-llama-multi.command"
MODEL_MAP_FILE="$HOME/.pi/agent/model-map.json"
PORT=8080

echo "🚀 Starting leve-agentic-framework..."

# 1. Zero-Touch Setup: Check if configuration exists
if [ ! -f "$MODEL_MAP_FILE" ]; then
    echo "🔍 Configuration not found. Running initial setup..."
    bash "$SETUP_SCRIPT" --global
    echo "  ✅ Setup complete."
else
    echo "  ✅ Configuration detected. Skipping setup."
fi

# 2. Start llama.cpp in the background
if [ -f "$LLAMA_CMD" ]; then
    # Ensure no old instances are running on the target port
    echo "  🧹 Cleaning up any existing llama-server instances..."
    pkill -9 llama-server || true
    sleep 1

    echo "  🚀 Starting llama.cpp in background..."
    # Run with logging to a file in the current directory for debugging
    bash "$LLAMA_CMD" > llama_server.log 2>&1 &
    LLAMA_PID=$!
    echo "  ✅ llama.cpp started in background (PID: $LLAMA_PID). Logs: ./llama_server.log"
else
    echo "  ❌ Error: $LLAMA_CMD not found."
    exit 1
fi

# 3. Wait for the server to become ready
echo "  ⏳ Waiting for llama.cpp server on port $PORT..."
MAX_RETRIES=30
COUNT=0

while ! nc -z localhost $PORT; do
  sleep 2
  COUNT=$((COUNT+1))
  if [ $COUNT -ge $MAX_RETRIES ]; then
    echo "  ❌ Error: llama.cpp server failed to start within 60 seconds."
    kill $LLAMA_PID
    exit 1
  fi
  echo -n "."
done

echo -e "\n  ✅ llama.cpp is online!"

# 4. Launch Pi
echo "  🚀 Launching Pi..."
echo ""
pi

# 5. Cleanup on exit
echo ""
echo "  🛑 Pi closed. Shutting down llama.cpp..."
kill $LLAMA_PID
echo "  👋 Goodbye!"
