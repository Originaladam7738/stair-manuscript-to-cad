#!/bin/bash
# 一鍵啟動樓梯 CAD 容器（自動同步宿主機 Claude 登入）
set -e
cd "$(dirname "$0")"

echo "🏗️  樓梯手稿辨識 → CAD 轉換工具"
echo "================================="

# 1. 啟動容器
echo "[1/3] 啟動容器..."
docker compose up -d --build

# 2. 從 macOS Keychain 同步 Claude 憑證到容器
echo "[2/3] 同步 Claude 登入憑證..."
CREDS=$(security find-generic-password -s "Claude Code-credentials" -w 2>/dev/null || echo "")
if [ -n "$CREDS" ]; then
  docker exec stair-cad sh -c "mkdir -p /root/.claude && cat > /root/.claude/.credentials.json << 'EOF'
${CREDS}
EOF"
  echo "  ✅ 已從 macOS Keychain 同步 Claude 憑證"
else
  echo "  ⚠️  找不到 macOS Keychain 中的 Claude 憑證"
  echo "     請先在本機執行 'claude login' 登入"
  echo "     或設定 ANTHROPIC_API_KEY 環境變數"
fi

# 3. 驗證
echo "[3/3] 驗證服務..."
sleep 5
if curl -sf http://localhost:3847/ > /dev/null 2>&1; then
  echo "  ✅ Web Server: http://localhost:3847"
else
  echo "  ❌ Server 未回應，請檢查 docker compose logs stair"
  exit 1
fi

if docker exec stair-cad claude -p "ok" --output-format text --max-turns 1 > /dev/null 2>&1; then
  echo "  ✅ Claude CLI: 已認證"
else
  echo "  ⚠️  Claude CLI: 未認證（辨識功能無法使用）"
fi

echo ""
echo "🚀 開啟瀏覽器: http://localhost:3847"
echo "📋 查看日誌: docker compose logs -f stair"
echo "🛑 停止服務: docker compose down"
