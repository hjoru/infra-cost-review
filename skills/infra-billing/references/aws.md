# AWS 帳單（Cost Explorer）

所有指令都是唯讀。Cost Explorer API 的 endpoint 在 us-east-1，指令一律加 `--region us-east-1`。
**費用：每次 API 請求 0.01 USD（分頁的每一頁都算）。** 開始前先估算呼叫次數並告知使用者。

## 前置檢查
```bash
aws sts get-caller-identity
```
如果帳號是 AWS Organizations 的成員帳號，Cost Explorer 可能只能在管理帳號查詢，或需要管理帳號授權；遇到 `AccessDenied` 時告知使用者。

## 確認 cost allocation tag 是否啟用（1 次請求）
```bash
aws ce list-cost-allocation-tags --status Active --region us-east-1 \
  --query 'CostAllocationTags[].[TagKey,Type,LastUpdatedDate]' --output table
```
- IaC 用的 tag key（例如 `Application`）不在清單中：代表帳單端尚未啟用，**不要替使用者啟用**。告訴使用者到 Billing console → Cost allocation tags 啟用，並說明只有啟用之後的費用會被歸類，無法回溯。這次改用服務篩選。
- 某些服務需要資源本身有 tag 才會歸類（例如 API Gateway 是依 stage 的 tag；stage 會繼承 REST API 的 tag）。

## 主要查詢：依服務 × 計費項目分組
期間格式為 `YYYY-MM-DD`，`End` 不包含當天。
```bash
aws ce get-cost-and-usage --region us-east-1 \
  --time-period Start=<YYYY-MM-01>,End=<YYYY-MM-01> \
  --granularity MONTHLY \
  --metrics UnblendedCost NetAmortizedCost UsageQuantity \
  --group-by Type=DIMENSION,Key=SERVICE Type=DIMENSION,Key=USAGE_TYPE \
  --filter file://<scratchpad>/ce-filter.json \
  --output json > <scratchpad>/billing.json
```
回應有 `NextPageToken` 時要繼續取下一頁（每頁都收費）。

`ce-filter.json`：用 tag 篩選
```json
{"And":[
  {"Tags":{"Key":"Application","Values":["AdClickAggregator"]}},
  {"Tags":{"Key":"Environment","Values":["prod"]}}
]}
```
只有一個條件時不要用 `And`，直接放 `{"Tags":{...}}`。

沒有 tag 時改用服務 + 區域篩選：
```json
{"And":[
  {"Dimensions":{"Key":"SERVICE","Values":["Amazon API Gateway","Amazon Kinesis","AWS Lambda","Amazon DynamoDB","Amazon Simple Storage Service","AmazonCloudWatch"]}},
  {"Dimensions":{"Key":"REGION","Values":["us-east-1"]}}
]}
```
服務名稱以 `aws ce get-dimension-values --dimension SERVICE --time-period ... --region us-east-1` 的實際輸出為準（1 次請求）。

## 覆蓋率：沒有 tag 的費用（1 次請求）
```json
{"And":[
  {"Tags":{"Key":"Application","MatchOptions":["ABSENT"]}},
  {"Dimensions":{"Key":"SERVICE","Values":["<同上服務清單>"]}}
]}
```
用同樣的查詢、只按 `SERVICE` 分組，得到這些服務中沒有 tag 的金額。

## 資源層級（選用）
```bash
aws ce get-cost-and-usage-with-resources ...
```
需要帳號已開啟 resource-level data（Cost Explorer 設定），通常只有最近 14 天，`DAILY` 粒度。沒開就略過，不要替使用者開。

## 常見計費項目對照
名稱前綴依區域而異（us-east-1 常為 `USE1-`，部分服務在 us-east-1 沒有前綴），**比對時用後綴**，並以實際輸出為準。

| 服務 | usage type 後綴（例） | 單位 | 跟什麼一起成長 |
|---|---|---|---|
| API Gateway | `ApiGatewayRequest`（REST）、`ApiGatewayHttpRequest`（HTTP） | Requests | 請求數（線性） |
| Lambda | `Request`、`Request-ARM` | Requests | 呼叫次數（串流 consumer 會因批次而次線性） |
| Lambda | `Lambda-GB-Second`、`Lambda-GB-Second-ARM` | GB-Seconds | 呼叫次數 × 執行時間 |
| Kinesis | `ShardHour` | Hours | **固定**；超過 shard 容量時階梯增加 |
| Kinesis | `PutRequestPayloadUnits` | Units | 寫入筆數（線性） |
| Kinesis | `ExtendedRetention-ShardHour` | Hours | 固定 |
| DynamoDB | `WriteRequestUnits` | WriteRequestUnits | 寫入數（線性） |
| DynamoDB | `ReadRequestUnits` | ReadRequestUnits | 讀取數 × 每次讀取量（**讀放大時跟累積資料量有關**） |
| DynamoDB | `TimedStorage-ByteHrs` | GB-Mo | 累積資料量 |
| S3 | `Requests-Tier1` | Requests | PUT/COPY/POST/LIST 數 |
| S3 | `Requests-Tier2` | Requests | GET 數 |
| S3 | `TimedStorage-ByteHrs` | GB-Mo | 累積資料量 |
| CloudWatch | `DataProcessing-Bytes` | GB | log 寫入量 |
| CloudWatch | `TimedStorage-ByteHrs` | GB-Mo | log 保存量 |
| CloudWatch | `CW:AlarmMonitorUsage` | Alarms | 固定 |
| 資料傳輸 | `DataTransfer-Out-Bytes` | GB | 回應量 |

## 已知限制
- tag 無法歸類的費用（例如部分資料傳輸、AWS 管理的 KMS key 呼叫）不會出現在 tag 篩選結果中。
- Free Tier 抵扣後的金額可能為 0，但用量仍會顯示；這時實際單價會偏低，推算成長時要改用邊際單價。
- `NetAmortizedCost` 會把 Savings Plans / RI 的預付款攤提進來；沒有這些折扣時與 `UnblendedCost` 相同。
