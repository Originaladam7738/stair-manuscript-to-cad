#!/bin/bash
# Container entrypoint: sync host Claude credentials then start server

CREDS_FILE="/root/.claude/.credentials.json"

# If host credentials are mounted, use them
if [ -f "/host-claude-creds/.credentials.json" ]; then
  cp /host-claude-creds/.credentials.json "$CREDS_FILE"
  echo "[entrypoint] Synced Claude credentials from host"
elif [ -f "$CREDS_FILE" ]; then
  echo "[entrypoint] Using existing Claude credentials"
else
  echo "[entrypoint] WARNING: No Claude credentials found"
  echo "[entrypoint] Recognition will fail. Options:"
  echo "[entrypoint]   1. Mount host creds: -v ~/.claude:/host-claude-creds:ro"
  echo "[entrypoint]   2. Set ANTHROPIC_API_KEY env var"
  echo "[entrypoint]   3. Run: docker exec -it stair-cad claude login"
fi

# Verify Claude is working
if claude -p "ok" --output-format text --max-turns 1 > /dev/null 2>&1; then
  echo "[entrypoint] Claude CLI: OK"
else
  echo "[entrypoint] Claude CLI: NOT AUTHENTICATED (recognition will fail)"
fi

echo "[entrypoint] Starting server on port 3847..."
exec node stair_server.js
