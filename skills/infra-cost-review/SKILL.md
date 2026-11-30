---
name: infra-cost-review
description: 評估 AWS 基礎架構（CloudFormation / SAM / Serverless Framework / Terraform / CDK）的成本。新系統用定價計算每月與每日成本（寫入與讀取路徑、固定與累積型成本）；已上線系統以實際帳單（infra-billing）與流量 metrics（infra-traffic-metrics）為基準，只推算流量成長後會增加的費用。不含優化建議。當使用者要求「分析/評估/估算這個架構的成本」、「這會花多少錢」、「流量成長後費用會增加多少」、「infra cost」、「帳單會不會爆」或要比較架構方案費用時使用。
---

# Infra 成本評估

目標：產出一份以程式碼分析為依據的成本評估，不只算「寫入」，也要算「讀取」與「隨時間增長」的成本，並找出比單價更重要的放大效應（每筆一次 API 呼叫、讀放大、無 TTL 累積）。

輔助檔案與相關 skill（需要時再讀或執行）：
- `references/pricing.md` — 常用服務 us-east-1 單價與計費單位（第 5 步會先問使用者是否直接使用，或改用 MCP 抓最新價格）
- `references/anti-patterns.md` — 成本反模式檢查清單（逐項比對）
- `references/report-format.md` — 報告的固定版面：頁首欄位、各段落表頭與欄位順序（產出報告前必讀）
- `scripts/report_html.py` — 產生報告 HTML 的共用工具（CSS、表格、金額格式）
- `infra-billing` skill — 抓實際帳單（已上線系統）
- `infra-traffic-metrics` skill — 抓實際流量（已上線系統，或新系統想用現有流量當假設時）

## 流程

### 0. 判斷模式
用 AskUserQuestion 問：「這個架構已經上線了嗎？」
- **已上線**：走第 1–4 步，再走「已上線系統流程」（A1–A7）。
- **新系統**：走第 1–8 步。
- 已上線但帳單不足一個完整月份：告知使用者，帳單上已有資料的項目走已上線流程，缺資料的項目改用新系統流程（定價）並標註。

### 1. 找出 IaC 與實際執行的程式碼
- 讀取使用者指定的模板；沒指定就找 `*.yaml|*.yml|*.json|*.tf|cdk.json|serverless.yml|template.yaml`。
- 模板很大時先用 grep 抽出成本相關設定：`Type: AWS::`、`MemorySize`、`Timeout`、`BatchSize`、`ShardCount`、`StreamMode`、`BillingMode`、`Retention`、`Lifecycle`、`TimeToLive`、`ParallelizationFactor`、`Schedule`、`EndpointConfiguration`、`VpcConfig`、`NatGateway`、`Encryption`、`Tags`。
- **一定要讀 handler 程式碼**（inline `ZipFile` 或 `functions/` 目錄）。成本差 100 倍的原因幾乎都在程式碼，不在模板。

### 2. 畫出所有資料路徑
列出每一條進入系統的路徑，三類都要有：
- **寫入路徑**（例：POST → API GW → Kinesis → Lambda → DynamoDB/S3）
- **讀取路徑**（例：GET → API GW → Lambda → DynamoDB query）— 最常被漏掉
- **背景路徑**（排程、stream consumer、lifecycle、replication、log）

用一個 ASCII 圖呈現給使用者。

### 3. 逐條路徑數「每個事件觸發幾次計費動作」
對每條路徑、每個 handler 回答：
- 每個事件/請求呼叫幾次 AWS API？是**每筆一次**還是**每批一次**？（例：迴圈內 `s3.put_object` = 每筆一次 PUT）
- 讀取時讀了多少資料？是否讀完整個 partition / 全表再在程式內過濾？（`FilterExpression` 與程式內過濾都**不會**減少 RCU/RRU）
- 讀取量是否與「累積資料量」成正比？若是，同樣的 QPS 成本會逐月上升。
- log 量要分三種，各自估算每次寫入的 bytes：
  - **每筆資料**：迴圈內的 `print`。
  - **每次呼叫**：Lambda 自動寫入的 START / END / REPORT 約 300–450 bytes，加上每批的摘要。
  - **每個請求**：例如把整個 API Gateway event（約 2–4KB）印出來。
- 有沒有自訂 metric（`PutMetricData`、EMF）、API Gateway detailed metrics、Kinesis shard-level metrics、Lambda Insights、X-Ray、Dashboard？這些依數量計費；dimension 用了 key 值（例如 `ad_id`）時，metric 數會隨 key 數量增加。
- item/record 大小，計費單位如何取整（DynamoDB 1KB/4KB、Kinesis 25KB、Firehose 5KB、SQS 64KB）。

再用 `references/anti-patterns.md` 逐項比對。

### 4. 分類成本
| 類別 | 例子 |
|---|---|
| 固定（每小時計費，無流量也付） | Kinesis shard、NAT Gateway、ALB、RDS、VPC interface endpoint、API GW cache、KMS CMK、Alarm |
| 依請求數 | API GW、Lambda 請求、S3 PUT/GET、DynamoDB WRU/RRU、SQS |
| 依資料量 | Logs 寫入、有保存期限的 Logs 保存（與寫入量成正比，有上限）、Logs Insights 掃描、資料傳輸、Firehose、Athena 掃描 |
| **累積型**（隨時間增長） | 無 TTL 的 DynamoDB 儲存、無 lifecycle 的 S3、沒設保存期限的 log group、讀放大的查詢 |
| 依數量（跟請求量無關） | 自訂 metric、detailed metrics、Dashboard |
| 容量門檻（固定，但流量超過容量時階梯增加） | Kinesis shard 數、provisioned capacity |

新系統：固定成本要乘上環境數（dev/staging/prod 各一份；使用者選擇只算 prod 時只算一份，並在固定成本段落註明）。已上線系統：固定成本不計算（見 A4）。

**再把每個計費項目歸到兩大類之一，所有金額都依這兩類分開加總：**
- **寫入**：資料進入系統並被存下來的所有費用。包含入口（例如 POST 的 API GW）、串流 / 佇列（含 shard 小時費）、處理資料的 Lambda、資料庫寫入、S3 PUT、這些函式的 log、資料的儲存費（DynamoDB / S3 累積），以及監控寫入路徑的 Alarm。
- **查詢**：讀取資料並回應請求的所有費用。包含查詢入口（例如 GET 的 API GW）、查詢用的 Lambda、資料庫讀取（RRU / RCU）、S3 GET、Athena 掃描、快取、查詢函式的 log、回應的資料傳出費。
- 兩邊都用到、無法拆分的項目（例如共用的 NAT Gateway、共用的 VPC endpoint）列為「共用」，並說明沒有拆分的原因。

---

## 新系統流程（第 5–8 步）

### 5. 決定單價來源
區域以模板或使用者指定為準，預設 us-east-1。只處理這個架構實際用到的服務與計費項目（第 2、4 步列出的）。已上線流程需要定價時（A5）也走這一步。

1. **先問使用者**：讀 `references/pricing.md` 檔頭的基準日期與來源，用 AskUserQuestion 詢問「是否使用 pricing.md 的價格（基準日期：<日期>）？」
   - 選項一「使用 pricing.md」：說明速度快，但價格可能不是最新。
   - 選項二「用 MCP 抓最新價格」：說明會多花一些時間，也可能需要登入驗證。
   - 若區域不是 us-east-1，pricing.md 不適用：不要問，直接走第 3 點，並告知使用者原因。
2. **使用 pricing.md**：**不要呼叫任何 MCP 或 web search 抓價格**。直接用 pricing.md 計算，並在報告中註明「單價來源：pricing.md（基準日期 <日期>），未即時核對」。
3. **用 MCP 抓最新價格**：
   1. 依可用性擇一：
      - AWS MCP（例如 Pricing 相關工具，需要時先完成 authenticate）
      - Web search / fetch MCP（例如 Keenable 的 `search_web_pages`、`fetch_page_content`），讀取 `aws.amazon.com/<service>/pricing/` 官方頁面
   2. **用抓到的最新價格計算。**
   3. 與 pricing.md 比對，整理成差異表：服務、計費項目、pricing.md 單價、最新單價、來源 URL 或工具。
      - 沒有差異：不用再問，報告中註明「已於 <日期> 核對，與 pricing.md 一致」。
      - 有差異：給使用者看差異表，再用 AskUserQuestion 問是否要更新 `references/pricing.md`。
        - **要更新**：只修改有差異的列，新增 pricing.md 沒有的計費項目，並把檔頭的基準日期與來源改成本次資訊。
        - **不需要**：pricing.md 保持原樣。
   4. **MCP 不可用或抓取失敗**：告知使用者哪些項目抓不到。us-east-1 時，這些項目改用 pricing.md 的價格，並在報告中逐項標註；其他區域則明確說明無法估算，不要套用 us-east-1 的價格。不要用模型記憶的價格補上。

### 6. 設定假設
- 用 AskUserQuestion 問使用者流量來源，三選一：
  1. **使用者提供實際數字**（每月寫入量、讀取 QPS、讀寫比、payload 大小）。
  2. **從雲端 metrics 抓**：有類似系統已部署時，執行 `infra-traffic-metrics` skill，用它輸出的流量輪廓當作假設。
  3. **使用預設情境**。
- 用 AskUserQuestion 問固定成本要算幾個環境：「dev + staging + prod」或「只算 prod」（見第 4 步）。可以和流量來源一起問。
- 預設情境用三個寫入量：**1M / 10M / 100M 事件/月**，讀取另設一個具體情境（例：dashboard 每分鐘刷新 100 個 key ≈ 4.3M 次/月）。
- 估計值（item 大小、Lambda 每筆處理時間）在計算時明確設定，但**新系統報告不放「假設與如何實測校正」段落**。
- 所有金額預設不計 Free Tier；另外在報告最後放一張「Free Tier 後差異（第 1 個月）」表（見輸出格式）。

### 7. 計算
- 依第 4 步的「寫入 / 查詢」兩大類分開計算與加總。每個服務列出：計算式 → 每月金額與**每日金額**。寫入給出每 1M 事件的單位成本，查詢給出每 1M 次請求的單位成本，再乘到各情境。
- 讀取路徑：給出「單次請求成本 vs 累積資料量 N」的表（N = 1K / 10K / 100K / 1M），再給「第 1/2/3 個月」的時間軸表，以及「第 1 / 7 / 30 / 60 / 90 天」的**每日**時間軸表。
- 列出每個情境各項目的金額佔比。
- **每日評估**（與每月並列，不是取代）：
  - 固定成本：每小時單價 × 24（例如 Kinesis shard $0.015 × 24 = $0.36/天）；按月計費的項目（Alarm、Dashboard、KMS key）用月費 ÷ 30。
  - 線性項目：每日用量 = 每月用量 ÷ 30。
  - 次線性項目：用每日事件數重算（例如串流 consumer 每日最多 86,400 ÷ batching window 秒數次呼叫），不要直接把月費 ÷ 30。
  - 累積型項目：逐日計算；讀放大的查詢在第 d 天的單次成本依第 d 天的累積量 N 計算，所以每日費用逐日上升。
  - **尖峰日**：流量不平均時，平均日以外再給一個尖峰日（預設 = 平均日 × 2，或使用者提供 / 從 metrics 抓的每日最大值）。
- CloudWatch Logs：每筆、每次呼叫、每個請求三種 log 分別計算寫入量；保存量 ≈ 每日寫入量 × min(保存天數, 30)，沒設保存期限則逐月累加。保存以壓縮後大小計費，沒有實測時保守地以寫入量計算並註明。
- 需要大量算術時，用 Bash 跑一段 Python 計算，不要心算。

### 8. 容量門檻（只看費用）
**不做失敗預測**：不推算何時逾時、何時積壓、何時遺失資料，也不計入失敗時才寫的 log。只處理會改變金額的容量項目：
- 流量超過已配置的容量、必須增加容量才能承載時（例如 Kinesis 每 shard 1MB/s 或 1000 筆/s、provisioned WCU/RCU），把增加的容量費用（例如多一個 shard 的小時費）計入對應的寫入或查詢，並註明是因為哪個上限。
- 執行時間有上限的項目，以設定值當作計費上限（例如 Lambda `Timeout` 30 秒時，單次 GB-秒最多算到 30 秒），在假設段落註明，不另外說明成功或失敗。
- 模板設定與註解不一致（例：`RetentionPeriodHours: 24 # 7 days`）時，列出設定值，並給出依註解設定時的費用差額。

---

## 已上線系統流程（A1–A7）

原則：**以實際帳單為基準，只算會因流量增加而上升的費用。固定費用不計算。**

### A1. 抓帳單
執行 `infra-billing` skill，取得最近 3 個完整月份的帳單輪廓（服務 × 計費項目：金額、用量、單位、實際單價、疑似 Free Tier、折扣比例、tag 覆蓋率）。
- tag 未啟用或覆蓋率低時，把它的警告原樣帶進報告。

### A2. 抓流量
執行 `infra-traffic-metrics` skill，取得**同期間**的流量輪廓（各路徑請求量、尖峰 TPS、函式呼叫次數與執行時間、儲存大小與成長）。
- 用流量輪廓把帳單項目對應到流量。例如 `ApiGatewayRequest` 用量應約等於入口請求數；差異大時列出來。

### A3. 問成長目標
用 AskUserQuestion 問：
- 成長倍數：×2 / ×5 / ×10 / 自訂（也可以給目標量，例如每月 50M 次點擊，換算成倍數）。
- 不同路徑成長不同時（例如寫入 ×10、讀取 ×2），分開設定。
- 推算月數（給累積型項目用），預設 3 個月。

### A4. 每個帳單項目歸類
依第 3、4 步的程式碼分析與 `infra-billing` 的計費項目對照表，替每一列標註驅動因素：

| 驅動因素 | 例子 | 處理方式 |
|---|---|---|
| **固定** | `ShardHour`、`AlarmMonitorUsage`、Dashboard、NAT/ALB 小時費、自訂 metric 與 detailed metrics | **不計算。** 報告中只列名稱，不推算金額。metric 的 dimension 用 key 值時，數量會隨 key 數量增加（不是隨請求量），要在報告中標明 |
| **線性** | API GW 請求、Kinesis PUT、DynamoDB 寫入、S3 PUT、每筆資料與每個請求的 log 寫入、有保存期限的 log 保存、Logs Insights 掃描 | 目前用量 × 成長倍數 |
| **次線性** | 串流 consumer 的 Lambda 呼叫次數與 GB-秒、每次呼叫的 log（START/END/REPORT、每批摘要） | 用 metrics 的「每次呼叫平均筆數」重算：流量增加時每批筆數變多，呼叫次數增加得比流量少（上限為 BatchSize） |
| **累積型** | DynamoDB/S3 儲存、沒設保存期限的 log group、讀放大的讀取（例如每次讀出整個 partition） | 依推算月數逐月計算；流量增加會加快累積，讀放大的單次成本也隨之上升 |
| **容量門檻** | 成長後尖峰超過 shard 或 provisioned capacity | 只有**跨過門檻**時才計入新增的部分（例如需要從 1 個 shard 加到 2 個），並在報告中標明 |

不確定驅動因素時，回頭看 handler 程式碼判斷，不要直接當成線性。

**CloudWatch Logs 的拆分**：帳單只有 `DataProcessing-Bytes` 總量，看不出是哪一種 log。用 `infra-traffic-metrics` 抓的各 log group 每日 `IncomingBytes`，搭配函式呼叫次數、處理筆數，以及第 3 步找到的 `print` 位置，拆出「每筆資料」、「每次呼叫」、「每個請求」三種 log 的比例，再分別套用線性或次線性。拆不出來時，保守地全部當成線性並註明。

### A5. 決定單價
- 預設用帳單反推的**實際單價**（金額 ÷ 用量），已包含折扣。
- 以下情況改用**邊際單價** = 定價 × 折扣比例（定價依第 5 步取得）：
  - 疑似 Free Tier：用量 > 0 但金額為 0，或單價明顯低於定價。成長後超出 Free Tier 的部分要用定價計算。
  - 成長後會跨入不同的階梯價格。CloudWatch Logs 中 Lambda 等服務送出的 log 可能是階梯計價（量越大單價越低），成長後的邊際單價可能**低於**目前的實際單價。
  - 帳單上還沒有出現的項目（例如容量門檻新增的 shard）。
- 報告中逐項標註單價來源：帳單 / pricing.md / MCP。

### A6. 計算
- 只計算 A4 中非固定的項目，依寫入 / 查詢分開加總：目前月費 → 成長後月費 → **增加額**，並同樣給出**每日**：目前日費 → 成長後日費 → 每日增加額。
- 每日基準用帳單的每日資料（Cost Explorer `DAILY` granularity）取得平均日與最高日；帳單輪廓只有月資料時，以月費 ÷ 當月天數計算並註明。最高日也要乘上成長倍數，做為成長後的尖峰日。
- 累積型項目給出第 1 / 2 / … / N 個月的時間軸，以及第 1 / 7 / 30 / … 天的每日時間軸。
- 列出各項目增加額的佔比。
- 用 Bash 跑 Python 計算，把腳本存到 scratchpad，並告訴使用者完整路徑，方便修改假設後重跑。

### A7. 容量門檻（只看費用）
沿用第 8 步，把流量輪廓中的**尖峰 TPS 乘上成長倍數**後，找出成長後必須增加的容量（例如 shard 數），把增加的費用計入 A6。不做失敗預測。

---

## 輸出格式
使用使用者的語言。

**最終報告一律產出成 HTML 檔，版面固定**：
- **先讀 `references/report-format.md`**，依其中的頁首欄位、段落、表頭與欄位順序產出；HTML 一律用 `scripts/report_html.py`（`Report`、`money`、`num`、`pct`）產生，不要另寫 CSS 或表格樣式。計算腳本用 `sys.path.insert(0, "<skill 目錄>/scripts")` 匯入，腳本存到 scratchpad 並告訴使用者完整路徑。
- 單一自含的 `.html` 檔：CSS 內嵌，不載入任何外部資源（字型、CDN、圖片），離線也能直接用瀏覽器開啟。
- 預設存到專案根目錄的 `cost-reports/<系統或 stack 名稱>-<YYYY-MM-DD>.html`；使用者指定位置時依指定。完成後告訴使用者檔案的完整路徑。
- 版面：頁首只放模式、模板、區域、環境、日期、單價來源（例如「pricing.md（基準日期 <日期>），未即時核對」；MCP 抓不到而改用 pricing.md 的項目也在這裡列出）、計算期間，接著直接是「每月與每日總額」，不放結論或摘要文字；每個段落用 `<h2>`；表格用 `<table>`，數字靠右對齊；ASCII 資料流圖（只有已上線系統的報告有）放在 `<pre>`；寬表格包在 `overflow-x: auto` 的容器裡，手機寬度也能看。支援淺色與深色（`prefers-color-scheme`）。
- 每個金額表都要有「每月」與「每日」兩欄（或兩張表）；有尖峰日時再加一欄「尖峰日」。
- 對話中只回覆 HTML 檔路徑與每月 / 每日總額表，不加結論或評論，也不要在對話中重貼整份報告。

**新系統**，依序：
1. 每月與每日總額（`<h2>`）：寫入與查詢**拆成各自的表**，底下依序是 `<h3>寫入`、`<h3>查詢`、`<h3>合計`。每張表為各情境 × 第 1–3 個月、第 1 / 7 / 30 / 60 / 90 天、尖峰日。
2. `<h2>1. 固定成本`：不隨流量變動的項目（每小時計費或按月計費，例如 Kinesis shard、Alarm、Dashboard、KMS CMK、NAT Gateway、VPC endpoint，以及數量固定的 API 呼叫如 Kinesis SSE 的 KMS API），依序放：
   - 固定成本表：計費項目、歸類（寫入 / 查詢 / 共用）、計費單位、單價、數量、每月、每日，最後一列合計；表格下方註明計入的環境數，以及這些金額**已包含**在總額與寫入 / 查詢表中（不重複加總）
   - `<h3>固定成本佔合計的比例`：各情境 × 固定成本（每月）、第 1 個月合計與佔比、第 3 個月合計與佔比
   - `<h3>依設定可能新增的固定成本`：依模板參數或註解可能增加的固定項目（例如延長保留、增加 shard 到參數上限、每多部署一個環境），列條件、每月、每日；沒有則省略
   - `<h3>沒有固定費用的資源`：模板中只依用量計費或不收費的資源與計費方式（例如 on-demand DynamoDB、未設 provisioned concurrency 的 Lambda、AWS managed KMS key 無月費、IAM Role）
3. `<h2>2. 寫入`：各情境的計費項目表（含固定與儲存費，每月 / 每日 / 尖峰日），每個情境一個 `<h3>`；最後是每 1M 事件單位成本
4. `<h2>3. 查詢`：單次成本 vs N 表、各情境的計費項目表（每月 / 每日）、每 1M 次請求單位成本、每月與每日時間軸表
5. `<h2>4. 容量門檻與設定差異`（只看費用；沒有則省略，後面的編號往前移）
6. `<h2>5. Free Tier 後差異（第 1 個月）`：各情境 × 未計 Free Tier / Free Tier 扣除 / 扣除後；表格下方註明計入哪些 Free Tier（例如 Lambda 1M 請求 + 400K GB-秒、API GW REST 1M 請求（前 12 個月）、DynamoDB 25GB 儲存、10 個 Alarm、傳出 100GB、Logs 5GB 寫入），以及未計入的項目與原因

不放「架構」（ASCII 資料流圖）、「架構與計費項目」、「每個事件觸發的計費動作」表，也不放「假設與如何實測校正」段落。資料路徑與計算用量（item 大小、處理時間、log bytes、讀取情境、公式）改寫在寫入 / 查詢段落開頭與表格下方的灰色說明（`note()`），各段的確切表頭見 `references/report-format.md`。

**已上線系統**，依序：
1. 架構與資料路徑（ASCII 資料流圖）
2. 帳單基準：期間、分離方式（tag / 服務篩選）、tag 覆蓋率、目前流量相關費用合計
3. 計費項目表（依寫入 / 查詢 / 共用分組）：服務、計費項目、驅動因素、目前用量、單價（與來源）、目前月費、成長後月費、增加額、目前日費、成長後日費、每日增加額
4. 累積型項目時間軸（每月與每日）
5. 總結：寫入 / 查詢 / 合計，各自目前 → 成長後 → 增加多少（每月與每日，含成長後的尖峰日）；各項增加額佔比
6. 容量門檻（成長後必須增加的容量與費用；沒有則省略）
7. 未計入的固定費用：只列名稱，不列金額
8. 假設與資料來源：帳單期間、metrics 期間、成長倍數、單價來源、帳單與 metrics 交叉比對的差異

數字一律標註「估算」與資料來源日期；不要把估算說成實測。報告不包含優化建議；使用者另外要求時才提供。

**不做評斷**：報告只呈現每月與每日的數字、計算式與事實（設定值）。**不列出程式碼位置**：不放「每個事件觸發的計費動作」這類列出 `檔案:行號` 的表格，表格與說明中也不寫 `檔案:行號`；程式碼分析只用來決定計算方式。不寫結論段落，也不用評價性的字眼，例如「主要花在」、「最嚴重」、「白付錢」、「跟不上」、「問題」。不做失敗預測（逾時、積壓、資料遺失、開始失敗的天數），也不標記「逾時」、「失敗」。
