# rag4mac.db.chat

Web 会话与 trace 的 SQLite 持久化：建表、CRUD、追加轮次。

与 `rag4mac/db/chat.py` 同步维护。注释规范见 [comment-style.md](../../comment-style.md)。

## 图例

- **入口方法** — 本模块对外 `def`
- **sqlite3** — 外部库
- **本文件子方法** — `chat.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

## 约定

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

## 外部调用链路

调用方如何按顺序调用本模块公开方法。本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起。

### Web `web/app.py` — FastAPI 路由

```text
startup → init_db
GET  /api/sessions       → list_sessions
POST /api/sessions       → create_session
GET  /api/sessions/{id}  → get_session
DELETE /api/sessions/{id} → delete_session
POST /api/chat           → ensure_session → append_turn
```

### Trace `trace/store.py` — 写 trace

```text
save_turn_trace → next_turn_id → save_trace_turn
```

## 功能目录

### 主功能

| # | 方法 | 说明 | 调用方 |
|:-:|------|------|--------|
| **1** | `init_db` | 建表 | `web/app.py` startup |
| **2** | `reset_db` | 删库重建 | 无 |
| **3** | `create_session` | 新建空会话 | `web/app.py` |
| **4** | `ensure_session` | 保证会话存在 | `web/app.py` chat |
| **5** | `list_sessions` | 侧边栏列表 | `web/app.py` |
| **6** | `get_session` | 读完整会话 | `web/app.py`, `append_turn` |
| **7** | `append_turn` | 写入一轮对话 | `web/app.py` |
| **8** | `next_turn_id` | 生成 trace 轮次号 | `trace/store.py` |
| **9** | `save_trace_turn` | 写 trace_turns 行 | `trace/store.py` |
| **10** | `get_trace_turn` | 读单轮 trace | 无 |
| **11** | `delete_session` | 删会话及级联数据 | `web/app.py` |
| **12** | `session_exists` | 判断 id 是否存在 | `ensure_session` |

### 子功能

> 仅目录；无下级调用的见主功能流程图。

| # | 方法 | 说明 | 被谁调 |
|:-:|------|------|--------|
| 13 | `_connect` | 获取 SQLite 连接 | 多数主功能 |
| 14 | `_now_ms` | Unix 毫秒时间戳 | `create_session`, `append_turn`, `save_trace_turn` |
| 15 | `_new_session_id` | 生成会话 id | `create_session` |
| 16 | `_title_from_messages` | 从首条 user 取标题 | `append_turn` |
| 17 | `_row_to_session` | 行转 API 会话对象 | `create_session`, `get_session` |

---

## 【2】 `reset_db` — 删库重建

- **调用方**：无

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  R["reset_db<br/>清空全部数据"]
  R --> U["unlink CHAT_DB_PATH<br/>删除数据库文件"]
  U --> I["init_db<br/>重新建表"]
  I --> C["_connect<br/>执行 _SCHEMA"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class R entry
  class U,I,C inner
```

## 【3】 `create_session` — 新建空会话

- **调用方**：`web/app.py`
- **产出**：`{id, createdAt, updatedAt, messages=[], lastSources=[]}`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  C["create_session<br/>INSERT OR IGNORE"]
  C --> N["_new_session_id<br/>生成 s_ 前缀 id"]
  N --> T["_now_ms<br/>created/updated 时间"]
  T --> DB["_connect<br/>写入 sessions 表"]
  DB --> R["_row_to_session<br/>组装空会话对象"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class C entry
  class N,T,DB,R inner
```

## 【4】 `ensure_session` — 保证会话存在

- **调用方**：`web/app.py` chat
- **产出**：最终 `session_id` 字符串

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  E["ensure_session<br/>前端传入 id 或新建"]
  E --> X["session_exists<br/>查 sessions 表"]
  X --> C1{session_id 存在<br/>且已入库?}
  C1 -->|是| R1["返回原 session_id"]
  C1 -->|否| C2{session_id<br/>非空?}
  C2 -->|是| CR["create_session<br/>指定 id 插入"]
  C2 -->|否| CR2["create_session<br/>自动生成 id"]
  CR --> R2["返回 session_id"]
  CR2 --> R3["返回新 id"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class E entry
  class X,CR,CR2 inner
  class C1,C2 cond
  class R1,R2,R3 endnode
```

## 【6】 `get_session` — 读完整会话

- **调用方**：`web/app.py`, `append_turn`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  G["get_session<br/>查 sessions + messages"]
  G --> DB["_connect<br/>SELECT 会话与消息"]
  DB --> R["_row_to_session<br/>拼 messages/lastSources"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class G entry
  class DB,R inner
```

## 【7】 `append_turn` — 写入一轮对话

- **调用方**：`web/app.py`
- **产出**：更新后的完整会话

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  A["append_turn<br/>写 user + assistant"]
  A --> T["_now_ms<br/>消息时间戳"]
  T --> DB["_connect<br/>INSERT 两条 messages"]
  DB --> C{title 仍为<br/>新对话?}
  C -->|是| TT["_title_from_messages<br/>取首条 user 前 36 字"]
  C -->|否| U["UPDATE sessions<br/>title/sources/updated_at"]
  TT --> U
  U --> G["get_session<br/>返回完整会话"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  class A entry
  class T,DB,TT,U,G inner
  class C cond
```

## 【9】 `save_trace_turn` — 写 trace_turns 行

- **调用方**：`trace/store.py`
- **产出**：`{id, session_id, turn_id, created_at, updated_at}`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  S["save_trace_turn<br/>INSERT trace_turns"]
  S --> T["_now_ms<br/>created/updated"]
  T --> DB["_connect<br/>校验 session 存在"]
  DB --> I["INSERT trace_turns<br/>序列化 JSON 字段"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class S entry
  class T,DB,I inner
```

---

*手写维护 · 改调用关系请同步更新*
