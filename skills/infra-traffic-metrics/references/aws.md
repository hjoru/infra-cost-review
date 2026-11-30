# AWS 流量 metrics

所有指令都是唯讀。`<...>` 為需要替換的值。

## 前置檢查
```bash
aws --version
aws sts get-caller-identity              # 帳號、身分
aws configure get region                 # 預設區域；IaC 有指定時以 IaC 為準
```
把 Account 與 Region 顯示給使用者確認。

## 定位資源
CloudFormation / SAM / Serverless Framework：
```bash
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE \
  --query 'StackSummaries[].StackName'
aws cloudformation describe-stack-resources --stack-name <stack> \
  --query 'StackResources[].[LogicalResourceId,ResourceType,PhysicalResourceId]' --output table
```
Terraform：`terraform state list`、`terraform state show <addr>`（只讀 state，不要 plan/apply）。

API Gateway 的 metric 維度需要名稱或 ID：
```bash
aws apigateway get-rest-apis --query 'items[].[id,name]'       # REST：metric 用 ApiName
aws apigatewayv2 get-apis --query 'Items[].[ApiId,Name]'       # HTTP/WebSocket：metric 用 ApiId
aws apigateway get-stage --rest-api-id <id> --stage-name <stage> \
  --query 'methodSettings'                                     # 檢查是否開了 detailed metrics
```

## Metric 對照表
| 服務 | Namespace | 維度 | Metric（統計） | 用途 |
|---|---|---|---|---|
| API GW REST | `AWS/ApiGateway` | `ApiName`, `Stage` | `Count`(Sum)、`4XXError`、`5XXError`、`Latency`(p99) | 入口總請求數 |
| API GW REST 分路由 | `AWS/ApiGateway` | `ApiName`, `Stage`, `Resource`, `Method` | `Count`(Sum) | **只有開了 detailed metrics 才有** |
| API GW HTTP | `AWS/ApiGateway` | `ApiId`, `Stage`（分路由加 `Route`） | `Count`(Sum)、`DataProcessed` | 入口請求數 |
| Kinesis | `AWS/Kinesis` | `StreamName` | `IncomingRecords`、`IncomingBytes`(Sum)、`GetRecords.IteratorAgeMilliseconds`(Max)、`WriteProvisionedThroughputExceeded` | 寫入量、平均 payload、消費延遲 |
| Lambda | `AWS/Lambda` | `FunctionName` | `Invocations`(Sum)、`Duration`(Average, p99)、`Errors`、`Throttles`、`ConcurrentExecutions`(Max) | 呼叫次數、執行時間 |
| DynamoDB | `AWS/DynamoDB` | `TableName` | `ConsumedWriteCapacityUnits`、`ConsumedReadCapacityUnits`(Sum)、`ThrottledRequests` | 實際 WRU/RRU |
| S3（每日） | `AWS/S3` | `BucketName`, `StorageType=StandardStorage` | `BucketSizeBytes`(Average) | 儲存量 |
| S3（每日） | `AWS/S3` | `BucketName`, `StorageType=AllStorageTypes` | `NumberOfObjects`(Average) | 物件數 |
| S3 請求 | `AWS/S3` | `BucketName`, `FilterId` | `PutRequests`、`GetRequests` | **需另外開 request metrics（付費）**；沒開就從寫入的 Lambda 推算 |
| SQS | `AWS/SQS` | `QueueName` | `NumberOfMessagesSent`、`NumberOfMessagesReceived` | 佇列量 |
| CloudWatch Logs | `AWS/Logs` | `LogGroupName` | `IncomingBytes`(Sum) | log 寫入量 |

## 查詢方式
CloudWatch 資料保留：1 分鐘粒度 15 天、5 分鐘 63 天、1 小時 455 天。GetMetricData 每 1,000 個 metric 約 $0.01，可以忽略。

產生時間範圍：
```bash
python3 -c "import datetime as d;n=d.datetime.now(d.timezone.utc).replace(microsecond=0);print((n-d.timedelta(days=30)).isoformat(), n.isoformat())"
```

一次抓多個 metric（把 queries 寫成 JSON 檔放在 scratchpad）：
```json
[
  {"Id":"apicount","MetricStat":{"Metric":{"Namespace":"AWS/ApiGateway","MetricName":"Count",
    "Dimensions":[{"Name":"ApiName","Value":"<api-name>"},{"Name":"Stage","Value":"<stage>"}]},
    "Period":86400,"Stat":"Sum"}},
  {"Id":"krec","MetricStat":{"Metric":{"Namespace":"AWS/Kinesis","MetricName":"IncomingRecords",
    "Dimensions":[{"Name":"StreamName","Value":"<stream>"}]},"Period":86400,"Stat":"Sum"}},
  {"Id":"kbytes","MetricStat":{"Metric":{"Namespace":"AWS/Kinesis","MetricName":"IncomingBytes",
    "Dimensions":[{"Name":"StreamName","Value":"<stream>"}]},"Period":86400,"Stat":"Sum"}},
  {"Id":"statsinv","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"Invocations",
    "Dimensions":[{"Name":"FunctionName","Value":"<stats-fn>"}]},"Period":86400,"Stat":"Sum"}},
  {"Id":"statsdur","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"Duration",
    "Dimensions":[{"Name":"FunctionName","Value":"<stats-fn>"}]},"Period":86400,"Stat":"p99"}}
]
```
```bash
aws cloudwatch get-metric-data --metric-data-queries file://<queries.json> \
  --start-time <start> --end-time <end> --output json > <scratchpad>/metrics-30d.json
```
- 月總量 / 日平均：`Period: 86400`、`Stat: Sum`，範圍 30 天。
- 尖峰 TPS：`Period: 60`、`Stat: Sum`，範圍 14 天，取最大值 ÷ 60；p99 分鐘同理。
- 成長：`Period: 86400`，範圍 90 天，依月份加總。
- 列出可用維度（找 Resource/Method 或確認名稱）：
  `aws cloudwatch list-metrics --namespace AWS/ApiGateway --dimensions Name=ApiName,Value=<api-name>`

## Log 量拆分
目的：把每個 log group 的寫入量拆成「每次呼叫」與「每筆資料 / 每個請求」兩部分，因為兩者隨流量成長的速度不同。
1. 抓最近 30 天的每日資料：log group 的 `IncomingBytes`、對應函式的 `Invocations`、處理筆數（串流 consumer 用 Kinesis `IncomingRecords`；API 後端的函式，每次呼叫就是一個請求）。
2. 用 Python 對每日資料做最小平方法：`bytes_day ≈ a × invocations_day + b × items_day`，`a` 為每次呼叫的 bytes，`b` 為每筆的 bytes。
3. 每天的批次大小差異太小、無法拆分時（兩個變數幾乎成比例），改用程式碼估算：每次呼叫約 300–450 bytes（START/END/REPORT），加上程式中每批 `print` 的長度；剩下的歸到每筆資料。並把 `split_method` 標為 `code-estimate`。
4. 錯誤 log 要另外看：`Errors` 為 0 的期間，錯誤 log 不會出現在 `IncomingBytes` 中。

## 非 metric 的資料
```bash
aws dynamodb describe-table --table-name <table> \
  --query 'Table.[ItemCount,TableSizeBytes,BillingModeSummary,StreamSpecification]'   # 約每 6 小時更新
aws lambda get-function-configuration --function-name <fn> \
  --query '[MemorySize,Timeout,Architectures]'
aws kinesis describe-stream-summary --stream-name <stream>
aws logs describe-log-groups --log-group-name-prefix <prefix> \
  --query 'logGroups[].[logGroupName,storedBytes,retentionInDays]'
```
平均 item 大小 = `TableSizeBytes ÷ ItemCount`；平均 payload = `IncomingBytes ÷ IncomingRecords`。

## 需要先問使用者的查詢（會產生費用）
Lambda 實際記憶體用量要用 Logs Insights，費用為每 GB 掃描量 0.005 USD：
```bash
aws logs start-query --log-group-name /aws/lambda/<fn> --start-time <epoch> --end-time <epoch> \
  --query-string 'filter @type="REPORT" | stats max(@maxMemoryUsed/1e6) as maxMB, avg(@billedDuration) as avgMs, count(*) as n'
aws logs get-query-results --query-id <id>
```
先用 `describe-log-groups` 的 `storedBytes` 估算掃描量與費用，取得同意後再執行。

## 已知限制
- REST API 沒開 detailed metrics 時，無法拆分路由：寫入用 Kinesis `IncomingRecords`，讀取用查詢 Lambda 的 `Invocations` 推算。建議開啟時要說明費用：每個 method × stage 約多 7 個 metric，每個每月約 0.30 USD。
- Kinesis shard-level metrics、S3 request metrics 同樣要付費，建議開啟前要說明。
- 每個 key（例如 `ad_id`）的分布沒有 metric，需要使用者提供，或在使用者同意後抽樣查詢。
- S3 PUT 次數沒有開 request metrics 時，用寫入 S3 的 Lambda 處理筆數推算。
