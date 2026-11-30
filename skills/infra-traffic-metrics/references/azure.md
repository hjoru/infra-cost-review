# Azure 流量 metrics（尚未完成）

> 狀態：骨架，尚未在實際環境驗證。以下 metric 名稱是依模型知識整理，第一次使用時請用
> `az monitor metrics list-definitions --resource <id>` 確認名稱與可用的 aggregation，再更新本檔。
> 擴充時請沿用與 `aws.md` 相同的章節：前置檢查 / 定位資源 / Metric 對照表 / 查詢方式 / 非 metric 的資料 / 需要先問使用者的查詢 / 已知限制。

## 前置檢查
```bash
az version
az account show --query '{subscription:name, id:id, tenant:tenantId}'
```

## 定位資源
```bash
az resource list --resource-group <rg> --query '[].[name,type,id]' --output table
```
Bicep / ARM：從部署紀錄取得資源 ID（`az deployment group show -g <rg> -n <deployment>`）。
Terraform：`terraform state show <addr>` 取得 `id`。

## Metric 對照表（待驗證）
| 服務 | Metric | Aggregation | 對應 AWS 概念 |
|---|---|---|---|
| API Management | `Requests` | Total | API Gateway `Count` |
| Functions | `FunctionExecutionCount`、`FunctionExecutionUnits` | Total | Lambda `Invocations`、GB-秒 |
| Event Hubs | `IncomingMessages`、`IncomingBytes` | Total | Kinesis `IncomingRecords`、`IncomingBytes` |
| Cosmos DB | `TotalRequestUnits`、`TotalRequests` | Total | DynamoDB consumed capacity |
| Storage Account | `Transactions`、`UsedCapacity` | Total / Average | S3 請求數、儲存量 |
| Service Bus | `IncomingMessages` | Total | SQS |
| Log Analytics | 用 `Usage` table 查詢 ingest 量 | — | CloudWatch Logs `IncomingBytes` |

## 查詢方式
```bash
az monitor metrics list --resource <resource-id> --metric <metric> \
  --interval P1D --aggregation Total --start-time <ISO> --end-time <ISO> --output json
```
尖峰用 `--interval PT1M`。

## 非 metric 的資料
（待補：Cosmos DB 容器大小與文件數、Functions 方案與記憶體設定）

## 需要先問使用者的查詢（會產生費用）
（待補：Log Analytics / Application Insights 查詢的計費方式）

## 已知限制
（待補）
