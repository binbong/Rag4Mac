# rag4mac.cli.query

命令行 RAG 问答：解析参数 → 检索/plan → 生成 → 写 trace。

与 `rag4mac/cli/query.py` 同步维护。注释规范见 [comment-style.md](../../comment-style.md)。

## 图例

- **入口方法** — 本模块对外 `def`
- **rag.core / trace.store** — 项目内模块
- **本文件子方法** — `query.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

## 约定

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

## 外部调用链路

调用方如何按顺序调用本模块公开方法。本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起。

### CLI `python -m rag4mac.cli` — 终端，一次性

```text
main
  →【跳过检索】 parse_direct_answer → plan_rag(force_general) → generate_answer → save_turn_trace
  →【正常】     parse_direct_answer → retrieve → print_hits → plan_rag → generate_answer → save_turn_trace
  →【--no-llm】 retrieve → print_hits → plan_rag → 打印 context 后返回
```

## 功能目录

### 主功能

| # | 方法 | 说明 | 调用方 |
|:-:|------|------|--------|
| **1** | `main` | CLI 主入口 | `python -m rag4mac.cli` |

### 子功能

> 仅目录；无下级调用的见主功能流程图。

| # | 方法 | 说明 | 被谁调 |
|:-:|------|------|--------|
| 2 | `print_hits` | 终端打印检索摘要 | `main` |

---

## 【1】 `main` — CLI 主入口

- **调用方**：`python -m rag4mac.cli`
- **产出**：退出码 `0` 成功 / `1` 问题无效

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  M["main<br/>解析参数并驱动 RAG"]
  M --> Q["获取 question<br/>argv 或 input"]
  Q --> P["rag.parse_direct_answer<br/>识别直接回答前缀"]
  P --> C1{force_direct<br/>且 question 空?}
  C1 -->|是| E1["打印提示<br/>return 1"]
  C1 -->|否| C2{force_direct?}
  C2 -->|是| PG["rag.plan_rag<br/>force_general=True"]
  C2 -->|否| R["rag.retrieve<br/>混合检索"]
  R --> PH["print_hits<br/>打印命中摘要"]
  PH --> PL["rag.plan_rag<br/>组装 RagPlan"]
  PG --> C3{--no-llm?}
  PL --> C3
  C3 -->|是| OUT["打印 plan.context<br/>return 0"]
  C3 -->|否| G["rag.generate_answer<br/>同步生成回答"]
  G --> T["trace.store.save_turn_trace<br/>写入 SQLite trace"]
  T --> OK["return 0"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class M entry
  class P,R,PG,PL,G,T ext
  class Q,PH inner
  class C1,C2,C3 cond
  class E1,OUT,OK endnode
```

---

*手写维护 · 改调用关系请同步更新*
