# 樓梯手稿辨識 → CAD 轉換工具 — 安裝手冊

## 系統需求

- macOS（已測試）或 Linux
- Docker Desktop
- 本機已安裝並登入 Claude Code CLI（`claude login`）

## 一鍵啟動（macOS 推薦）

```bash
cd stair-manuscript-to-cad
./start.sh
```

`start.sh` 會自動完成：
1. 建置並啟動 Docker 容器
2. 從 macOS Keychain 讀取你本機的 Claude 登入憑證，同步到容器內
3. 驗證服務和 Claude CLI 是否正常

完成後開啟 http://localhost:3847 即可使用。

## 手動安裝

### 1. 建置映像檔

```bash
docker compose build
```

首次建置約需 5-10 分鐘（包含 LibreDWG 編譯）。

### 2. 啟動容器

```bash
docker compose up -d
```

### 3. 同步 Claude 登入憑證

容器內的 Claude CLI 需要認證。本工具共享宿主機的登入，不需要 API Key。

**macOS：** 自動從 Keychain 讀取（`start.sh` 已處理），或手動執行：

```bash
CREDS=$(security find-generic-password -s "Claude Code-credentials" -w)
docker exec stair-cad sh -c "mkdir -p /root/.claude && echo '$CREDS' > /root/.claude/.credentials.json"
```

**前提：** 你的 Mac 上需要先登入過 Claude Code：

```bash
# 如果還沒登入過，先在本機執行
claude login
```

### 4. 驗證

```bash
# 驗證 Web 服務
curl http://localhost:3847/

# 驗證 Claude CLI
docker exec stair-cad claude -p "hello" --output-format text --max-turns 1
```

### 5. 開啟網頁

```
http://localhost:3847
```

## 功能測試

| 功能 | 測試方式 |
|:---|:---|
| 手稿辨識 | 上傳 `測試集/` 下的 JPG 照片 |
| PDF 辨識 | 上傳 PDF 檔案 |
| DXF 匯出 | 辨識後點「匯出 DXF」 |
| DWG 匯出 | 辨識後點「匯出 DWG」（容器內建 LibreDWG） |
| DWG 瀏覽 | 切換「DWG 瀏覽」頁籤，拖曳 DWG/DXF |
| 欄杆範本 | 上傳 `測試集/9F-2.dxf` 作為範本 |

## 常用指令

```bash
./start.sh                              # 一鍵啟動（建置+認證+驗證）
docker compose up -d                    # 啟動容器
docker compose down                     # 停止容器
docker compose logs -f stair            # 查看即時日誌
docker exec -it stair-cad bash          # 進入容器 shell
docker compose build && docker compose up -d  # 程式碼更新後重建
```

## 疑難排解

### 辨識失敗：Timeout / CLI error

```bash
# 確認 Claude 已認證
docker exec stair-cad claude -p "test" --output-format text --max-turns 1

# 如果未認證，重新同步
./start.sh
```

### Claude 登入過期

macOS Keychain 中的 OAuth token 會自動 refresh。重新執行 `./start.sh` 即可同步最新憑證。

### 完全重置

```bash
docker compose down -v    # 移除 volume
docker compose build --no-cache
./start.sh
```

## 架構

```
Container (stair-cad)
├── Node.js 22 — HTTP Server (:3847)
│   ├── /upload      圖片上傳+壓縮
│   ├── /recognize   Claude CLI 圖片辨識 (SSE)
│   ├── /export      DXF/DWG 匯出
│   ├── /parse-dwg   DWG/DXF 解析
│   └── /template    欄杆範本提取
├── Python 3 + ezdxf — DXF 生成/解析
├── Claude CLI — AI 圖片辨識（共享宿主機登入）
├── LibreDWG — DWG ↔ DXF 原生轉換
└── Poppler — PDF → 圖片
```
