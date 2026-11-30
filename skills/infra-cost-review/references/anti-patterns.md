# 成本反模式檢查清單

逐項比對模板與程式碼，命中時把放大倍數反映在報告的計算或容量段落（報告不列出程式碼位置）。

## 寫入放大
- [ ] **迴圈內逐筆呼叫 `put_object` / `put_item` / `send_message`**：每筆一次計費請求。改成每批一個 S3 物件（JSONL）、`batch_write_item`、`send_message_batch`，或改用 Firehose。
- [ ] **小物件大量寫入 S3**：S3 PUT $5/百萬 往往遠大於儲存費。
- [ ] **原始事件與彙總同時存兩份**：例如 S3 已存原始資料，DynamoDB 又逐筆存一份。DynamoDB 應存預聚合結果。
- [ ] **item > 1KB**：DynamoDB WRU 依 1KB 取整；長 attribute 名稱、`indent=2` 的 JSON、冗餘 metadata 都會增加大小。
- [ ] **GSI 數量**：每個 GSI 讓寫入費用再加一倍。
- [ ] **Firehose 小 record**：每筆取整 5KB，200 bytes 的事件實際被算 25 倍。
- [ ] **API 一請求一事件**：client 可批次化（Kinesis `PutRecords`、批次 endpoint）。

## 讀取放大（最容易被忽略）
- [ ] **Query 讀整個 partition 再在程式內過濾**：日期等條件沒放進 `KeyConditionExpression`，RRU 依讀取量計。
- [ ] **`FilterExpression` / `Scan`**：過濾在讀取之後，費用不會減少。
- [ ] **統計 API 每次即時從原始事件計算**：成本 ∝ 累積資料量，會逐月上升，最後撞 timeout/OOM，但失敗的請求仍然計費。改成寫入時預聚合（`UpdateItem ADD`）、時間桶 sort key。
- [ ] **Dashboard 輪詢沒有快取**：用 API GW cache / CloudFront / 應用層快取。
- [ ] **強一致讀**（`ConsistentRead=True`）：沒有必要時費用加倍。
- [ ] **Athena 查詢未分區 / 用 JSON 而非 Parquet**：掃描量可差 10–100 倍。

## 累積型成本
- [ ] **DynamoDB 沒有 TTL**；S3 沒有 lifecycle；Log group 沒有 `RetentionInDays`（預設永久保存）。
- [ ] S3 versioning 開啟但沒有 noncurrent version expiration。
- [ ] 不同儲存的保留期不一致（例：S3 90 天但 DynamoDB 永久）。

## 固定成本陷阱
- [ ] **Lambda 放在 VPC 內並經由 NAT Gateway 存取 AWS 服務**：每個 AZ 約 $33/月，外加 $0.045/GB。改用 Gateway Endpoint（S3/DynamoDB 免費）。
- [ ] 低流量卻用 Kinesis on-demand（約 $29/月起），或 shard 數超過需求。
- [ ] Kinesis 延長保留期（每 shard 每月 +$14.6）。
- [ ] 每個環境（dev/staging/prod）都有完整的固定成本資源。
- [ ] KMS customer managed key（每把 $1/月）＋ S3 未開啟 Bucket Key。
- [ ] RDS/ElastiCache/OpenSearch 在非 prod 環境 24 小時運行。

## 服務等級選擇
- [ ] API Gateway REST 只用到基本功能 → HTTP API 便宜約 71%（HTTP API 支援 Kinesis/SQS/EventBridge 等 AWS service integration）。
- [ ] Lambda x86 → arm64，便宜約 20%。
- [ ] Lambda 記憶體設定：I/O-bound 函式記憶體過大；CPU-bound 函式記憶體過小反而更貴。
- [ ] Step Functions Standard 用在高頻短流程 → Express。
- [ ] 穩定高流量的 DynamoDB on-demand → provisioned + auto scaling（可省約 50–70%）。

## 可觀測性
- [ ] **每筆 record 都 `print` 完整 payload**：Logs ingest $0.50/GB，高流量時可能超過運算費。
- [ ] 高 cardinality 的自訂 metric（每個 user/ad 一個 metric）。
- [ ] X-Ray 100% 取樣。
- [ ] **每個請求都把整個 event / request 印出來**：API Gateway event 約 2–4KB，讀取量大時 log 費用可能超過運算費。
- [ ] **失敗時印出整筆 record**：平常看不出來，流量成長到開始 timeout / OOM / throttle 時 log 量會暴增。
- [ ] 只算每筆資料的 log，漏掉每次呼叫自動寫入的 START / END / REPORT（約 300–450 bytes / 次）。
- [ ] 開啟 API Gateway detailed metrics：每個 method × stage 約多 7 個 metric，依自訂 metric 收費。
- [ ] 開啟 Kinesis enhanced shard-level metrics：依 shard 數 × metric 數，按自訂 metric 收費。
- [ ] Lambda Insights / Container Insights：另外收費。
- [ ] 每次呼叫都用 `PutMetricData` 送 metric：有 API 請求費；改用 EMF（計入 log 寫入費）或批次送出。
- [ ] Dashboard 數量過多（每個每月約 3 USD，前 3 個免費）。
- [ ] 排程用 Logs Insights 查詢大量 log：依掃描量計費，會隨 log 量增加。

## 吞吐量 / 可靠性（失敗也會計費）
- [ ] Stream consumer 逐筆同步 I/O：吞吐 ≈ BatchSize / 批次處理時間；調高 `ParallelizationFactor`（Kinesis 不另收費）或改用批次寫入。
- [ ] Lambda timeout 超過 API GW 的 29 秒整合上限，多出的時間只會白付錢。
- [ ] 重試會造成重複寫入（例：用 `uuid4()` 當 key，retry 時產生重複 item），付了費用卻得到錯誤資料。
- [ ] Hot partition key（例：單一熱門 `ad_id`）造成 throttle 與重試。
