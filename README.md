# infra-cost-review

用 Claude Code skill 評估 AWS 基礎架構成本的一組 skill。

| Skill | 用途 |
|---|---|
| [`infra-cost-review`](skills/infra-cost-review/SKILL.md) | 讀取 IaC（CloudFormation / SAM / Serverless Framework / Terraform / CDK）與 handler 程式碼，計算寫入與查詢路徑的每月、每日成本，產出 HTML 報告。新系統用定價計算；已上線系統以實際帳單與流量為基準，推算流量成長後增加的費用。 |
| [`infra-billing`](skills/infra-billing/SKILL.md) | 用 AWS Cost Explorer（唯讀）抓實際帳單，拆到服務 × 計費項目，整理成「帳單輪廓」。 |
| [`infra-traffic-metrics`](skills/infra-traffic-metrics/SKILL.md) | 用 AWS CloudWatch（唯讀）抓實際流量：請求量、尖峰 TPS、執行時間、儲存成長，整理成「流量輪廓」。 |

`infra-cost-review` 會在需要時呼叫另外兩個 skill，建議三個一起安裝。

## 安裝

專案層級（只在該專案可用）：

```bash
git clone https://github.com/hjoru/infra-cost-review.git
mkdir -p <你的專案>/.claude/skills
cp -R infra-cost-review/skills/* <你的專案>/.claude/skills/
```

使用者層級（所有專案可用）：

```bash
mkdir -p ~/.claude/skills
cp -R infra-cost-review/skills/* ~/.claude/skills/
```

## 使用

在 Claude Code 中輸入 `/infra-cost-review`，或直接說「評估這個架構的成本」。

- 預設區域 us-east-1；單價可用內建的 `references/pricing.md`，或改用 MCP 抓最新價格。
- `infra-billing` 與 `infra-traffic-metrics` 優先使用 AWS MCP server（`run_script` / `call_boto3`）查詢；未連線時可在 Claude Code 執行 `/mcp` 連線，不連線則改用本機 AWS CLI 憑證。
- Cost Explorer API 每次請求 0.01 USD（MCP 與 CLI 都一樣），執行前會先詢問。
- Azure 的 references 尚未完成。
