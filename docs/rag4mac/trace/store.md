# rag4mac.trace.store

单轮 RAG trace：构建 JSON → 写 SQLite → 可选导出 Markdown。

与 `rag4mac/trace/store.py` 同步维护。注释规范见 [comment-style.md](../../comment-style.md)。

## 图例

- **入口方法** — 本模块对外 `def`
- **db.chat** — 项目内会话/trace 存储
- **本文件子方法** — `store.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

## 约定

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

## 外部调用链路

调用方如何按顺序调用本模块公开方法。本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起。

### Web `web/app.py` — SSE 聊天结束

```text
event_stream → save_turn_trace
```

### CLI `cli/query.py` — 生成回答后

```text
main → save_turn_trace
```

## 功能目录

### 主功能

| # | 方法 | 说明 | 调用方 |
|:-:|------|------|--------|
| **1** | `save_turn_trace` | 保存单轮 trace 到 SQLite | `web/app.py`, `cli/query.py` |
| **2** | `build_trace_record` | 构建 5 步 trace JSON | `save_turn_trace` |
| **3** | `render_markdown` | trace JSON 转 Markdown | 无 |

### 子功能

> 仅目录；无下级调用的见主功能流程图。

| # | 方法 | 说明 | 被谁调 |
|:-:|------|------|--------|
| 4 | `_hit_for_log` | 命中精简为日志结构 | `build_trace_record`, `save_turn_trace`, `_sources_for_log` |
| 5 | `_sources_for_log` | 过滤弱相关来源 | `build_trace_record`, `save_turn_trace` |
| 6 | `_now` | 当前本地时间 | `build_trace_record` |
| 7 | `_fence` | 转义代码块标记 | `render_markdown` |

---

## 【1】 `save_turn_trace` — 保存单轮 trace

- **调用方**：`web/app.py`, `cli/query.py`
- **产出**：`{turn_id, trace_id, session_id, created_at}`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  S["save_turn_trace<br/>Web/CLI 结束时调用"]
  S --> N["chat_db.next_turn_id<br/>生成轮次编号"]
  N --> B["build_trace_record<br/>构建 5 步 JSON"]
  B --> H1["_hit_for_log<br/>序列化全部 hits"]
  H1 --> H2["_sources_for_log<br/>过滤弱相关来源"]
  H2 --> W["chat_db.save_trace_turn<br/>写入 trace_turns 表"]
  W --> R["返回路径字典<br/>turn_id / trace_id"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class S entry
  class N,W ext
  class B,H1,H2 inner
  class R endnode
```

## 【2】 `build_trace_record` — 构建 trace JSON

- **被谁调**：`save_turn_trace`
- **产出**：含 `steps[1..5]`、`models`、`config` 的完整对象

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  B["build_trace_record<br/>组装 5 步流水线"]
  B --> T["_now<br/>取 timestamp"]
  T --> SF["_sources_for_log<br/>过滤 used_sources"]
  SF --> HF["_hit_for_log<br/>每条命中转日志结构"]
  HF --> J["组装 steps 1-5<br/>含 input/output"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class B entry
  class T,SF,HF inner
  class J endnode
```

## 【3】 `render_markdown` — trace 转 Markdown

- **被谁调**：无（导出工具用）

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  R["render_markdown<br/>人类可读导出"]
  R --> L["遍历 steps<br/>拼标题与 JSON 块"]
  L --> C{step 3<br/>含 context?}
  C -->|是| F["_fence<br/>转义 context 中标记"]
  C -->|否| J["json.dumps 输出<br/>步骤 input/output"]
  F --> MD["返回 Markdown 全文"]
  J --> MD
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class R entry
  class L,F,J inner
  class C cond
  class MD endnode
```

---

*手写维护 · 改调用关系请同步更新*
