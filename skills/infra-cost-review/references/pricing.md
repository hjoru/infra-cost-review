# AWS 常用單價（us-east-1，On-Demand，不含 Free Tier）

> 基準日期：2026-11-30（以 Keenable 搜尋 aws.amazon.com 官方定價頁摘要核對；KMS API、資料傳出未核對）
> 來源：aws.amazon.com/{api-gateway,lambda,kinesis/data-streams,dynamodb,s3,cloudwatch}/pricing/
>
> 這個檔案是備援價格表。每次評估時會先問使用者是否直接使用本檔；選擇用 MCP 抓最新價格時，若與本檔有差異，再由使用者決定是否更新本檔。更新時要同時修改上面的基準日期與來源。其他區域不適用本表。

## API / 運算
| 服務 | 計費單位 | 單價 |
|---|---|---|
| API Gateway REST | 每百萬請求（前 333M） | $3.50 |
| API Gateway HTTP API | 每百萬請求（前 300M，每 512KB 為一次） | $1.00 |
| API Gateway WebSocket | 每百萬訊息 / 每百萬連線分鐘 | $1.00 / $0.25 |
| API Gateway cache | 0.5GB / 1.6GB 每小時 | $0.020 / $0.038 |
| Lambda 請求 | 每百萬次 | $0.20 |
| Lambda x86 | 每 GB-秒 | $0.0000166667 |
| Lambda arm64 | 每 GB-秒 | $0.0000133334 |
| Step Functions Standard | 每千次 state transition | $0.025 |
| Step Functions Express | 每百萬請求 + GB-秒 | $1.00 + $0.00001667 |
| EventBridge 自訂事件 | 每百萬 | $1.00 |

Free Tier：Lambda 每月 1M 請求 + 400K GB-秒（永久）；API GW REST 1M/月（前 12 個月）。

## 串流 / 佇列
| 服務 | 計費單位 | 單價 |
|---|---|---|
| Kinesis Data Streams provisioned | 每 shard-小時 | $0.015（≈ $10.95/月） |
| 　PUT payload unit | 每百萬單位（每 25KB 一單位） | $0.014 |
| 　延長保留（24h→7d） | 每 shard-小時 | $0.020 |
| 　Enhanced fan-out | 每 consumer-shard-小時 / 每 GB | $0.015 / $0.013 |
| Kinesis on-demand | 每 stream-小時 / 寫入 GB / 讀取 GB | $0.04 / $0.08 / $0.04 |
| Firehose direct put / KDS 來源 | 每 GB（每筆**取整到 5KB**） | $0.029 |
| 　格式轉換（Parquet/ORC） | 每 GB | $0.018 |
| SQS Standard / FIFO | 每百萬請求（每 64KB 一次） | $0.40 / $0.50 |
| SNS | 每百萬 publish | $0.50 |

限制：Kinesis 每 shard 寫入 1MB/s 或 1000 筆/s，讀取 2MB/s（所有標準 consumer 共用）。

## 資料庫 / 儲存
| 服務 | 計費單位 | 單價 |
|---|---|---|
| DynamoDB on-demand 寫入 | 每百萬 WRU（每 1KB 一 WRU） | $0.625 |
| DynamoDB on-demand 讀取 | 每百萬 RRU（強一致 4KB=1，最終一致 4KB=0.5） | $0.125 |
| DynamoDB provisioned | 每 WCU-小時 / 每 RCU-小時 | $0.00065 / $0.00013 |
| DynamoDB 儲存 | 每 GB-月（前 25GB 免費） | $0.25 |
| DynamoDB PITR | 每 GB-月 | $0.20 |
| DynamoDB Streams | 每 10 萬次讀取（Lambda trigger 免費） | $0.02 |
| GSI | 每個 GSI 寫入另計一次 WRU + 儲存 | — |
| S3 Standard 儲存 | 每 GB-月（前 50TB） | $0.023 |
| S3 PUT/COPY/POST/LIST | 每千次 | $0.005 |
| S3 GET/SELECT | 每千次 | $0.0004 |
| S3 → IA/Glacier lifecycle transition | 每千個物件 | $0.01–0.05 |
| Athena | 每 TB 掃描（最少 10MB/查詢） | $5.00 |

注意：DynamoDB item 大小包含 attribute 名稱；Query 的 RRU 依「讀到的資料總量」計，不是回傳量。

## 監控 / 安全
| 服務 | 計費單位 | 單價 |
|---|---|---|
| CloudWatch Logs ingest | 每 GB | $0.50 |
| CloudWatch Logs 儲存 | 每 GB-月 | $0.03 |
| CloudWatch Alarm（standard） | 每個/月（前 10 個免費） | $0.10 |
| CloudWatch 自訂 metric | 每個/月（前 10K 個） | $0.30 |
| CloudWatch Alarm（high-resolution） | 每個/月 | $0.30 |
| CloudWatch Dashboard | 每個/月（前 3 個免費） | $3.00 |
| CloudWatch API（GetMetricData / PutMetricData 等） | 每千個 metric 或每千次請求 | $0.01 |
| CloudWatch Logs Insights | 每 GB 掃描 | $0.005 |
| CloudWatch Logs ingest（Lambda 等服務送出的 vended log，Standard） | 每 GB：前 10TB / 次 20TB / 次 20TB / 超過 50TB | $0.50 / $0.25 / $0.10 / $0.05 |
| CloudWatch Logs Infrequent Access ingest（vended log） | 每 GB：前 10TB / 次 20TB / 次 20TB / 超過 50TB | $0.25 / $0.15 / $0.075 / $0.05 |
| API Gateway detailed metrics | 每個 method × stage 約 7 個自訂 metric | 依自訂 metric |
| Kinesis enhanced shard-level metrics | 每 shard × 啟用的 metric 數 | 依自訂 metric |
| KMS customer managed key | 每把/月 | $1.00 |
| KMS API | 每萬次 | $0.03 |
| Secrets Manager | 每個 secret/月 + 每萬次 API | $0.40 + $0.05 |

Free Tier：CloudWatch Logs 每月 5GB（寫入、保存、Logs Insights 掃描合計）；10 個 standard Alarm；3 個 Dashboard。

CloudWatch Logs 保存以壓縮後大小計費；Lambda 每次呼叫會自動寫入 START / END / REPORT 約 300–450 bytes。AWS 內建的基本 metrics（Lambda、Kinesis stream-level、API Gateway 基本）免費。

AWS managed key（`alias/aws/*`）無月費；S3 未啟用 Bucket Key 時每個物件操作都會打一次 KMS。

## 網路
| 項目 | 單價 |
|---|---|
| NAT Gateway | $0.045/小時（≈ $32.85/月/AZ）+ $0.045/GB 處理 |
| VPC Interface Endpoint | $0.01/小時/AZ + $0.01/GB |
| VPC Gateway Endpoint（S3、DynamoDB） | 免費 |
| 傳出到 Internet | 前 10TB $0.09/GB（每月前 100GB 免費） |
| 跨 AZ | 每方向 $0.01/GB |
| ALB | $0.0225/小時 + LCU $0.008/小時 |
