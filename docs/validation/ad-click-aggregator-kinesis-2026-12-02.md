# 驗證紀錄：ad-click-aggregator-kinesis（2026-12-02）

用 `infra-cost-review` 的新系統模式估算一個 CloudFormation 模板，再把估算拿去和兩樣東西比對：獨立重算的結果，以及 AWS Cost Explorer / CloudWatch 的實際數字。

## 評估條件

| 項目 | 內容 |
|---|---|
| 模板 | `ad-click-aggregator-kinesis.yaml`（CloudFormation）：API Gateway REST → Kinesis（1 shard）→ 2 個 Lambda consumer → DynamoDB / S3；查詢走 GET → API Gateway → Lambda → DynamoDB Query |
| 模式 | 新系統（估算） |
| 區域 / 環境 | us-east-1 / 只算 prod |
| 單價來源 | `references/pricing.md`（基準日期 2026-11-30） |
| 流量 | 預設情境：寫入 1M / 10M / 100M 事件/月；查詢是 dashboard 每分鐘刷新 100 個 ad_id（每日 144,000 次） |
| 查詢假設 | 固定資料量（N = 1 個月累積量），以及資料量逐月累積 |

報告的總額（第 1 個月）：

| 情境 | 合計：固定資料量 | 合計：資料量逐月累積（第 1 / 第 3 個月） |
|---|--:|--:|
| 1M 事件 | $74.07 | $60.70 / $116.86 |
| 10M 事件 | $412.57 | $277.40 / $840.14 |
| 100M 事件 | $3,798.92 | $2,445.30 / $8,072.64 |

## 1. 獨立重算

不用計算腳本裡的函式，直接用公式重算：

| 檢查項目 | 結果 |
|---|---|
| 模板設定（記憶體 256MB、Timeout 60 / 60 / 30 秒、BatchSize 100、batching window 5 秒、1 shard、log 保存 7 天、S3 90 天後刪除、DynamoDB on-demand 且沒有 TTL、3 個 Alarm） | 與報告一致 |
| 報告用的單價 | 與 pricing.md 一致 |
| 寫入第 1 個月（1M / 100M 事件） | $21.20 / $973.42，一致 |
| 查詢三個情境 × 固定資料量 / 逐月累積第 1 個月 / 逐月累積第 3 個月 | 一致 |
| 固定成本 $11.18/月（shard $10.80 + KMS $0.08 + Alarm $0.30） | 一致 |
| Free Tier 扣除（1M 事件、固定資料量） | 逐項加總 $9.53，一致 |
| 版面（段落與表頭順序、外部資源、評價性字眼、程式碼位置） | 符合 `references/report-format.md` |

**找到並修正的錯誤**：stats Lambda 達到 Timeout 上限的 N，報告原本寫約 599,400，正確值是 **536,400**。原本的算法只算了每筆 0.05 ms，漏掉每讀 1MB 一頁要多花的 15 ms。90 天內最大的 N 是 300,000，所以沒有任何金額因此改變。這個錯誤在當次的計算腳本裡，不在 skill 的檔案中。

## 2. 與 Cost Explorer / CloudWatch 實際數字比對

這個 stack 部署在 dev 環境（2026-11-29 建立），只在 2026-11-29 短時間送過一批 10,000 筆測試事件，所以報告的每月總額沒辦法直接比。這裡用當天的實際用量檢查兩件事：單價，以及「每筆事件產生多少用量」這些係數。

### 單價與每筆用量

| 項目 | 實際（2026-11-29） | 模型對同樣流量的估算 | 結果 |
|---|---|---|---|
| API Gateway 請求 | 10,013 次，$0.0350 | $3.50/百萬次 → $0.0350 | 一致 |
| Kinesis PUT payload unit | 10,000 個，$0.0001 | 1 筆 = 1 unit | 一致 |
| Kinesis shard-小時 | 13.54 小時 $0.2031；之後每日 24 小時 $0.36 | 每日 $0.36 | 一致 |
| DynamoDB WRU | 10,001，$0.0063 | 1 筆 = 1 WRU | 一致 |
| S3 PUT | 10,044 次，$0.0502 | 1 筆 = 1 次 | 一致（多出的 44 次是同帳號其他用途） |
| Lambda 呼叫次數 | processor 100 次、archiver 100 次 | 短時間大量寫入時每批 100 筆 → 各 100 次 | 一致 |
| Lambda GB-秒 | 130.17 | 實際執行時間 × 0.25GB = 129.6 | 一致 |
| DynamoDB RRU | 975.5（13 次查詢） | 用實際 item 大小代入公式，結果相符 | 一致 |
| Logs 寫入：archiver | 1.95MB | 1.95MB | 一致 |
| Logs 寫入：processor | 3.49MB | 3.65MB | 模型高 4% |

Lambda、Logs、KMS 當天在帳單上都是 $0，原因是帳號層級的 Free Tier 扣掉了，不是用量沒算到。

### 和實測有落差的估計值

| 估計值 | 報告用的值 | 實測 | 來源 |
|---|---|---|---|
| processor 每筆處理時間 | 8 ms | 約 17 ms | Lambda `Duration` 合計 171.3 秒 ÷ 10,000 筆 |
| archiver 每筆處理時間 | 20 ms | 約 34 ms | Lambda `Duration` 合計 340.0 秒 ÷ 10,000 筆 |
| DynamoDB item 大小 | 0.4KB | 330 B | `TableSizeBytes` 3,296,364 ÷ 10,000 筆 |
| stats 每次請求的 log | 3,500 B | 2,118 B | Logs `IncomingBytes` 27,528 ÷ 13 次 |

把這幾個值改成實測值後重算（其他假設不變）：

| 情境 | 合計：固定資料量（第 1 個月） | 合計：逐月累積（第 1 個月） | 合計：逐月累積（第 3 個月） |
|---|--:|--:|--:|
| 1M 事件 | $74.07 → $66.74 | $60.70 → $55.54 | $116.86 → $102.13 |
| 10M 事件 | $412.57 → $363.29 | $277.40 → $250.86 | $840.14 → $718.38 |
| 100M 事件 | $3,798.92 → $3,329.67 | $2,445.30 → $2,205.41 | $8,072.64 → $6,880.71 |

- 寫入：處理時間變長，每月約多 1%。
- 查詢：item 比假設小，所以 RRU 跟著變少，每月約低 14–17%。

### 比對的限制

- 只有一天、10,000 筆的測試，而且是短時間一次送進去。所以「每批 100 筆」的情況有驗到；流量平均分散時、一批不滿 100 筆的呼叫次數算法沒有驗到。
- 處理時間的實測值可能包含 cold start，樣本也只有 100 次呼叫。
- stats Lambda 只有 13 次查詢，平均 529 ms，比模型的約 136 ms 高。樣本太少，沒有拿來校正。
- KMS 請求（746 次）和資料傳出（0.0124GB）在帳單上分不出哪些屬於這個 stack。
- 這個帳號沒有用 cost allocation tag 分開，帳單裡混了其他區域的 DynamoDB、ARM Lambda 和既有的 S3 儲存。比對只挑了能對應到這個 stack 的項目。

## 資料來源

- Cost Explorer `GetCostAndUsage`：2026-11-28 至 2026-12-02，DAILY，依 `USAGE_TYPE` 分組（2026-12-01 之後為 estimated）。
- CloudWatch `GetMetricData`：AWS/Lambda `Invocations`、`Duration`；AWS/Kinesis `IncomingRecords`、`IncomingBytes`；AWS/Logs `IncomingBytes`；AWS/ApiGateway `Count`。
- DynamoDB `DescribeTable`：`ItemCount`、`TableSizeBytes`。
