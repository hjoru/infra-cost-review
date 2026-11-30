# AWS 帳單（Cost Explorer）

所有查詢都是唯讀。Cost Explorer API 的 endpoint 在 us-east-1，一律用 `us-east-1`。
**費用：每次 API 請求 0.01 USD（分頁的每一頁都算，MCP 自動分頁時也一樣）。** 開始前先估算呼叫次數並告知使用者。

## 執行方式：AWS MCP 優先，CLI 備援
1. **AWS MCP（優先）**：使用 AWS MCP server 的 `run_script` 工具（例如 `mcp__claude_ai_AWS_MCP__aws___run_script`；工具尚未載入時先用 ToolSearch 載入）。它在沙盒中執行 Python，用 `call_boto3` 呼叫 AWS API：
   ```python
   r = await call_boto3(service_name="ce", operation_name="GetCostAndUsage",
                        region_name="us-east-1", params={...})
   ```
   - `operation_name` 用 PascalCase 的 API 名稱。同一個 API 只呼叫一次，結果會自動分頁（每頁各收 0.01 USD）。
   - 腳本最後要設定 `result = {...}`，並以 `result` 單獨一行結尾。檢查回應中的 `api_calls`，確認實際呼叫次數（用來回報 Cost Explorer 費用）。
   - 沙盒**不能寫本機檔案**：在腳本內整理成列再回傳；由 Claude 把回傳結果用 Write 存到 scratchpad。
   - 只能呼叫 `Get*`、`List*`、`Describe*`。不得呼叫 `UpdateCostAllocationTagsStatus`、`CreateCostCategoryDefinition`、`CreateAnomalyMonitor` 等會改設定的 API。
2. **CLI（備援）**：MCP 未連線（例如回傳「needs to be connected」）或抓取失敗時，告訴使用者可以執行 `/mcp` 連線；使用者不連線時才改用本檔最後的「CLI 備援指令」，並在報告中註明資料來源為 CLI。

## 前置檢查
```python
ident = await call_boto3(service_name="sts", operation_name="GetCallerIdentity")
result = {"account": ident["Account"], "arn": ident["Arn"]}
result
```
如果帳號是 AWS Organizations 的成員帳號，Cost Explorer 可能只能在管理帳號查詢，或需要管理帳號授權；遇到 `AccessDenied` 時告知使用者。MCP 的身分可能與本機 CLI 不同，要以實際查詢的身分讓使用者確認。

## 確認 cost allocation tag 是否啟用（1 次請求）
```python
r = await call_boto3(service_name="ce", operation_name="ListCostAllocationTags", region_name="us-east-1",
                     params={"Status": "Active"})
result = [(t["TagKey"], t["Type"], t.get("LastUpdatedDate")) for t in r.get("CostAllocationTags", [])]
result
```
- IaC 用的 tag key（例如 `Application`）不在清單中：代表帳單端尚未啟用，**不要替使用者啟用**。告訴使用者到 Billing console → Cost allocation tags 啟用，並說明只有啟用之後的費用會被歸類，無法回溯。這次改用服務篩選。
- 某些服務需要資源本身有 tag 才會歸類（例如 API Gateway 是依 stage 的 tag；stage 會繼承 REST API 的 tag）。

## 主要查詢：依服務 × 計費項目分組
期間格式為 `YYYY-MM-DD`，`End` 不包含當天。在腳本內整理成列：
```python
FILTER = <見下方篩選條件>
r = await call_boto3(service_name="ce", operation_name="GetCostAndUsage", region_name="us-east-1", params={
  "TimePeriod": {"Start": "<YYYY-MM-01>", "End": "<YYYY-MM-01>"},
  "Granularity": "MONTHLY",            # 每日評估用 "DAILY"
  "Metrics": ["UnblendedCost", "NetAmortizedCost", "UsageQuantity"],
  "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}, {"Type": "DIMENSION", "Key": "USAGE_TYPE"}],
  "Filter": FILTER,
})
rows = []
for p in r["ResultsByTime"]:
    for g in p["Groups"]:
        m = g["Metrics"]
        rows.append({"period": p["TimePeriod"]["Start"], "estimated": p.get("Estimated"),
                     "service": g["Keys"][0], "usage_type": g["Keys"][1],
                     "unit": m["UsageQuantity"]["Unit"],
                     "quantity": float(m["UsageQuantity"]["Amount"]),
                     "unblended": float(m["UnblendedCost"]["Amount"]),
                     "net_amortized": float(m["NetAmortizedCost"]["Amount"])})
result = {"rows": rows, "pages": len(r["ResultsByTime"])}
result
```
`Filter` 用 tag 篩選：
```python
FILTER = {"And": [
  {"Tags": {"Key": "Application", "Values": ["AdClickAggregator"]}},
  {"Tags": {"Key": "Environment", "Values": ["prod"]}},
]}
```
只有一個條件時不要用 `And`，直接放 `{"Tags": {...}}`。

沒有 tag 時改用服務 + 區域篩選：
```python
FILTER = {"And": [
  {"Dimensions": {"Key": "SERVICE", "Values": ["Amazon API Gateway", "Amazon Kinesis", "AWS Lambda", "Amazon DynamoDB",
                                              "Amazon Simple Storage Service", "AmazonCloudWatch"]}},
  {"Dimensions": {"Key": "REGION", "Values": ["us-east-1"]}},
]}
```
服務名稱以 `ce` / `GetDimensionValues`（`Dimension: "SERVICE"`、`TimePeriod` 同上）的實際輸出為準（1 次請求）。帳號內有其他系統時，可以不加篩選、直接分組抓整個帳號，再依服務 × 計費項目挑出這個系統的列，並警告可能包含其他系統。

## 覆蓋率：沒有 tag 的費用（1 次請求）
```python
FILTER = {"And": [
  {"Tags": {"Key": "Application", "MatchOptions": ["ABSENT"]}},
  {"Dimensions": {"Key": "SERVICE", "Values": ["<同上服務清單>"]}},
]}
```
用同樣的查詢、只按 `SERVICE` 分組，得到這些服務中沒有 tag 的金額。

## 資源層級（選用）
`ce` / `GetCostAndUsageWithResources`：需要帳號已開啟 resource-level data（Cost Explorer 設定），通常只有最近 14 天，`DAILY` 粒度。沒開就略過，不要替使用者開。

## 常見計費項目對照
名稱前綴依區域而異（us-east-1 常為 `USE1-`，部分服務在 us-east-1 沒有前綴），**比對時用後綴**，並以實際輸出為準。

| 服務 | usage type 後綴（例） | 單位 | 跟什麼一起成長 |
|---|---|---|---|
| API Gateway | `ApiGatewayRequest`（REST）、`ApiGatewayHttpRequest`（HTTP） | Requests | 請求數（線性） |
| Lambda | `Request`、`Request-ARM` | Requests | 呼叫次數（串流 consumer 會因批次而次線性） |
| Lambda | `Lambda-GB-Second`、`Lambda-GB-Second-ARM` | GB-Seconds | 呼叫次數 × 執行時間 |
| Kinesis | `ShardHour`、`Storage-ShardHour` | Hours | **固定**；超過 shard 容量時階梯增加 |
| Kinesis | `PutRequestPayloadUnits` | Units | 寫入筆數（線性） |
| Kinesis | `ExtendedRetention-ShardHour` | Hours | 固定 |
| DynamoDB | `WriteRequestUnits` | WriteRequestUnits | 寫入數（線性） |
| DynamoDB | `ReadRequestUnits` | ReadRequestUnits | 讀取數 × 每次讀取量（**讀放大時跟累積資料量有關**） |
| DynamoDB | `TimedStorage-ByteHrs` | GB-Mo | 累積資料量 |
| S3 | `Requests-Tier1` | Requests | PUT/COPY/POST/LIST 數 |
| S3 | `Requests-Tier2` | Requests | GET 數 |
| S3 | `TimedStorage-ByteHrs` | GB-Mo | 累積資料量 |
| CloudWatch | `DataProcessing-Bytes`、`VendedLog-Bytes` | GB | log 寫入量（Lambda 等服務送出的 log 為 `VendedLog-Bytes`） |
| CloudWatch | `TimedStorage-ByteHrs` | GB-Mo | log 保存量 |
| CloudWatch | `CW:AlarmMonitorUsage` | Alarms | 固定 |
| KMS | `KMS-Requests` | Requests | 固定（Kinesis SSE 等）或請求數 |
| 資料傳輸 | `DataTransfer-Out-Bytes` | GB | 回應量 |

## 已知限制
- tag 無法歸類的費用（例如部分資料傳輸、AWS 管理的 KMS key 呼叫）不會出現在 tag 篩選結果中。
- Free Tier 抵扣後的金額可能為 0，但用量仍會顯示；這時實際單價會偏低，推算成長時要改用邊際單價。
- `NetAmortizedCost` 會把 Savings Plans / RI 的預付款攤提進來；沒有這些折扣時與 `UnblendedCost` 相同。
- 最近 1–2 天的資料 `Estimated` 為 true，且延遲約 24 小時。

## CLI 備援指令
只在 AWS MCP 不可用、且使用者不連線時使用。查詢內容與上方相同，篩選條件寫成 JSON 檔放在 scratchpad。
```bash
aws sts get-caller-identity
aws ce list-cost-allocation-tags --status Active --region us-east-1 \
  --query 'CostAllocationTags[].[TagKey,Type,LastUpdatedDate]' --output table
aws ce get-cost-and-usage --region us-east-1 \
  --time-period Start=<YYYY-MM-01>,End=<YYYY-MM-01> \
  --granularity MONTHLY \
  --metrics UnblendedCost NetAmortizedCost UsageQuantity \
  --group-by Type=DIMENSION,Key=SERVICE Type=DIMENSION,Key=USAGE_TYPE \
  --filter file://<scratchpad>/ce-filter.json \
  --output json > <scratchpad>/billing.json
aws ce get-dimension-values --dimension SERVICE --time-period Start=<...>,End=<...> --region us-east-1
```
回應有 `NextPageToken` 時要繼續取下一頁（每頁都收費）。
