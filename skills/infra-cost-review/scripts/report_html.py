"""infra-cost-review 報告的 HTML 產生工具（固定版面，所有報告共用）。

用法（在計算腳本中）：
    import sys; sys.path.insert(0, "<skill 目錄>/scripts")
    from report_html import Report, money, num, pct

    rp = Report(title="<系統> 成本評估", tab_title="<系統> 成本")
    rp.meta([("模式", "新系統（估算）"), ("模板", "..."), ("區域", "us-east-1"),
             ("環境", "prod（1 個環境）"), ("日期", "YYYY-MM-DD"),
             ("單價來源", "..."), ("計算期間", "每月以 30 天計；不計 Free Tier（見第 N 節）")])
    rp.h2("每月與每日總額")
    rp.h3("寫入"); rp.table(head, rows)
    rp.note("…")            # 表格下方的灰色說明
    rp.bullets([...])       # 灰色條列說明
    rp.pre(ascii_diagram)   # 只有已上線系統用
    rp.save("cost-reports/<名稱>-<YYYY-MM-DD>.html")

table(head, rows)：
- 第一欄靠左，其餘靠右（數字）。
- 第一欄文字以「合計」開頭的列會以粗體與底色標示。
- 格子內容是 HTML 字串（可用 <sup>）；純文字請自行 html.escape。
"""
import html as _html

CSS = """
:root{--bg:#fbfbfa;--fg:#1d1d1b;--mut:#6b6b66;--line:#e2e1dc;--head:#f1f0ec;--acc:#2f5d8a;--tot:#f6f3ea;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#171716;--fg:#e9e8e3;--mut:#a3a29b;--line:#33322f;--head:#22211f;--acc:#8db4dc;--tot:#26241f;color-scheme:dark}}
body{background:var(--bg);color:var(--fg);font:14px/1.55 -apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC","Segoe UI",sans-serif;margin:0}
main{max-width:1180px;margin:0 auto;padding-inline:16px;padding-block:28px 64px}
h1{font-size:1.6rem;margin:0 0 .4rem}
h2{font-size:1.2rem;margin:2.4rem 0 .6rem;padding-bottom:.3rem;border-bottom:2px solid var(--acc)}
h3{font-size:1rem;margin:1.6rem 0 .4rem;color:var(--acc)}
.meta{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px;color:var(--mut);font-size:.9rem}
.meta b{color:var(--fg);font-weight:600}
.tw{overflow-x:auto;margin:.4rem 0 .6rem;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:5px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
th{background:var(--head);text-align:right;font-weight:600;font-size:.85rem}
th:first-child{text-align:left}
td.r{text-align:right}td.l{text-align:left}
tr.total td{background:var(--tot);font-weight:600}
tbody tr:last-child td{border-bottom:0}
p.note,ul.note{color:var(--mut);font-size:.85rem;margin:.3rem 0}
ul.note{padding-left:1.2rem}
pre{overflow-x:auto;background:var(--head);border:1px solid var(--line);border-radius:6px;padding:12px;font-size:.85rem;line-height:1.4}
"""


def money(x):
    """金額：0 → $0；小於 $0.01 → 4 位小數；其他 → 2 位小數加千分位。"""
    if x == 0:
        return "$0"
    if abs(x) < 0.01:
        return f"${x:,.4f}"
    return f"${x:,.2f}"


def num(x):
    return f"{x:,.0f}"


def pct(part, whole):
    return f"{part / whole * 100:.1f}%" if whole else "—"


class Report:
    def __init__(self, title, tab_title=None, lang="zh-Hant"):
        self.title, self.tab_title, self.lang = title, tab_title or title, lang
        self.parts = [f"<h1>{_html.escape(title)}</h1>"]

    def meta(self, pairs):
        cells = "".join(f"<span>{_html.escape(k)}</span><b>{v}</b>" for k, v in pairs)
        self.parts.append(f'<div class="meta">{cells}</div>')

    def h2(self, text):
        self.parts.append(f"<h2>{_html.escape(text)}</h2>")

    def h3(self, text):
        self.parts.append(f"<h3>{_html.escape(text)}</h3>")

    def note(self, text_html):
        self.parts.append(f'<p class="note">{text_html}</p>')

    def bullets(self, items_html):
        self.parts.append('<ul class="note">' + "".join(f"<li>{i}</li>" for i in items_html) + "</ul>")

    def pre(self, text):
        self.parts.append(f"<pre>{_html.escape(text)}</pre>")

    def table(self, head, rows):
        h = "".join(f"<th>{_html.escape(str(c))}</th>" for c in head)
        b = ""
        for r in rows:
            cls = ' class="total"' if str(r[0]).startswith("合計") else ""
            b += f"<tr{cls}>" + "".join(
                f'<td class="{"l" if i == 0 else "r"}">{c}</td>' for i, c in enumerate(r)) + "</tr>"
        self.parts.append(f'<div class="tw"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>')

    def html(self):
        return (f'<!doctype html><html lang="{self.lang}"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f"<title>{_html.escape(self.tab_title)}</title><style>{CSS}</style></head>"
                f"<body><main>{''.join(self.parts)}</main></body></html>")

    def save(self, path):
        import os
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.html())
        return path
