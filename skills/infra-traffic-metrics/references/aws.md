# AWS 流量 metrics

所有查詢都是唯讀。`<...>` 為需要替換的值。

## 執行方式：AWS MCP 優先，CLI 備援
1. **AWS MCP（優先）**：使用 AWS MCP server 的 `run_script` 工具（例如 `mcp__claude_ai_AWS_MCP__aws___run_script`；工具尚未載入時先用 ToolSearch 載入）。它在沙盒中執行 Python，用 `call_boto3` 呼叫 AWS API：
   ```python
   r = await call_boto3(service_name="cloudwatch", operation_name="GetMetricData",
                        region_name="<region>", params={...})
   ```
   - `operation_name` 用 PascalCase 的 API 名稱（`GetMetricData`，不是 `get_metric_data`）。
   - 結果會自動分頁；同一個 API 只呼叫一次。多個查詢用 `asyncio.gather(..., return_exceptions=True)` 並行。
   - 腳本最後要設定 `result = {...}`，並以 `result` 單獨一行結尾。回應中的 `api_calls` 要檢查，確認 API 真的執行過再採用結果。
   - `datetime`、`json`、`statistics`、`math`、`collections` 已預先 import。
   - 沙盒**不能寫本機檔案**：在腳本內先彙總（日總量、尖峰、平均、迴歸），只回傳需要的數字；原始資料需要保存時，由 Claude 把回傳結果用 Write 存到 scratchpad。
   - 只能呼叫 `Get*`、`Describe*`、`List*`，以及需要使用者同意的 Logs Insights `StartQuery` / `GetQueryResults`。
2. **CLI（備援）**：MCP 未連線（例如回傳「needs to be connected」）或抓取失敗時，告訴使用者可以執行 `/mcp` 連線；使用者不連線時才改用本檔最後的「CLI 備援指令」，並在報告中註明資料來源為 CLI。

## 前置檢查
```python
ident = await call_boto3(service_name="sts", operation_name="GetCallerIdentity")
result = {"account": ident["Account"], "arn": ident["Arn"]}
result
```
區域以 IaC 為準；IaC 沒指定時問使用者，不要猜。把 Account、ARN 與 Region 顯示給使用者確認。MCP 的身分可能與本機 CLI 不同，兩者都用過時要分別確認。

## 定位資源
CloudFormation / SAM / Serverless Framework（同一個腳本中完成）：
```python
REGION = "<region>"
stacks = await call_boto3(service_name="cloudformation", operation_name="ListStacks", region_name=REGION,
                          params={"StackStatusFilter": ["CREATE_COMPLETE", "UPDATE_COMPLETE"]})
res = await call_boto3(service_name="cloudformation", operation_name="DescribeStackResources", region_name=REGION,
                       params={"StackName": "<stack>"})
apis = await call_boto3(service_name="apigateway", operation_name="GetRestApis", region_name=REGION)
result = {
  "stacks": [s["StackName"] for s in stacks["StackSummaries"]],
  "resources": [(r["LogicalResourceId"], r["ResourceType"], r["PhysicalResourceId"]) for r in res["StackResources"]],
  "rest_apis": [(a["id"], a["name"]) for a in apis["items"]],   # REST：metric 用 ApiName
}
result
```
- HTTP / WebSocket API：`apigatewayv2` / `GetApis`（metric 用 `ApiId`）。
- 檢查是否開了 detailed metrics：`apigateway` / `GetStage`（`restApiId`、`stageName`），看 `methodSettings`。
- Terraform：在本機執行 `terraform state list`、`terraform state show <addr>`（只讀 state，不要 plan/apply）。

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

一個腳本同時抓 30 天每日量、14 天每分鐘尖峰、90 天成長，並在沙盒內彙總：
```python
REGION = "<region>"
now = datetime.datetime.now(datetime.timezone.utc).replace(second=0, microsecond=0)

def q(id, ns, name, dims, stat, period):
    return {"Id": id, "MetricStat": {"Metric": {"Namespace": ns, "MetricName": name,
            "Dimensions": [{"Name": k, "Value": v} for k, v in dims.items()]},
            "Period": period, "Stat": stat}}

METRICS = [  # (id, namespace, metric, dims, stat)
  ("apicount", "AWS/ApiGateway", "Count", {"ApiName": "<api-name>", "Stage": "<stage>"}, "Sum"),
  ("krec", "AWS/Kinesis", "IncomingRecords", {"StreamName": "<stream>"}, "Sum"),
  ("kbytes", "AWS/Kinesis", "IncomingBytes", {"StreamName": "<stream>"}, "Sum"),
  ("statsinv", "AWS/Lambda", "Invocations", {"FunctionName": "<stats-fn>"}, "Sum"),
  ("statsdur", "AWS/Lambda", "Duration", {"FunctionName": "<stats-fn>"}, "p99"),
  ("loginc", "AWS/Logs", "IncomingBytes", {"LogGroupName": "/aws/lambda/<fn>"}, "Sum"),
]

async def fetch(days, period, stat_override=None):
    return await call_boto3(service_name="cloudwatch", operation_name="GetMetricData", region_name=REGION,
        params={"StartTime": now - datetime.timedelta(days=days), "EndTime": now, "ScanBy": "TimestampAscending",
                "MetricDataQueries": [q(i, ns, m, d, stat_override or s, period) for i, ns, m, d, s in METRICS]})

daily, minute, growth = await asyncio.gather(fetch(30, 86400), fetch(14, 60), fetch(90, 86400), return_exceptions=True)

def series(resp):
    return {r["Id"]: list(zip([t.isoformat() if hasattr(t, "isoformat") else t for t in r["Timestamps"]], r["Values"]))
            for r in resp["MetricDataResults"]}

d, m, g = series(daily), series(minute), series(growth)
summary = {}
for k, v in d.items():
    vals = [x for _, x in v]
    mins = sorted(x for _, x in m.get(k, []))
    summary[k] = {
        "days_with_data": len(vals), "total_30d": sum(vals), "daily_avg": sum(vals) / 30,
        "daily_max": max(vals, default=0),
        "peak_per_sec": (mins[-1] / 60) if mins else None,
        "p99_minute_per_sec": (mins[int(len(mins) * 0.99) - 1] / 60) if mins else None,
    }
monthly = collections.defaultdict(lambda: collections.defaultdict(float))
for k, v in g.items():
    for t, x in v:
        monthly[k][t[:7]] += x
result = {"summary": summary, "daily": d, "growth": {k: dict(v) for k, v in monthly.items()}}
result
```
- 月總量 / 日平均：`Period: 86400`、`Stat: Sum`，範圍 30 天。
- 尖峰 TPS：`Period: 60`、`Stat: Sum`，範圍 14 天，取最大值 ÷ 60；p99 分鐘同理。`Duration` 這類非 Sum 的 metric，尖峰欄位不適用，忽略即可。
- 成長：`Period: 86400`，範圍 90 天，依月份加總。
- 列出可用維度（找 Resource/Method 或確認名稱）：`cloudwatch` / `ListMetrics`，params `{"Namespace": "AWS/ApiGateway", "Dimensions": [{"Name": "ApiName", "Value": "<api-name>"}]}`。
- 回傳資料過大時，只回傳 `summary` 與 `growth`，每日序列只回傳 log 拆分需要的那幾個 metric。

## Log 量拆分
目的：把每個 log group 的寫入量拆成「每次呼叫」與「每筆資料 / 每個請求」兩部分，因為兩者隨流量成長的速度不同。
1. 抓最近 30 天的每日資料：log group 的 `IncomingBytes`、對應函式的 `Invocations`、處理筆數（串流 consumer 用 Kinesis `IncomingRecords`；API 後端的函式，每次呼叫就是一個請求）。
2. 在同一個 MCP 腳本內對每日資料做最小平方法：`bytes_day ≈ a × invocations_day + b × items_day`，`a` 為每次呼叫的 bytes，`b` 為每筆的 bytes：
   ```python
   # x1 = 每日 invocations, x2 = 每日 items, y = 每日 IncomingBytes（同一天對齊）
   s11 = sum(a*a for a in x1); s22 = sum(b*b for b in x2); s12 = sum(a*b for a, b in zip(x1, x2))
   s1y = sum(a*c for a, c in zip(x1, y)); s2y = sum(b*c for b, c in zip(x2, y))
   det = s11 * s22 - s12 * s12
   corr = s12 / math.sqrt(s11 * s22) if s11 and s22 else 1
   split = None if abs(det) < 1e-9 or corr > 0.999 else {"per_invocation": (s1y*s22 - s2y*s12) / det, "per_item": (s2y*s11 - s1y*s12) / det}
   ```
3. 每天的批次大小差異太小、無法拆分時（`split` 為 `None`，或得到負值），改用程式碼估算：每次呼叫約 300–450 bytes（START/END/REPORT），加上程式中每批 `print` 的長度；剩下的歸到每筆資料。並把 `split_method` 標為 `code-estimate`。
4. 錯誤 log 要另外看：`Errors` 為 0 的期間，錯誤 log 不會出現在 `IncomingBytes` 中。

## 非 metric 的資料
```python
REGION = "<region>"
tbl, fn, ks, lg = await asyncio.gather(
  call_boto3(service_name="dynamodb", operation_name="DescribeTable", region_name=REGION, params={"TableName": "<table>"}),
  call_boto3(service_name="lambda", operation_name="GetFunctionConfiguration", region_name=REGION, params={"FunctionName": "<fn>"}),
  call_boto3(service_name="kinesis", operation_name="DescribeStreamSummary", region_name=REGION, params={"StreamName": "<stream>"}),
  call_boto3(service_name="logs", operation_name="DescribeLogGroups", region_name=REGION, params={"logGroupNamePrefix": "<prefix>"}),
  return_exceptions=True)
t = tbl["Table"]
result = {
  "table": {k: t.get(k) for k in ("ItemCount", "TableSizeBytes", "BillingModeSummary", "StreamSpecification")},  # 約每 6 小時更新
  "function": {k: fn.get(k) for k in ("MemorySize", "Timeout", "Architectures")},
  "stream": ks["StreamDescriptionSummary"],
  "log_groups": [(g["logGroupName"], g.get("storedBytes"), g.get("retentionInDays")) for g in lg["logGroups"]],
}
result
```
平均 item 大小 = `TableSizeBytes ÷ ItemCount`；平均 payload = `IncomingBytes ÷ IncomingRecords`。

## 需要先問使用者的查詢（會產生費用）
Lambda 實際記憶體用量要用 Logs Insights，費用為每 GB 掃描量 0.005 USD。先用 `DescribeLogGroups` 的 `storedBytes` 估算掃描量與費用，取得同意後再執行：
```python
REGION = "<region>"
start = await call_boto3(service_name="logs", operation_name="StartQuery", region_name=REGION, params={
  "logGroupName": "/aws/lambda/<fn>", "startTime": <epoch>, "endTime": <epoch>,
  "queryString": 'filter @type="REPORT" | stats max(@maxMemoryUsed/1e6) as maxMB, avg(@billedDuration) as avgMs, count(*) as n'})
for _ in range(30):
    r = await call_boto3(service_name="logs", operation_name="GetQueryResults", region_name=REGION, params={"queryId": start["queryId"]})
    if r["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
        break
    await asyncio.sleep(2)
result = {"status": r["status"], "results": r.get("results"), "statistics": r.get("statistics")}
result
```

## 已知限制
- REST API 沒開 detailed metrics 時，無法拆分路由：寫入用 Kinesis `IncomingRecords`，讀取用查詢 Lambda 的 `Invocations` 推算。建議開啟時要說明費用：每個 method × stage 約多 7 個 metric，每個每月約 0.30 USD。
- Kinesis shard-level metrics、S3 request metrics 同樣要付費，建議開啟前要說明。
- 每個 key（例如 `ad_id`）的分布沒有 metric，需要使用者提供，或在使用者同意後抽樣查詢。
- S3 PUT 次數沒有開 request metrics 時，用寫入 S3 的 Lambda 處理筆數推算。
- MCP 單次回傳有大小限制：每分鐘粒度的 14 天序列（約 20,000 點/metric）不要原樣回傳，在沙盒內算完尖峰再回傳。

## CLI 備援指令
只在 AWS MCP 不可用、且使用者不連線時使用。查詢內容與上方相同。
```bash
aws --version
aws sts get-caller-identity
aws configure get region
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE --query 'StackSummaries[].StackName'
aws cloudformation describe-stack-resources --stack-name <stack> \
  --query 'StackResources[].[LogicalResourceId,ResourceType,PhysicalResourceId]' --output table
aws apigateway get-rest-apis --query 'items[].[id,name]'
aws apigateway get-stage --rest-api-id <id> --stage-name <stage> --query 'methodSettings'
# queries.json 為 MetricDataQueries 陣列（格式同上方 q()）
aws cloudwatch get-metric-data --metric-data-queries file://<queries.json> \
  --start-time <start> --end-time <end> --output json > <scratchpad>/metrics-30d.json
aws dynamodb describe-table --table-name <table> --query 'Table.[ItemCount,TableSizeBytes,BillingModeSummary,StreamSpecification]'
aws lambda get-function-configuration --function-name <fn> --query '[MemorySize,Timeout,Architectures]'
aws kinesis describe-stream-summary --stream-name <stream>
aws logs describe-log-groups --log-group-name-prefix <prefix> --query 'logGroups[].[logGroupName,storedBytes,retentionInDays]'
aws logs start-query --log-group-name /aws/lambda/<fn> --start-time <epoch> --end-time <epoch> --query-string '<同上>'
aws logs get-query-results --query-id <id>
```
時間範圍用 Python 產生 UTC ISO 時間（macOS 與 Linux 的 `date` 參數不同）：
```bash
python3 -c "import datetime as d;n=d.datetime.now(d.timezone.utc).replace(microsecond=0);print((n-d.timedelta(days=30)).isoformat(), n.isoformat())"
```
CLI 取得的 JSON 存到 scratchpad，再用本機 Python 彙總。
