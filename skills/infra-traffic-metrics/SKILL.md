---
name: infra-traffic-metrics
description: 從雲端監控服務（AWS CloudWatch；Azure Monitor 待擴充）抓取既有基礎架構的實際流量：請求量、尖峰 TPS、payload/item 大小、函式執行時間、儲存成長，整理成標準「流量輪廓」，供 infra-cost-review 計算成本或做容量規劃。當使用者要求「抓實際流量」、「看 metrics」、「目前的 QPS/TPS 是多少」、「用真實流量估成本」時使用。
---

# Infra 流量 Metrics 擷取

目標：只用**唯讀**查詢，從實際部署的資源抓出成本評估所需的流量數字，輸出成與雲端供應商無關的「流量輪廓」。

各雲端的指令與 metric 對照放在 references，依偵測到的供應商讀取對應檔案：
- `references/aws.md` — AWS（CloudWatch、CloudFormation、DynamoDB describe）
- `references/azure.md` — Azure（Azure Monitor，尚未完成，見該檔說明）

新增其他雲端時，新增 `references/<provider>.md`，並依照 azure.md 的章節結構撰寫。

## 安全規則
- **只能執行唯讀查詢**（MCP 的 `Describe*`、`List*`、`Get*` API；CLI 的 `describe-*`、`list-*`、`get-*`、`az ... list/show`）。不得建立、修改或刪除任何資源，也不得替使用者開啟 detailed metrics 或 request metrics，只能建議。
- 建議開啟 detailed metrics、shard-level metrics、S3 request metrics 等時，**要同時說明開啟後會產生的費用**（見 references）。
- 查詢前先顯示帳號、區域或訂閱，並跟使用者確認是正確的環境。成本評估通常要看 **prod**，dev 的流量沒有參考價值。
- 會產生費用的查詢要先告知並取得同意，例如 Logs Insights 依掃描量計費；一般 metrics 查詢的費用可以忽略。
- 不要為了算 key 分布去 Scan 整張表。

## 流程

### 1. 判斷雲端供應商與資源
- 從 IaC 判斷：出現 `AWS::`、`aws_`、`serverless.yml` 代表 AWS；出現 `Microsoft.`、`azurerm_`、`*.bicep` 代表 Azure。同時有兩種時分開處理。
- 從 IaC 列出會影響成本的資源：入口（API Gateway / APIM）、串流或佇列、函式、資料庫、物件儲存、log。
- 找出這些資源在雲端上的**實際名稱或 ID**，依 references 中「定位資源」一節操作（例如 CloudFormation stack resources）。stack 名稱、環境不確定時，列出候選讓使用者選。

### 2. 確認環境與憑證
依 references 的「執行方式」與「前置檢查」執行：
- **優先使用雲端供應商的 MCP**（AWS：AWS MCP server 的 `run_script`）。工具未載入時先用 ToolSearch 載入；未連線時告訴使用者執行 `/mcp` 連線。
- 使用者不連線，或 MCP 抓取失敗時，才改用 CLI。憑證無效或 CLI 未安裝時，告訴使用者需要執行的指令（建議用 `! <command>` 在對話中執行），不要自行嘗試其他憑證。
- 在報告與 YAML 的 `sources` 中註明資料來源是 MCP 或 CLI。

### 3. 抓 metrics
依 references 的對照表，對每個資源抓：
- **量**：最近 30 天的每日總和 → 月總量、日平均。
- **尖峰**：最近 14 天以 1 分鐘為單位 → 最大每秒量，以及 p99 分鐘的每秒量。
- **大小**：bytes ÷ 筆數 → 平均 payload；資料表大小 ÷ 筆數 → 平均 item 大小。
- **執行**：函式的呼叫次數、平均與 p99 執行時間、錯誤與 throttle 次數。
- **成長**：最近 90 天每月的總量，以及儲存量的變化。
- **Log 量**：每個 log group 最近 30 天的**每日** `IncomingBytes`，搭配對應函式的每日呼叫次數與處理筆數，拆出「每次呼叫」與「每筆資料 / 每個請求」的 log bytes（方法見 references）。
- **讀寫拆分**：入口沒有分路由的 metric 時，從下游推算（寫入看串流或資料庫寫入量，讀取看查詢函式的呼叫次數），並註明是推算值。

用 MCP 時，時間範圍與彙總都在 MCP 腳本內用 Python 完成，只回傳彙總後的數字；用 CLI 時，時間範圍用 Python 產生 UTC ISO 時間（macOS 與 Linux 的 `date` 參數不同），結果用本機 Python 彙總。不要心算。

### 4. 檢查資料品質
- 資料少於 7 天、全部為 0 或明顯是壓測流量時，要提醒使用者這些數字不具代表性。
- 不同來源互相比對，例如入口請求數 ≈ 串流寫入筆數 + 讀取函式呼叫數。差異超過 10% 時列出來並推測原因。
- metrics 抓不到的項目（例如每個 key 的分布、讀取者行為）要列為「需要使用者提供」，不要自己編造。

### 5. 輸出流量輪廓
用使用者的語言，依以下格式輸出，同時寫成 YAML 存到 scratchpad 目錄，並告訴使用者完整路徑。

```yaml
provider: aws            # aws | azure | ...
account: "<帳號或訂閱>"
region: "<區域>"
environment: "<prod/staging/dev>"
period: { start: "<ISO>", end: "<ISO>", days: 30 }
sources: ["<抓了哪些 metric>"]
paths:
  - name: "<例：POST /clicks>"
    kind: write          # write | read | background
    monthly_requests: 0
    avg_per_sec: 0
    peak_per_sec: 0      # 1 分鐘尖峰
    avg_payload_bytes: 0
    derived: false       # 是否為推算值
    note: ""
functions:
  - name: ""
    monthly_invocations: 0
    avg_duration_ms: 0
    p99_duration_ms: 0
    memory_mb: 0
    errors: 0
    throttles: 0
storage:
  - name: ""
    type: "<dynamodb/s3/...>"
    size_bytes: 0
    item_count: 0
    avg_item_bytes: 0
    monthly_growth_bytes: 0
logs:
  - name: ""
    related_function: ""
    monthly_ingest_bytes: 0
    retention_days: 0          # 0 = 永久保存
    bytes_per_invocation: 0    # 每次呼叫的固定部分（START/END/REPORT、每批摘要）
    bytes_per_item: 0          # 每筆資料或每個請求的部分
    split_method: ""           # regression | code-estimate | none
growth: { "<YYYY-MM>": 0 }
needs_user_input: ["<metrics 無法提供的項目>"]
warnings: ["<資料品質問題、交叉比對差異>"]
```

文字報告依序：環境資訊 → 各路徑流量表 → 函式表 → 儲存表 → 成長趨勢 → 交叉比對 → 需要使用者提供的資料 → 資料品質警告。

### 6. 交給成本評估
如果是由 `infra-cost-review` 呼叫，或使用者接著要估成本，就把流量輪廓直接當作 `infra-cost-review` 第 6 步的假設，不再使用預設情境。
