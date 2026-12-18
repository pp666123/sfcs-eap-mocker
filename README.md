# 🚀 sfcs-eap-mocker：SFCS / EAP 萬用模擬伺服器

以 Python FastAPI 建構的**資料驅動型**模擬伺服器，同時模擬兩種廠區系統：

| 系統 | 協定 | 用途 |
|------|------|------|
| **SFCS**（Shop Floor Control System） | SOAP 1.2 / XML | 模擬製鞋 MES（`ShoeMES.WebService`）的 WebService 方法回應 |
| **EAP**（Equipment Automation Program） | REST / JSON | 模擬鞋廠設備上報（裁斷機、針車、烘箱、壓底機等）的回應 |

範例設定以「運動鞋成型線」為情境，適合用在製鞋廠的機台對接測試與 C# 程式開發；換成其他產業，只要改設定檔即可。所有回應內容都寫在 JSON 設定檔裡，可以直接在網頁控制面板上新增或修改，**不需要改 Python 程式碼**。

> 給測試人員的操作手冊請見 [READMEtoUSER.md](READMEtoUSER.md)。

---

## ✨ 功能特色

- **Postman 風格的控制面板**：左側列出所有方法與服務，中間用分頁編輯回應內容，可以直接按「送出」測試，下方顯示機台實際會收到的回應。
- **完整的設定管理**：在網頁上新增、修改、重新命名、建立副本、刪除。兩個人同時修改同一個項目時，會提醒後儲存的人，避免互相覆蓋。
- **即時 XML 預覽**：編輯 SFCS 設定時，右邊同步顯示機台會收到的 SOAP XML。
- **請求紀錄（History）**：每一筆機台請求都有完整的請求與回應內容。可以依系統、結果、IP、內容搜尋，也可以重送或匯出。
- **三色燈號列**：頂端以綠、黃、紅顯示最近 40 筆請求的結果，點一下就能打開那一筆的詳細內容。
- **自動發現未設定的方法**：機台呼叫了設定檔裡沒有的方法時，側欄會列出來，按一下「建立」就能新增。
- **盲接能力**：SFCS 端會去掉命名空間，抓 `<Body>` 底下第一個節點當方法名稱。只要是合法的 SOAP XML 都解析得出來。
- **完整除錯紀錄**：文字 Log 存在 `sfcs_server_logs.json`（最多 1000 行），結構化請求紀錄存在 `traffic_history.jsonl`（最多 500 筆），重啟後都會保留。
- **不需要網路**：控制面板是單一 HTML 檔，不依賴任何外部 CDN，在封閉的廠區網路也能正常使用。

---

## 📂 檔案結構

```
sfcs-eap-mocker/
├── server.py               # 主程式（FastAPI）
├── ui/
│   └── index.html          # 控制面板（單一檔案，不需要建置）
├── sfcs_mock_config.json   # SFCS (SOAP) 回應設定
├── eap_mock_config.json    # EAP (JSON) 回應設定
├── sfcs_server_logs.json   # 文字 Log（SFCS 與 EAP 共用）
├── traffic_history.jsonl   # 請求紀錄（執行後自動產生，已列入 .gitignore）
├── README.md               # 開發者文件（本檔）
└── READMEtoUSER.md         # 測試人員操作手冊
```

- 兩個設定檔如果不存在，第一次啟動時會用 `server.py` 裡的 `DEFAULT_SFCS_CONFIG` / `DEFAULT_EAP_CONFIG` 自動建立。
- 所有檔案路徑都以 `server.py` 所在的資料夾為準，從哪個資料夾啟動都會讀到同一份設定。

---

## 🛠️ 安裝與啟動

### 1. 環境需求

- Python 3.11 以上（建議）
- FastAPI 0.93 以上（程式用到 `lifespan`）

### 2. 安裝套件

```powershell
pip install fastapi uvicorn
```

### 3. 啟動伺服器

```powershell
cd C:\code\sfcs-eap-mocker
python server.py
```

看到下面兩行就代表啟動成功：

```
🚀 [系統事件]: 伺服器已啟動 (Server Started)
🌐 [控制面板]: http://localhost/
```

- 預設監聽 `0.0.0.0:80`，同一個區網的設備都可以用這台電腦的 IP 連進來。
- 要換 Port：`python server.py --port 8080`
- 只允許本機連線：`python server.py --host 127.0.0.1`
- 停止伺服器：在終端機按 `Ctrl + C`。

### 4. 開啟控制面板

| 網址 | 說明 |
|------|------|
| http://localhost/ | 控制面板 |
| http://localhost/sfcs | 控制面板，預設展開 SFCS |
| http://localhost/eap | 控制面板，預設展開 EAP |

其他電腦把 `localhost` 換成這台電腦的 IP 即可。控制面板頂端會顯示本機 IP，點一下就能複製機台要連的網址。

---

## 🌐 API 端點一覽

### 給機台（C# 用戶端）呼叫

| 方法 | 路徑 | 說明 |
|------|------|------|
| `POST` | `/ShoeMES.WebService/webservice.asmx` | **SFCS** SOAP 端點 |
| `POST` | `/EAP.WebService/webservice.json` | **EAP** JSON 端點 |

### 控制面板使用

| 方法 | 路徑 | 說明 |
|------|------|------|
| `GET` | `/api/info` | 伺服器資訊（版本、Port、本機 IP、端點路徑） |
| `GET` | `/api/mocks` | 讀取全部設定：`{"SFCS": {...}, "EAP": {...}}` |
| `PUT` | `/api/mocks/{sfcs\|eap}/{key}` | 新增或修改一筆設定（說明見下方） |
| `DELETE` | `/api/mocks/{sfcs\|eap}/{key}` | 刪除一筆設定 |
| `POST` | `/api/mocks/{sfcs\|eap}/{key}/rename` | 重新命名，body：`{"new_key": "..."}` |
| `POST` | `/api/preview/sfcs` | 預覽 SOAP XML，body：`{"method": "...", "data": {...}}`，不會存檔 |
| `GET` | `/api/traffic?after={id}` | 取得 id 大於 `after` 的請求紀錄 |
| `DELETE` | `/api/traffic` | 清除所有請求紀錄 |
| `GET` | `/api/logs` | 取得文字 Log（純文字） |

`PUT /api/mocks/...` 的 body：

```json
{
    "data": { "CheckProcessRouteResult": "PASS" },
    "base": { "CheckProcessRouteResult": "FAIL" },
    "create_only": false,
    "force": false
}
```

- `data`（必填）：新的回應內容，必須是 JSON 物件。
- `base`（選填）：你開始編輯時的內容。伺服器上的內容跟 `base` 不同時會回 **409**，代表有人在你編輯期間改過。
- `create_only`：設為 `true` 時，Key 已經存在就回 409，不會覆蓋。
- `force`：設為 `true` 時忽略 `base` 檢查，直接覆蓋。

### 舊版相容 API（整份覆蓋）

| 方法 | 路徑 | 說明 |
|------|------|------|
| `GET` / `POST` | `/api/config` | 讀取 / **整份覆蓋** SFCS 設定 |
| `GET` / `POST` | `/api/eap/config` | 讀取 / **整份覆蓋** EAP 設定 |

---

## 🧩 SFCS（SOAP）設定說明

### 請求處理流程

1. 用戶端以 HTTP POST 送出 SOAP XML 到 `/ShoeMES.WebService/webservice.asmx`。
2. 伺服器去掉所有命名空間，取 `<Body>` 底下第一個節點的標籤名稱當方法名（**大小寫有別**）。
3. 拿方法名到 `sfcs_mock_config.json` 查找，再把對應內容轉成 SOAP 1.2 XML 回傳。

### 設定格式

最外層的 Key 是**方法名稱**，值是回應內容。回應的第一層通常是 `{方法名}Result`，要跟 C# Proxy 預期的欄位一致：

```json
{
    "CheckProcessRoute": {
        "CheckProcessRouteResult": "PASS"
    },
    "GetSizeRun": {
        "GetSizeRunResult": {
            "SizeItem": [
                { "Size": "US 7",  "Qty": "120" },
                { "Size": "US 8",  "Qty": "180" },
                { "Size": "US 9",  "Qty": "200" },
                { "Size": "US 10", "Qty": "150" }
            ]
        }
    }
}
```

上面的 `GetSizeRun`（尺碼配比）會產生以下回應：

```xml
<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
<soap12:Body>
    <m:GetSizeRunResponse xmlns:m="http://localhost/ShoeMES.WebService/WebService">
        <m:GetSizeRunResult>
            <m:SizeItem>
                <m:Size>US 7</m:Size>
                <m:Qty>120</m:Qty>
            </m:SizeItem>
            <m:SizeItem>
                <m:Size>US 8</m:Size>
                <m:Qty>180</m:Qty>
            </m:SizeItem>
            <m:SizeItem>
                <m:Size>US 9</m:Size>
                <m:Qty>200</m:Qty>
            </m:SizeItem>
            <m:SizeItem>
                <m:Size>US 10</m:Size>
                <m:Qty>150</m:Qty>
            </m:SizeItem>
        </m:GetSizeRunResult>
    </m:GetSizeRunResponse>
</soap12:Body>
</soap12:Envelope>
```

> 在控制面板編輯 SFCS 設定時，右邊會即時顯示轉換後的 XML，不必自己推算。

### JSON → XML 轉換規則

| JSON 寫法 | 轉換結果 |
|-----------|----------|
| 物件 `{ ... }` | 巢狀標籤 `<m:Key>...</m:Key>` |
| 陣列 `[ ... ]` | 同名標籤重複多次，元素可以是物件或文字 |
| 字串 / 數字 | `<m:Key>值</m:Key>`，特殊字元 `&`、`<`、`>` 會自動跳脫 |
| `true` / `false` | `true` / `false`（符合 xsd:boolean，C# 可以直接解析） |
| `null` | 空標籤 `<m:Key></m:Key>` |
| 以 `<` 開頭的字串 | 視為原始 XML，原封不動嵌入 |

### 回應行為

| 情境 | 回應（HTTP 狀態碼皆為 200） | Log 標記 |
|------|------------------------------|----------|
| 方法有設定 | 依設定產生的 SOAP 回應 | ✅ [成功回應] |
| 方法未設定 | SOAP 回應，內容是空的 `<m:{方法}Result></m:{方法}Result>` | ⚠️ [未知功能] |
| XML 合法但 `<Body>` 底下沒有節點 | `<xml>Format Error</xml>` | ❌ [格式錯誤] |
| 內容不是 XML | `<xml>Internal Server Error</xml>` | 💥 [嚴重意外] |

### 測試範例（PowerShell）

在控制面板按「送出」是最簡單的測試方式。需要從命令列測試時：

```powershell
$body = @'
<soap12:Envelope xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
  <soap12:Body>
    <CheckProcessRoute xmlns="http://localhost/ShoeMES.WebService/WebService">
      <PairTag>PT-SHOE-000123</PairTag>
      <ProcessCode>SOLE-ATTACH</ProcessCode>
    </CheckProcessRoute>
  </soap12:Body>
</soap12:Envelope>
'@
(Invoke-WebRequest -Uri http://localhost/ShoeMES.WebService/webservice.asmx -Method Post `
  -ContentType "application/soap+xml; charset=utf-8" -Body $body).Content
```

---

## 🧩 EAP（JSON）設定說明

### 請求格式

C# 用戶端以 HTTP POST 送 JSON 到 `/EAP.WebService/webservice.json`。四個欄位都是**必填字串**：

```json
{
    "req_id": "REQ_SHOE_20261218_0001",
    "service_key": "cutting.machine.status.report",
    "language": "en",
    "condition": "{\"MESSAGE_ID\":\"cutting.machine.status.report\",\"EQP_ID\":\"CUT-01\",\"STATUS\":\"RUN\"}"
}
```

`condition` 是**字串化的 JSON**。伺服器會先解析它再寫進 Log；控制面板的請求紀錄也可以切換到「condition」檢視解析後的內容。

### 設定格式

最外層的 Key 是 `service_key`，值會**原封不動**當作 JSON 回應：

```json
{
    "chiller.heartbeat": {},
    "last.cart.slot.get": {
        "RESULT": "0",
        "MESSAGE": "",
        "CART_ID": "LC-07",
        "SLOTS": [
            { "SLOT": "1", "PAIR_TAG": "PT-SHOE-000123", "SIZE": "US 9", "STATUS": "READY" },
            { "SLOT": "2", "PAIR_TAG": "PT-SHOE-000124", "SIZE": "US 9", "STATUS": "READY" },
            { "SLOT": "3", "PAIR_TAG": "",               "SIZE": "",     "STATUS": "EMPTY" }
        ]
    }
}
```

- 設成 `{}` 時，回應就是空物件 `{}`。
- EAP 回應會保留 JSON 型別（字串、數字、陣列都照原樣回傳）。
- 回應內容是固定的，**不會**自動帶入請求的 `req_id`。程式裡有一行被註解掉的自動合併，需要時可以打開。

### 回應行為

| 情境 | 回應 | Log 標記 |
|------|------|----------|
| `service_key` 有設定 | 設定內容 | ✅ [EAP 自訂回應成功] |
| `service_key` 未設定 | `{"status": "Unknown Service", "req_id": "...", "message": "未在設定檔中找到 service_key: ..."}` | ⚠️ [EAP 未知服務] |
| `condition` 不是合法 JSON | `{"status": "Error", "message": "Invalid condition format"}` | ❌ [解析失敗] |
| 缺少欄位、欄位型別錯誤（例如 `condition` 傳物件而非字串）、Body 不是合法 JSON 或是空的 | HTTP **422**（FastAPI 預設的驗證錯誤內容） | ❌ [請求驗證失敗]，並列出 🚫 [缺少欄位] / ⚠️ [格式不符] / 📋 [原始請求] |

### 測試範例（PowerShell）

```powershell
$body = @{
    req_id      = "REQ_TEST_001"
    service_key = "lot.track.in"
    language    = "en"
    condition   = '{"MESSAGE_ID":"lot.track.in","LOT_ID":"LOT-SHOE-0815-01"}'
} | ConvertTo-Json

Invoke-RestMethod -Uri http://localhost/EAP.WebService/webservice.json -Method Post `
  -ContentType "application/json" -Body $body
```

---

## ➕ 新增方法 / 服務

**建議直接用控制面板**：點側欄的「+」，選 SFCS 或 EAP 並輸入名稱。機台呼叫了還沒設定的方法時，側欄底部的「機台有呼叫但還沒設定」會列出來，按「建立」即可。

名稱規則：

- SFCS：英文字母、數字、底線、點或減號，而且要以英文字母或底線開頭（因為會變成 XML 標籤名）。
- EAP：英文字母、數字、底線、點或減號。

也可以在停止伺服器後直接編輯 `sfcs_mock_config.json` / `eap_mock_config.json`，再重新啟動。

> ⚠️ 設定檔只在啟動時讀取一次。伺服器執行中直接改檔案不會生效，而且下次有人在網頁儲存時，你的修改會被覆蓋。

---

## 📜 Log 與請求紀錄

| | 文字 Log | 請求紀錄（History） |
|---|---|---|
| 檔案 | `sfcs_server_logs.json` | `traffic_history.jsonl` |
| 單位 | 每一行文字 | 每一筆請求 |
| 上限 | 1000 行 | 500 筆 |
| 內容 | 系統事件、設定變更、每筆請求的處理過程 | 時間、來源 IP、系統、方法名、結果、HTTP 狀態、耗時、完整請求與回應 |
| 在控制面板 | 底部「伺服器 Log」 | 左側「請求紀錄」與頂端燈號列 |

- 從控制面板按「送出」或「重送」的請求，會標示為「介面測試」，跟機台的真實請求區分開來。
- 在控制面板新增、修改、刪除設定時，文字 Log 會記錄 `🛠️ [設定變更]` 與操作者 IP。
- 清除請求紀錄不會影響文字 Log。

---

## ⚠️ 已知限制與擴充方向

SFCS 的**請求解析**是通用的，任何合法的 SOAP 請求都看得懂。**回應格式**則是固定的一種寫法（`ShoeMES.WebService` 命名空間、SOAP 1.2），要對接真實系統時，請注意以下幾點：

| 項目 | 目前狀態 | 修改位置 |
|------|----------|----------|
| SOAP 路徑與回應命名空間 | 預設為 `/ShoeMES.WebService/webservice.asmx` 與 `http://localhost/ShoeMES.WebService/WebService`，要和 C# 程式的設定一致 | `server.py` 的 `SFCS_PATH`、`SOAP_NAMESPACE` 常數 |
| SOAP 版本 | 只回 SOAP 1.2（`soap12:Envelope`，`application/soap+xml`）。只支援 SOAP 1.1 的舊設備要改成 `http://schemas.xmlsoap.org/soap/envelope/` 和 `text/xml` | `build_soap_response()` 與 SFCS 路由 |
| 錯誤回應 | 一律回 HTTP 200 加簡單的 `<xml>` 字串，不是標準的 SOAP Fault | SFCS 路由 `handle_all_sfcs_buttons()` |
| 回應延遲 / 逾時模擬 | 不支援 | — |
| 依請求內容回不同結果 | 不支援，同一個方法永遠回同一份內容 | — |
| 權限控管 | 區網內任何人打開控制面板都能修改設定 | — |

---

## 🩺 常見問題排除

| 狀況 | 處理方式 |
|------|----------|
| 啟動時出現 `error while attempting to bind on address` | Port 80 被占用（例如 IIS）。用 `netstat -ano \| findstr :80` 查出占用的程式，或改用 `python server.py --port 8080` |
| 本機連得到，別台電腦連不到 | Windows 防火牆沒開放。到防火牆設定允許 Python 通過（私人網路） |
| 控制面板顯示「找不到控制面板檔案」 | `ui/index.html` 不見了，或沒有和 `server.py` 放在同一個資料夾 |
| 控制面板頂端顯示「連不到伺服器」 | 伺服器已經關閉或當機，回到終端機查看錯誤訊息後重新啟動 |
| 機台報錯，但請求紀錄完全沒有 | 機台根本沒連到伺服器，請檢查 IP、Port、網址路徑與防火牆 |
| 請求紀錄出現 ❌ 錯誤 | 打開那一筆，上方紅色框會寫出原因，並列出機台實際送出的內容 |
