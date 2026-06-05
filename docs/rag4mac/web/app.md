# rag4mac.web.app

FastAPI Web UI：静态页、会话 API、SSE 流式 RAG 聊天。

与 `rag4mac/web/app.py` 同步维护。注释规范见 [comment-style.md](../../comment-style.md)。

## 图例

- **入口方法** — 路由 handler / `main`
- **FastAPI / uvicorn** — 外部框架
- **rag.core / db.chat / trace.store** — 项目内模块
- **本文件子方法** — `app.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

## 约定

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

## 外部调用链路

调用方如何按顺序调用本模块公开方法。本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起。

### 浏览器 — HTTP 路由

```text
GET  /                    → index
GET  /api/config          → get_config
GET  /api/sessions        → list_sessions
POST /api/sessions        → create_session
GET  /api/sessions/{id}   → get_session
DELETE /api/sessions/{id} → delete_session
POST /api/chat            → chat
```

### 进程 `python -m rag4mac` — 启动服务

```text
main → uvicorn.run
startup → chat_db.init_db
```

## 功能目录

### 主功能

| # | 方法 | 说明 | 调用方 |
|:-:|------|------|--------|
| **1** | `chat` | POST /api/chat SSE 主接口 | 浏览器 |
| **2** | `main` | 启动 uvicorn | `python -m rag4mac` |
| **3** | `startup` | FastAPI 启动钩子 | FastAPI lifecycle |
| **4** | `index` | 返回 SPA 入口 | 浏览器 GET / |
| **5** | `get_config` | 返回前端配置 | 浏览器 |
| **6** | `list_sessions` | 侧边栏会话列表 | 浏览器 |
| **7** | `create_session` | 新建空会话 | 浏览器 |
| **8** | `get_session` | 读会话历史 | 浏览器 |
| **9** | `delete_session` | 删会话 | 浏览器 |
| **10** | `disable_static_cache` | /static 禁缓存中间件 | FastAPI middleware |

### 子功能

> 仅目录；无下级调用的见主功能流程图。

| # | 方法 | 说明 | 被谁调 |
|:-:|------|------|--------|
| 11 | `_sse` | 格式化单条 SSE 事件 | `chat` / `event_stream` |
| 12 | `event_stream` | SSE 生成器驱动 RAG | `chat` |

---

## 【1】 `chat` — SSE 聊天主接口

- **调用方**：浏览器 POST `/api/chat`
- **产出**：`StreamingResponse`（`text/event-stream`）

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  C["chat<br/>接收 ChatRequest"]
  C --> P["rag.parse_direct_answer<br/>解析直接回答前缀"]
  P --> E["chat_db.ensure_session<br/>保证 session 存在"]
  E --> ES["event_stream<br/>SSE 生成器"]
  ES --> SR["StreamingResponse<br/>返回 event-stream"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class C entry
  class P,E ext
  class ES inner
  class SR endnode
```

## 【2】 `main` — 启动 uvicorn

- **调用方**：`python -m rag4mac`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  M["main<br/>创建 trace 目录"]
  M --> U["uvicorn.run<br/>加载 rag4mac.web.app:app"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  class M entry
  class U ext
```

## 【12】 `event_stream` — SSE 生成器

- **被谁调**：`chat`
- **产出**：多次 yield 的 SSE 字符串

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  E["event_stream<br/>驱动检索与流式生成"]
  E --> C1{force_direct<br/>且 question 空?}
  C1 -->|是| ERR["raise ValueError"]
  C1 -->|否| C2{force_direct?}
  C2 -->|是| PG["rag.plan_rag<br/>force_general=True"]
  C2 -->|否| R["rag.retrieve<br/>混合检索"]
  R --> PL["rag.plan_rag<br/>组装 RagPlan"]
  PG --> S1["_sse status/mode/sources<br/>推送阶段事件"]
  PL --> S1
  S1 --> C3{plan.mode<br/>== general?}
  C3 -->|是| GP["rag.general_answer_prefix<br/>先 yield 前缀 token"]
  C3 -->|否| SM["rag.stream_messages<br/>流式调 Ollama"]
  GP --> SM
  SM --> T1["trace.store.save_turn_trace<br/>写 SQLite trace"]
  T1 --> A1["chat_db.append_turn<br/>持久化对话"]
  A1 --> D1["_sse done<br/>推送完成事件"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class E entry
  class R,PG,PL,GP,SM,T1,A1 ext
  class S1,D1 inner
  class C1,C2,C3 cond
  class ERR endnode
```

---

*手写维护 · 改调用关系请同步更新*
