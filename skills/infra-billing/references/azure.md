# Azure 帳單（Cost Management，尚未完成）

> 狀態：骨架，尚未在實際環境驗證。第一次使用時請確認指令與欄位名稱，再更新本檔。
> 擴充時請沿用 `aws.md` 的章節：前置檢查 / 確認 tag / 主要查詢 / 覆蓋率 / 常見計費項目對照 / 已知限制。

## 前置檢查
```bash
az account show --query '{subscription:name, id:id}'
```
需要訂閱或資源群組的 Cost Management Reader 權限。

## 主要查詢（待驗證）
透過 Cost Management Query API：
```bash
az rest --method post \
  --url "https://management.azure.com/subscriptions/<sub-id>/providers/Microsoft.CostManagement/query?api-version=2023-03-01" \
  --body @<scratchpad>/cost-query.json
```
`cost-query.json` 方向：`type: ActualCost`（或 `AmortizedCost`）、`timeframe: Custom`、依 `MeterCategory` 與 `Meter` 分組、用 tag 篩選、聚合 `Cost` 與 `UsageQuantity`。

## 確認 tag / 覆蓋率
（待補：Azure 的 tag 是否繼承到 resource group、沒有 tag 的費用如何查詢）

## 常見計費項目對照
（待補：API Management、Functions、Event Hubs、Cosmos DB、Storage 的 meter 名稱與成長驅動因素）

## 已知限制
（待補：API 速率限制、資料延遲）
