"""
sfcs-eap-mocker：SFCS (SOAP) / EAP (JSON) 萬用模擬伺服器

啟動：python server.py                  (預設 0.0.0.0:80)
      python server.py --port 8080      (改用其他 Port)
控制面板：http://localhost/
"""
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from xml.sax.saxutils import escape as xml_escape
import xml.etree.ElementTree as ET
import uvicorn
import argparse
import queue
import json
import re
import socket
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from contextlib import asynccontextmanager
from pydantic import BaseModel

# =========================================================================
# ⚙️ 專案資訊與執行參數
# =========================================================================
PROJECT_NAME = "sfcs-eap-mocker"  # 專案名稱：顯示於網頁標題、瀏覽器分頁與 /docs
VERSION = "2.0.0"
SERVER_STARTED_AT = datetime.now()
RUNTIME = {"host": "0.0.0.0", "port": 80}  # 由程式進入點的命令列參數覆寫

# =========================================================================
# ⚙️ 系統事件：啟動與關閉紀錄 (Lifespan Management)
# =========================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    safe_print("="*60)
    safe_print("🚀 [系統事件]: 伺服器已啟動 (Server Started)")
    port_suffix = "" if RUNTIME["port"] == 80 else f":{RUNTIME['port']}"
    safe_print(f"🌐 [控制面板]: http://localhost{port_suffix}/")
    yield
    safe_print("🛑 [系統事件]: 伺服器已關閉 (Server Stopped)")
    safe_print("="*60)

app = FastAPI(title=PROJECT_NAME, version=VERSION, lifespan=lifespan)

# =========================================================================
# ⚙️ 系統常數與檔案路徑設定
#    所有檔案都以 server.py 所在資料夾為基準，從哪裡啟動都會讀到同一份設定
# =========================================================================
BASE_DIR = Path(__file__).resolve().parent
SFCS_CONFIG_FILE = BASE_DIR / "sfcs_mock_config.json"
EAP_CONFIG_FILE = BASE_DIR / "eap_mock_config.json"
LOG_FILE = BASE_DIR / "sfcs_server_logs.json"
TRAFFIC_FILE = BASE_DIR / "traffic_history.jsonl"
UI_FILE = BASE_DIR / "ui" / "index.html"

MAX_LOG_HISTORY = 1000       # 文字 Log 最多保留行數
MAX_TRAFFIC = 500            # 請求紀錄 (History) 最多保留筆數
MAX_BODY_CHARS = 200_000     # 單筆請求 / 回應內容最多保留字元數

SFCS_PATH = "/ShoeMES.WebService/webservice.asmx"        # 機台呼叫 SOAP 的路徑
EAP_PATH = "/EAP.WebService/webservice.json"
SOAP_NAMESPACE = "http://localhost/ShoeMES.WebService/WebService"  # SOAP 回應的命名空間

# =========================================================================
# ⚙️ 萬用配置中心 (預設測試資料字典)
# =========================================================================
DEFAULT_SFCS_CONFIG = {
    "QueryWorkOrder": {
        "QueryWorkOrderResult": {
            "WorkOrder": "WO-SHOE-2026-0815",
            "StyleNo": "RUN-LITE-200",
            "ColorWay": "Black/White",
            "SizeRange": "US 6-12",
            "OrderQty": "1200",
            "IsUrgent": False
        }
    },
    "CheckProcessRoute": {
        "CheckProcessRouteResult": "PASS"
    },
    "GetSizeRun": {
        "GetSizeRunResult": {
            "SizeItem": [
                {
                    "Size": "US 7",
                    "Qty": "120"
                },
                {
                    "Size": "US 8",
                    "Qty": "180"
                },
                {
                    "Size": "US 9",
                    "Qty": "200"
                },
                {
                    "Size": "US 10",
                    "Qty": "150"
                }
            ]
        }
    },
    "BindSolePair": {
        "BindSolePairResult": {
            "Result": "OK",
            "Message": ""
        }
    },
    "SubmitInspection": {
        "SubmitInspectionResult": {
            "Result": "OK",
            "DefectCode": "",
            "RecordId": "QC-SHOE-000001"
        }
    },
    "CompletePacking": {
        "CompletePackingResult": "OK"
    }
}

# 📍 EAP 的預設回應配置 (透過 service_key 作為辨識)
DEFAULT_EAP_CONFIG = {
    "cutting.machine.status.report": {
        "RESULT": "0",
        "MESSAGE": ""
    },
    "stitching.alarm.report": {
        "RESULT": "0",
        "MESSAGE": "Alarm received"
    },
    "oven.temperature.upload": {
        "RESULT": "0",
        "MESSAGE": ""
    },
    "sole.press.data.upload": {
        "RESULT": "0",
        "MESSAGE": ""
    },
    "chiller.heartbeat": {},
    "lot.track.in": {
        "RESULT": "0",
        "MESSAGE": "",
        "LOT_ID": "LOT-SHOE-0815-01",
        "STYLE_NO": "RUN-LITE-200",
        "SIZE": "US 9"
    },
    "lot.track.out": {
        "RESULT": "0",
        "MESSAGE": "",
        "NEXT_STEP": "QC_INSPECTION"
    },
    "last.cart.slot.get": {
        "RESULT": "0",
        "MESSAGE": "",
        "CART_ID": "LC-07",
        "SLOTS": [
            {
                "SLOT": "1",
                "PAIR_TAG": "PT-SHOE-000123",
                "SIZE": "US 9",
                "STATUS": "READY"
            },
            {
                "SLOT": "2",
                "PAIR_TAG": "PT-SHOE-000124",
                "SIZE": "US 9",
                "STATUS": "READY"
            },
            {
                "SLOT": "3",
                "PAIR_TAG": "",
                "SIZE": "",
                "STATUS": "EMPTY"
            }
        ]
    },
    "cement.recipe.change.request": {
        "RESULT": "-1",
        "MESSAGE": "Cement recipe CEM-PU-02 is not approved"
    }
}

# =========================================================================
# 📂 資料持久化工具 (Config 設定檔)
# =========================================================================
def load_sfcs_config():
    if SFCS_CONFIG_FILE.exists():
        with open(SFCS_CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    save_sfcs_config(DEFAULT_SFCS_CONFIG)
    return dict(DEFAULT_SFCS_CONFIG)

def save_sfcs_config(config_data):
    with open(SFCS_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=4, ensure_ascii=False)

def load_eap_config():
    if EAP_CONFIG_FILE.exists():
        with open(EAP_CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    save_eap_config(DEFAULT_EAP_CONFIG)
    return dict(DEFAULT_EAP_CONFIG)

def save_eap_config(config_data):
    with open(EAP_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=4, ensure_ascii=False)

response_config = load_sfcs_config()
eap_response_config = load_eap_config()

# =========================================================================
# 📂 資料持久化工具 (Log 紀錄檔)
# =========================================================================
def load_history_logs():
    if LOG_FILE.exists():
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_history_logs(log_list):
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(log_list, f, indent=4, ensure_ascii=False)

server_logs = load_history_logs()
log_queue = queue.Queue(maxsize=MAX_LOG_HISTORY)

for past_log in server_logs:
    if not log_queue.full():
        log_queue.put(past_log)

def safe_print(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    formatted_msg = f"[{timestamp}] {msg}"
    print(formatted_msg)
    if log_queue.full():
        log_queue.get()
    log_queue.put(formatted_msg)
    global server_logs
    server_logs.append(formatted_msg)
    if len(server_logs) > MAX_LOG_HISTORY:
        server_logs = server_logs[-MAX_LOG_HISTORY:]
    save_history_logs(server_logs)

# =========================================================================
# 📂 結構化請求紀錄 (History)：每一筆機台請求 = 一筆紀錄，存成 JSONL
# =========================================================================
traffic_history = deque(maxlen=MAX_TRAFFIC)
_traffic_state = {"seq": 0, "epoch": 1, "file_lines": 0}

def _rewrite_traffic_file():
    with open(TRAFFIC_FILE, "w", encoding="utf-8") as f:
        for rec in traffic_history:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    _traffic_state["file_lines"] = len(traffic_history)

def load_traffic_history():
    if not TRAFFIC_FILE.exists():
        return
    lines = TRAFFIC_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in lines[-MAX_TRAFFIC:]:
        try:
            traffic_history.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if traffic_history:
        _traffic_state["seq"] = max(int(r.get("id", 0)) for r in traffic_history)
    _traffic_state["file_lines"] = len(lines)
    if len(lines) > MAX_TRAFFIC:
        _rewrite_traffic_file()

def _clip(text):
    if text is None:
        return ""
    if len(text) > MAX_BODY_CHARS:
        return text[:MAX_BODY_CHARS] + f"\n…(內容過長，只保留前 {MAX_BODY_CHARS} 個字元)"
    return text

def record_traffic(system, request, started, name, outcome, status,
                   request_body, response_body, note=""):
    """把一筆請求寫進 History。outcome: ok / unknown / error"""
    _traffic_state["seq"] += 1
    rec = {
        "id": _traffic_state["seq"],
        "time": datetime.now().isoformat(timespec="milliseconds"),
        "system": system,
        "client_ip": _client_ip(request),
        "path": request.url.path,
        "name": name,
        "outcome": outcome,
        "status": status,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2) if started else None,
        "request_body": _clip(request_body),
        "response_body": _clip(response_body),
        "note": note,
        "from_ui": request.headers.get("x-mocker-ui") == "1",
    }
    traffic_history.append(rec)
    try:
        with open(TRAFFIC_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _traffic_state["file_lines"] += 1
        if _traffic_state["file_lines"] > MAX_TRAFFIC * 2:
            _rewrite_traffic_file()
    except OSError as e:
        print(f"⚠️ 無法寫入 {TRAFFIC_FILE.name}: {e}")
    return rec

load_traffic_history()

# =========================================================================
# 🛠️ 共用小工具
# =========================================================================
def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "Unknown IP"

def _lan_addresses():
    """找出本機在區網的 IPv4 位址，給控制面板顯示機台要連的網址"""
    addrs = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # UDP connect 不會真的送出封包
        addrs.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in addrs and not ip.startswith("127."):
                addrs.append(ip)
    except OSError:
        pass
    return [ip for ip in addrs if not ip.startswith("127.")]

async def _read_json(request: Request):
    try:
        return json.loads((await request.body()).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="請求內容不是合法的 JSON")

# =========================================================================
# 🛠️ 核心引擎：通用 Response 工具 (XML 生成)
# =========================================================================
def _xml_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"   # 符合 xsd:boolean，C# 才解析得了
    return str(value).strip()

def _element_xml(key, value, indent_level) -> str:
    indent = "    " * indent_level
    if isinstance(value, dict):
        inner_xml = _dict_to_xml(value, indent_level + 1)
        return f"{indent}<m:{key}>\n{inner_xml}{indent}</m:{key}>\n"
    val_str = _xml_text(value)
    if val_str.startswith("<"):
        # 以 < 開頭視為原始 XML，原封不動嵌入
        return f"{indent}<m:{key}>\n{val_str}\n{indent}</m:{key}>\n"
    return f"{indent}<m:{key}>{xml_escape(val_str)}</m:{key}>\n"

def _dict_to_xml(data, indent_level=2) -> str:
    xml_str = ""
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, list):
                for item in value:   # 陣列 → 同名標籤重複多次
                    xml_str += _element_xml(key, item, indent_level)
            else:
                xml_str += _element_xml(key, value, indent_level)
    return xml_str

def build_soap_response(method_name: str, res_data: dict) -> str:
    xml_fields = _dict_to_xml(res_data, indent_level=2)
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
<soap12:Body>
    <m:{method_name}Response xmlns:m="{SOAP_NAMESPACE}">
{xml_fields}    </m:{method_name}Response>
</soap12:Body>
</soap12:Envelope>"""
    return xml.strip()

# =========================================================================
# 🖥️ 控制面板 (ui/index.html)
# =========================================================================
def _ui_response():
    if UI_FILE.exists():
        return HTMLResponse(UI_FILE.read_text(encoding="utf-8"),
                            headers={"Cache-Control": "no-store"})
    return HTMLResponse(
        "<h1>找不到控制面板檔案</h1><p>請確認 <code>ui/index.html</code> 和 server.py 放在同一個資料夾。</p>",
        status_code=500)

@app.get("/", response_class=HTMLResponse)
async def get_ui_home():
    return _ui_response()

@app.get("/sfcs", response_class=HTMLResponse)
async def get_sfcs_ui():
    return _ui_response()

@app.get("/eap", response_class=HTMLResponse)
async def get_eap_ui():
    return _ui_response()

# =========================================================================
# 🌐 控制面板 API：伺服器資訊
# =========================================================================
@app.get("/api/info")
async def get_info():
    return {
        "project": PROJECT_NAME,
        "version": VERSION,
        "hostname": socket.gethostname(),
        "port": RUNTIME["port"],
        "addresses": _lan_addresses(),
        "started_at": SERVER_STARTED_AT.isoformat(timespec="seconds"),
        "sfcs_path": SFCS_PATH,
        "eap_path": EAP_PATH,
        "soap_namespace": SOAP_NAMESPACE,
        "max_traffic": MAX_TRAFFIC,
    }

# =========================================================================
# 🌐 控制面板 API：模擬設定 (單筆新增 / 修改 / 刪除 / 重新命名)
# =========================================================================
SYSTEMS = {"sfcs": "SFCS", "eap": "EAP"}
KEY_RULES = {
    "SFCS": (re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$"),
             "SFCS 方法名稱只能用英文字母、數字、底線、點或減號，而且要以英文字母或底線開頭"),
    "EAP": (re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$"),
            "EAP service_key 只能用英文字母、數字、底線、點或減號"),
}

def _resolve_system(system: str) -> str:
    name = SYSTEMS.get(system.lower())
    if not name:
        raise HTTPException(status_code=404, detail="未知的系統，只支援 sfcs 或 eap")
    return name

def _store(system: str) -> dict:
    return response_config if system == "SFCS" else eap_response_config

def _persist(system: str):
    if system == "SFCS":
        save_sfcs_config(response_config)
    else:
        save_eap_config(eap_response_config)

def _check_key(system: str, key: str):
    pattern, message = KEY_RULES[system]
    if not pattern.match(key or ""):
        raise HTTPException(status_code=400, detail=message)

@app.get("/api/mocks")
async def get_all_mocks():
    return {"SFCS": response_config, "EAP": eap_response_config}

@app.put("/api/mocks/{system}/{key}")
async def upsert_mock(system: str, key: str, request: Request):
    """新增或更新一筆設定。
    body: {"data": {...}, "base": {...}(選填，用來偵測別人同時修改), "create_only": bool, "force": bool}"""
    sys_name = _resolve_system(system)
    payload = await _read_json(request)
    if not isinstance(payload, dict) or "data" not in payload:
        raise HTTPException(status_code=400, detail="請求內容需要包含 data 欄位")
    data = payload["data"]
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="回應內容必須是 JSON 物件，也就是用 { } 包起來")

    store = _store(sys_name)
    exists = key in store
    if exists and payload.get("create_only"):
        raise HTTPException(status_code=409, detail=f"「{key}」已經存在")
    if not exists:
        _check_key(sys_name, key)
    if exists and "base" in payload and not payload.get("force") and store[key] != payload["base"]:
        return JSONResponse(status_code=409, content={
            "detail": f"「{key}」在你編輯期間被其他人修改過",
            "current": store[key],
        })

    store[key] = data
    _persist(sys_name)
    safe_print(f"🛠️ [設定變更] {_client_ip(request)} {'新增' if not exists else '更新'} {sys_name}【{key}】")
    return {"status": "success", "system": sys_name, "key": key, "data": data, "created": not exists}

@app.delete("/api/mocks/{system}/{key}")
async def delete_mock(system: str, key: str, request: Request):
    sys_name = _resolve_system(system)
    store = _store(sys_name)
    if key not in store:
        raise HTTPException(status_code=404, detail=f"找不到「{key}」")
    del store[key]
    _persist(sys_name)
    safe_print(f"🛠️ [設定變更] {_client_ip(request)} 刪除 {sys_name}【{key}】")
    return {"status": "success"}

@app.post("/api/mocks/{system}/{key}/rename")
async def rename_mock(system: str, key: str, request: Request):
    sys_name = _resolve_system(system)
    payload = await _read_json(request)
    new_key = (payload or {}).get("new_key", "") if isinstance(payload, dict) else ""
    store = _store(sys_name)
    if key not in store:
        raise HTTPException(status_code=404, detail=f"找不到「{key}」")
    if new_key == key:
        return {"status": "success", "key": key}
    _check_key(sys_name, new_key)
    if new_key in store:
        raise HTTPException(status_code=409, detail=f"「{new_key}」已經存在")
    renamed = {(new_key if k == key else k): v for k, v in store.items()}  # 保留原本順序
    store.clear()
    store.update(renamed)
    _persist(sys_name)
    safe_print(f"🛠️ [設定變更] {_client_ip(request)} 重新命名 {sys_name}【{key}】→【{new_key}】")
    return {"status": "success", "key": new_key}

@app.post("/api/preview/sfcs", response_class=PlainTextResponse)
async def preview_sfcs(request: Request):
    """把 JSON 設定轉成機台實際會收到的 SOAP XML (不存檔)"""
    payload = await _read_json(request)
    method = payload.get("method") if isinstance(payload, dict) else None
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(method, str) or not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="需要 method (字串) 與 data (JSON 物件)")
    return build_soap_response(method, data)

# =========================================================================
# 🌐 控制面板 API：舊版整份設定讀寫 (保留相容)
# =========================================================================
@app.get("/api/config")
async def get_config():
    return response_config

@app.post("/api/config")
async def update_config(request: Request):
    global response_config
    response_config = await request.json()
    save_sfcs_config(response_config)
    safe_print(f"🛠️ [設定變更] {_client_ip(request)} 整份覆蓋 SFCS 設定")
    return {"status": "success"}

@app.get("/api/eap/config")
async def get_eap_config():
    return eap_response_config

@app.post("/api/eap/config")
async def update_eap_config(request: Request):
    global eap_response_config
    eap_response_config = await request.json()
    save_eap_config(eap_response_config)
    safe_print(f"🛠️ [設定變更] {_client_ip(request)} 整份覆蓋 EAP 設定")
    return {"status": "success"}

# =========================================================================
# 🌐 控制面板 API：Log 與請求紀錄
# =========================================================================
@app.get("/api/logs", response_class=PlainTextResponse)
async def get_logs():
    return "\n".join(list(log_queue.queue))

@app.get("/api/traffic")
async def get_traffic(after: int = 0, limit: int = MAX_TRAFFIC):
    """取得 id 大於 after 的請求紀錄 (控制面板每秒輪詢)"""
    limit = max(1, min(limit, MAX_TRAFFIC))
    items = [r for r in traffic_history if r.get("id", 0) > after][-limit:]
    return {
        "items": items,
        "last_id": _traffic_state["seq"],
        "epoch": _traffic_state["epoch"],
        "count": len(traffic_history),
    }

@app.delete("/api/traffic")
async def clear_traffic(request: Request):
    traffic_history.clear()
    _rewrite_traffic_file()
    _traffic_state["epoch"] += 1
    safe_print(f"🧹 [系統事件]: 請求紀錄已清除 (操作來源 {_client_ip(request)})")
    return {"status": "success", "epoch": _traffic_state["epoch"]}

# =========================================================================
# 🚀 SOAP 路由 (SFCS)
# =========================================================================
@app.post(SFCS_PATH)
async def handle_all_sfcs_buttons(request: Request):
    started = time.perf_counter()
    client_ip = _client_ip(request)
    body = await request.body()
    xml_data = body.decode("utf-8", errors="replace")
    method_name = None
    media_type = "application/soap+xml"

    try:
        root = ET.fromstring(xml_data)
        for elem in root.iter():
            if '}' in elem.tag:
                elem.tag = elem.tag.split('}', 1)[1]

        body_node = root.find('.//Body')
        method_node = body_node[0] if body_node is not None and len(body_node) > 0 else None

        if method_node is not None:
            method_name = method_node.tag
            safe_print("-" * 60)
            safe_print(f"📥 [SFCS 來源] :{client_ip}")
            safe_print(f"📥 [請求方法] :【{method_name}】")
            safe_print(f"📋 [請求參數] :\n{xml_data}")
            media_type = "application/soap+xml; charset=utf-8"

            if method_name in response_config:
                content = build_soap_response(method_name, response_config[method_name])
                outcome, note = "ok", ""
                safe_print(f"✅ [成功回應]: \n{content}")
            else:
                content = build_soap_response(method_name, {f"{method_name}Result": ""})
                outcome, note = "unknown", "設定檔中沒有這個方法，回傳空值"
                safe_print(f"⚠️ [未知功能]: 設定檔中無此方法，返回預設空值: \n{content}")
        else:
            safe_print(f"❌ [格式錯誤] 來源 IP: {client_ip} | 找不到 Method Node。")
            content = "<xml>Format Error</xml>"
            outcome, note = "error", "SOAP Body 裡找不到任何方法節點"

    except Exception as e:
        safe_print(f"💥 [嚴重意外] 來源 IP: {client_ip} | 解析失敗: {str(e)}")
        content = "<xml>Internal Server Error</xml>"
        outcome, note = "error", f"請求內容不是合法的 XML：{e}"

    record_traffic("SFCS", request, started, method_name, outcome, 200, xml_data, content, note)
    return Response(content=content, media_type=media_type)

# =========================================================================
# ⚙️ 定義 C# Client 傳來的真實 EAP JSON 結構
# =========================================================================
class CSharpEapPayload(BaseModel):
    req_id: str
    service_key: str
    language: str
    condition: str

# =========================================================================
# 🛡️ EAP 請求驗證失敗紀錄 (缺欄位 / 型別錯誤 / 非 JSON → HTTP 422)
# =========================================================================
@app.exception_handler(RequestValidationError)
async def log_validation_error(request: Request, exc: RequestValidationError):
    """FastAPI 會在進入路由前擋下不符合 CSharpEapPayload 的請求。
    這裡先把來源 IP、錯誤欄位、原始請求寫進 Log 與 History，再照 FastAPI 預設行為回傳 422。"""
    default_response = await request_validation_exception_handler(request, exc)
    if request.url.path != EAP_PATH:
        return default_response

    client_ip = _client_ip(request)
    missing_fields = []
    other_errors = []
    for err in exc.errors():
        err_type = err.get("type")
        loc = [str(p) for p in err.get("loc", ()) if p != "body"]
        field = ".".join(loc) if loc else "(整個 Body)"
        if err_type == "json_invalid":
            detail = (err.get("ctx") or {}).get("error", err.get("msg"))
            other_errors.append(f"不是合法的 JSON（第 {field} 個字元附近: {detail}）")
        elif err_type == "missing" and not loc:
            other_errors.append("沒有收到任何資料（Body 是空的）")
        elif err_type == "missing":
            missing_fields.append(field)
        else:
            other_errors.append(f"{field} → {err.get('msg')}")

    raw_body = exc.body
    if isinstance(raw_body, (bytes, bytearray)):
        raw_body = raw_body.decode("utf-8", errors="replace")
    elif raw_body is not None and not isinstance(raw_body, str):
        raw_body = json.dumps(raw_body, ensure_ascii=False)

    safe_print("=" * 60)
    safe_print(f"🤖 [EAP 來源 IP] :{client_ip}")
    safe_print(f"❌ [請求驗證失敗] 路徑: {request.url.path} | 已回應 HTTP 422")
    if missing_fields:
        safe_print(f"🚫 [缺少欄位] :{', '.join(missing_fields)}")
    if other_errors:
        safe_print(f"⚠️ [格式不符] :{'; '.join(other_errors)}")
    safe_print(f"📋 [原始請求] :{raw_body if raw_body else '(空白)'}")

    notes = []
    if missing_fields:
        notes.append(f"缺少欄位：{', '.join(missing_fields)}")
    notes.extend(other_errors)
    service_key = None
    if isinstance(exc.body, dict) and isinstance(exc.body.get("service_key"), str):
        service_key = exc.body["service_key"]
    record_traffic("EAP", request, None, service_key, "error", 422,
                   raw_body or "", default_response.body.decode("utf-8", errors="replace"),
                   "；".join(notes))
    return default_response

# =========================================================================
# 🚀 JSON 路由 (EAP) - 掛著 .json，骨子裡也是 JSON
# =========================================================================
@app.post(EAP_PATH)
async def handle_eap_report(payload: CSharpEapPayload, request: Request):
    """處理來自 C# clientEAP 的 JSON 請求"""
    started = time.perf_counter()
    client_ip = _client_ip(request)
    raw_body = (await request.body()).decode("utf-8", errors="replace")

    safe_print("=" * 60)
    safe_print(f"🤖 [EAP 來源 IP] :{client_ip}")
    safe_print(f"🔑 [請求編號] :{payload.req_id}")
    safe_print(f"🛠️ [服務類型] :{payload.service_key}")

    def _reply(data, outcome, note=""):
        record_traffic("EAP", request, started, payload.service_key, outcome, 200,
                       raw_body, json.dumps(data, ensure_ascii=False), note)
        return data

    try:
        condition_data = json.loads(payload.condition)
        safe_print(f"📦 [Condition 解析成功]:\n{json.dumps(condition_data, ensure_ascii=False, indent=2)}")
    except json.JSONDecodeError:
        safe_print(f"❌ [解析失敗] Condition 格式錯誤: {payload.condition}")
        return _reply({"status": "Error", "message": "Invalid condition format"},
                      "error", "condition 不是合法的 JSON 字串")

    # 📍 核心邏輯：從 eap_mock_config.json 抓取自訂回應
    if payload.service_key in eap_response_config:
        # 把你在網頁上寫的 JSON 複製出來
        response_data = json.loads(json.dumps(eap_response_config[payload.service_key]))

        # 🌟 智慧合併：自動把 C# 傳來的 req_id 塞進你的回傳 JSON 裡
        # response_data["req_id"] = payload.req_id

        safe_print(f"✅ [EAP 自訂回應成功]: {json.dumps(response_data, ensure_ascii=False)}")
        return _reply(response_data, "ok")
    else:
        # 如果網頁上沒有設定這個 service_key 的處理方式，回傳預設錯誤
        fallback_response = {
            "status": "Unknown Service",
            "req_id": payload.req_id,
            "message": f"未在設定檔中找到 service_key: {payload.service_key}"
        }
        safe_print(f"⚠️ [EAP 未知服務]: {json.dumps(fallback_response, ensure_ascii=False)}")
        return _reply(fallback_response, "unknown", "設定檔中沒有這個 service_key")

# =========================================================================
# 🚀 程式進入點
# =========================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=f"{PROJECT_NAME} 模擬伺服器")
    parser.add_argument("--host", default="0.0.0.0", help="監聽位址 (預設 0.0.0.0，區網都連得到)")
    parser.add_argument("--port", type=int, default=80, help="監聽 Port (預設 80)")
    args = parser.parse_args()
    RUNTIME.update(host=args.host, port=args.port)
    uvicorn.run(app, host=args.host, port=args.port)
