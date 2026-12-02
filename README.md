# infra-cost-review

用 Claude Code skill 評估 AWS 基礎架構成本的一組 skill。

| Skill | 用途 |
|---|---|
| [`infra-cost-review`](skills/infra-cost-review/SKILL.md) | 讀取 IaC 模板與 handler 程式碼，計算寫入與查詢路徑的每月、每日成本，產出 HTML 報告。新系統用定價計算；已上線系統以實際帳單與流量為基準，推算流量成長後增加的費用。 |
| [`infra-billing`](skills/infra-billing/SKILL.md) | 用 AWS Cost Explorer（唯讀）抓實際帳單，拆到服務 × 計費項目，整理成「帳單輪廓」。 |
| [`infra-traffic-metrics`](skills/infra-traffic-metrics/SKILL.md) | 用 AWS CloudWatch（唯讀）抓實際流量：請求量、尖峰 TPS、執行時間、儲存成長，整理成「流量輪廓」。 |

`infra-cost-review` 會在需要時呼叫另外兩個 skill，建議三個一起安裝。

## 報告範例

新系統模式產出的 HTML 報告開頭（每月與每日總額）。範例模板：API Gateway → Kinesis → Lambda → DynamoDB / S3，us-east-1，prod，金額為估算。

![infra-cost-review 報告範例](docs/report-sample.png)

## 驗證紀錄

| 日期 | 模板 | 內容 |
|---|---|---|
| 2026-12-02 | ad-click-aggregator-kinesis（CloudFormation） | [獨立重算，並與 Cost Explorer / CloudWatch 實際用量比對](docs/validation/ad-click-aggregator-kinesis-2026-12-02.md) |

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

- 目前只用 CloudFormation 模板（含 inline Lambda 程式碼）測試過；SAM、Serverless Framework、Terraform、CDK 尚未測試。
- 預設區域 us-east-1；單價可用內建的 `references/pricing.md`，或改用 MCP 抓最新價格。
- `infra-billing` 與 `infra-traffic-metrics` 優先使用 AWS MCP server（`run_script` / `call_boto3`）查詢；未連線時可在 Claude Code 執行 `/mcp` 連線，不連線則改用本機 AWS CLI 憑證。
- Cost Explorer API 每次請求 0.01 USD（MCP 與 CLI 都一樣），執行前會先詢問。
- Azure 的 references 尚未完成。

## 執行流程與會詢問的問題

執行 `/infra-cost-review` 時，Claude 會在以下時間點詢問你。每個問題都有選項，也可以選「Other」自行輸入。

### 1. 開始時：判斷模式
| 問題 | 選項 | 影響 |
|---|---|---|
| 這個架構已經上線了嗎？ | 新系統 / 已上線 / 已上線但帳單不足一個月 | 新系統用定價與假設流量計算；已上線以實際帳單與流量推算成長後增加的費用；帳單不足一個月時，有帳單的項目走已上線流程，缺資料的項目改用定價並標註 |

接著 Claude 會自行讀取 IaC 模板與 handler 程式碼，不需要回答。

### 2. 新系統
| 順序 | 問題 | 選項 | 影響 |
|---|---|---|---|
| 1 | 是否使用 pricing.md 的價格（基準日期：<日期>）？ | 使用 pricing.md / 用 MCP 抓最新價格 | pricing.md 速度快但可能不是最新；MCP 會讀 AWS 官方定價頁，較慢，可能需要登入驗證。區域不是 us-east-1 時不會問，直接用 MCP |
| 2 | 流量假設要用哪一種來源？ | 使用預設情境 / 我提供實際數字 / 從雲端 metrics 抓 | 預設情境 = 寫入 1M / 10M / 100M 事件/月，讀取 = dashboard 每分鐘刷新 100 個 key；提供實際數字時需要每月寫入量、讀取 QPS、key 數量、payload 大小；從 metrics 抓會執行 `infra-traffic-metrics` |
| 3 | 固定成本要算幾個環境？ | dev + staging + prod / 只算 prod | 固定成本（例如 Kinesis shard、Alarm）乘上環境數 |
| 4 | 要更新 references/pricing.md 嗎？（只在選 MCP 且價格有差異時） | 要更新 / 不需要 | 會先列出差異表；要更新時只改有差異的列，並更新檔頭的基準日期與來源 |

### 3. 已上線系統
| 順序 | 問題 | 影響 |
|---|---|---|
| 1 | 確認 AWS 帳號（`infra-billing`） | 查詢前顯示帳號，確認後才查詢 |
| 2 | 是否執行 Cost Explorer 查詢 | 每次 API 請求 0.01 USD，執行前先詢問 |
| 3 | 確認帳號、區域與環境（`infra-traffic-metrics`） | 成本評估通常要看 prod |
| 4 | 成長目標 | 成長倍數（×2 / ×5 / ×10 / 自訂或目標量）、各路徑是否分開設定（例如寫入 ×10、讀取 ×2）、推算月數（預設 3 個月） |
| 5 | 單價來源（需要定價時才問，例如帳單上還沒出現的項目或超出 Free Tier 的部分） | 同新系統第 1、4 題 |

### 4. 產出
- 報告存成單一 HTML 檔，預設在專案根目錄的 `cost-reports/<系統名稱>-<YYYY-MM-DD>.html`，版面固定（見 [`references/report-format.md`](skills/infra-cost-review/references/report-format.md)）。
- 對話中只回覆檔案路徑與每月 / 每日總額表。
- 計算用的 Python 腳本存在 scratchpad，修改假設後可以重跑。
