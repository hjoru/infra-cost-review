---
name: infra-billing
description: 從雲端帳單服務（AWS Cost Explorer；Azure Cost Management 待擴充）抓取既有系統的實際費用，依服務與計費項目（usage type）拆出金額、用量與實際單價，整理成標準「帳單輪廓」，供 infra-cost-review 依流量成長推算費用。當使用者要求「抓帳單」、「看實際花多少」、「這個系統上個月多少錢」、「用帳單估成本」時使用。
---

# Infra 帳單擷取

目標：只用**唯讀**查詢，抓出「這個系統」實際花了多少錢，並拆到計費項目層級（金額 + 用量 + 單位），讓之後可以算出實際單價、判斷哪些費用會隨流量成長。

各雲端的指令放在 references，依偵測到的供應商讀取：
- `references/aws.md` — AWS Cost Explorer
- `references/azure.md` — Azure Cost Management（尚未完成）

新增其他雲端時，新增 `references/<provider>.md`，沿用 aws.md 的章節結構。

## 安全與費用規則
- **只能執行唯讀查詢。** 不得啟用 cost allocation tag、不得修改 Cost Explorer 設定、不得建立 budget 或報表；需要時只能建議使用者自己做。
- 帳單 API 可能收費（AWS Cost Explorer API 每次請求 0.01 USD，分頁每頁都算）。開始前先告知預計呼叫次數，取得同意。
- 查詢前顯示帳號或訂閱，跟使用者確認。
- **優先使用雲端供應商的 MCP**（AWS：AWS MCP server 的 `run_script`，見 references 的「執行方式」）。未連線時告訴使用者執行 `/mcp` 連線；使用者不連線或 MCP 抓取失敗時，才改用 CLI。報告中註明資料來源是 MCP 或 CLI。用 MCP 一樣要遵守上面的費用規則（Cost Explorer 每次請求照樣收費）。

## 流程

### 1. 決定如何把「這個系統」從帳單中分離出來
依序嘗試，並在報告中註明用了哪一種：
1. **Cost allocation tag**：從 IaC 找出資源共同的 tag（例如 `Application`、`Environment`），確認該 tag 已在帳單端啟用（見 references）。
2. **沒有可用的 tag**：用服務 + 區域 + 計費項目篩選。帳號內只有這個系統時準確；有其他系統時，要明確警告數字包含其他系統。
3. **資源層級資料**（若帳號有開）：可對應到個別資源，但通常只有最近 14 天。

同時查出**沒有 tag 的費用佔多少**，讓使用者知道覆蓋率。

### 2. 決定期間
- 預設：最近 **3 個完整月份**（看趨勢）＋本月至今（只當參考，不拿來推算）。
- 帳單資料通常延遲約 24 小時；tag 只從啟用之後開始生效，啟用前的月份用 tag 篩選會是 0。
- 系統上線不滿一個完整月份時，告知使用者資料不足，改用已有天數換算月費並標註。

### 3. 抓資料
依 references 的指令，以「服務 × 計費項目」分組，每一列都要有：金額、用量、用量單位。
- 同時抓「未折扣金額」與「折扣後的實際金額」（例如 AWS 的 `UnblendedCost` 與 `NetAmortizedCost`），兩者不同時代表有 Savings Plans、RI 或合約折扣。
- 用 MCP 時，在 MCP 腳本內用 Python 彙總，回傳整理後的列；把回傳結果存成 JSON 放在 scratchpad。用 CLI 時，結果存成 JSON 放在 scratchpad，用本機 Python 彙總。不要心算。

### 4. 整理與檢查
- **實際單價** = 金額 ÷ 用量（兩種金額各算一次）。
- **疑似 Free Tier 或階梯定價**：用量 > 0 但金額為 0，或實際單價明顯低於定價。標記出來，因為流量成長後的**邊際單價**會不同。
- 3 個月的趨勢：每個計費項目的月增率。
- 計費項目名稱在不同區域可能有不同前綴（例如 `USE1-`），比對時用後綴。

### 5. 輸出帳單輪廓
用使用者的語言輸出文字報告，同時寫成 YAML 存到 scratchpad，並告訴使用者完整路徑。

```yaml
provider: aws
account: "<帳號或訂閱>"
currency: USD
periods: ["<YYYY-MM>", "<YYYY-MM>", "<YYYY-MM>"]
isolation:
  method: tag            # tag | service-filter | resource-level
  filter: "<例：Application=AdClickAggregator>"
  untagged_cost_share: 0.0   # 沒有 tag 的費用佔比（用 tag 時）
discount_ratio: 1.0          # 折扣後金額 ÷ 未折扣金額
line_items:
  - service: ""
    usage_type: ""
    unit: ""
    monthly:              # 每個月份一筆
      "<YYYY-MM>": { quantity: 0, unblended: 0, net_amortized: 0 }
    effective_unit_price: 0   # 最近一個完整月份，未折扣
    free_tier_suspected: false
    mom_growth: 0.0           # 月增率
totals: { "<YYYY-MM>": 0 }
warnings: ["<tag 未啟用、資料不足、包含其他系統等>"]
```

文字報告依序：帳號與分離方式 → 各月總額 → 計費項目表（依金額排序）→ 疑似 Free Tier 或階梯定價的項目 → 覆蓋率與警告。

### 6. 交給成本評估
由 `infra-cost-review` 呼叫時，把帳單輪廓交回它的「已上線系統」流程使用。
