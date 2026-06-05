# Rag4Mac 模块关系总览

根据 `docs/` 各业务文档中的**外部调用链路**与**功能目录「调用方」列**整理。单模块调用细节见各模块 `.md`；注释规范见 [comment-style.md](comment-style.md)。

---

## 一、整体分层

```mermaid
flowchart TB
  subgraph entry["入口层"]
    WEB["web/app.md<br/>浏览器 + FastAPI"]
    CLI["cli/query.md<br/>命令行问答"]
    ING["ingest/pipeline.md<br/>命令行入库"]
  end

  subgraph core_layer["核心层"]
    CORE["core.md<br/>检索 → 规划 → 调 Ollama"]
  end

  subgraph persist["持久化层"]
    TRACE["trace/store.md<br/>构建 trace JSON"]
    DB["db/chat.md<br/>SQLite 会话 + trace"]
  end

  subgraph external["外部依赖（文档中标注）"]
    CHROMA["chromadb"]
    OLLAMA["ollama"]
    SQLITE["sqlite3"]
  end

  WEB --> CORE
  CLI --> CORE
  CORE --> CHROMA
  CORE --> OLLAMA
  ING --> CHROMA
  ING --> OLLAMA

  WEB --> DB
  WEB --> TRACE
  CLI --> TRACE
  TRACE --> DB
  DB --> SQLITE
```

| 文档 | 角色 | 被谁调 | 调谁 |
|------|------|--------|------|
| [web/app.md](rag4mac/web/app.md) | Web 入口 | 浏览器、`python -m rag4mac` | `core`、`db/chat`、`trace/store` |
| [cli/query.md](rag4mac/cli/query.md) | CLI 问答入口 | `python -m rag4mac.cli` | `core`、`trace/store` |
| [core.md](core.md) | RAG 核心（共享） | `web/app`、`cli/query` | chromadb、ollama |
| [trace/store.md](rag4mac/trace/store.md) | trace 编排 | `web/app`、`cli/query` | `db/chat` |
| [db/chat.md](rag4mac/db/chat.md) | 数据落盘 | `web/app`、`trace/store` | sqlite3 |
| [ingest/pipeline.md](rag4mac/ingest/pipeline.md) | 离线入库 | `python -m rag4mac.ingest` | chromadb、ollama（**不调用**其他业务模块） |

`comment-style.md` 是规范，不参与运行时调用。

---

## 二、两条问答主链路（Web vs CLI）

两条路径都走 [core.md](core.md)，但生成方式和持久化不同。

### Web 流式（`web/app.md` → `core.md`）

```text
浏览器 POST /api/chat
  → chat → parse_direct_answer（core）
  → ensure_session（db/chat）
  → event_stream
      →【跳过】plan_rag(force_general)（core）
      →【正常】retrieve → plan_rag（core）
      → general_answer_prefix? → stream_messages（core）
      → save_turn_trace（trace/store）→ append_turn（db/chat）
```

特点：SSE 流式吐 token；会话历史由 `db/chat` 管理。

### CLI 一次性（`cli/query.md` → `core.md`）

```text
python -m rag4mac.cli
  → main → parse_direct_answer（core）
  →【跳过】plan_rag(force_general) → generate_answer（core）
  →【正常】retrieve → print_hits → plan_rag → generate_answer（core）
  → save_turn_trace（trace/store）
```

特点：同步 `generate_answer`，不用 `stream_messages`；不写 `append_turn`（无 Web 会话），`session_id` 固定为 `"cli"`。

### `core.md` 在两条链上的分工

| core 方法 | Web 用 | CLI 用 |
|-----------|:------:|:------:|
| `parse_direct_answer` | ✓ | ✓ |
| `retrieve` | ✓ | ✓ |
| `plan_rag` | ✓ | ✓ |
| `general_answer_prefix` | ✓（流式前缀） | ✓（经 `generate_answer` 内部） |
| `stream_messages` | ✓ | — |
| `generate_answer` | — | ✓ |

`core.md` 是**唯一被两个入口共同依赖**的业务核心。

---

## 三、持久化链：`trace/store` ↔ `db/chat`

```text
web/app 或 cli/query
    ↓
trace/store.save_turn_trace
    ↓ build_trace_record（本模块内）
    ↓ next_turn_id（db/chat）
    ↓ save_trace_turn（db/chat）

web/app 额外：
    chat → ensure_session / append_turn（db/chat，只存对话，不经过 trace/store）
```

- **[trace/store.md](rag4mac/trace/store.md)**：把一轮 RAG 整理成 5 步 JSON，再交给 `db/chat` 写入 `trace_turns` 表。
- **[db/chat.md](rag4mac/db/chat.md)**：既服务 Web 会话 CRUD，又被 trace 模块当存储后端。

Web 一轮聊天会写**两份**数据：

1. `append_turn` → `messages` 表（用户可见对话）
2. `save_turn_trace` → `trace_turns` 表（调试/审计用完整 trace）

---

## 四、入库链：`ingest/pipeline` 与问答链的关系

[ingest/pipeline.md](rag4mac/ingest/pipeline.md) **独立运行**，文档里没有调用 `core`、`web`、`cli`、`db`、`trace`。

```text
python -m rag4mac.ingest
  → 扫描 PDF → 分块 → Ollama embed → 写入 Chroma collection
```

与问答的关系是**数据依赖，不是代码调用**：

```text
ingest/pipeline  ──写入──▶  Chroma（课程 PDF 向量库）
                                ▲
                                │ retrieve() 读取
                           core.md
                                ▲
                    web/app、cli/query
```

先跑入库，后跑问答；`core.md` 的 `retrieve` 读的正是 ingest 写入的库。

---

## 五、启动与初始化关系

| 触发 | 文档 | 动作 |
|------|------|------|
| `python -m rag4mac` | [web/app.md](rag4mac/web/app.md) | `main` → uvicorn；`startup` → `db/chat.init_db` |
| `python -m rag4mac.cli` | [cli/query.md](rag4mac/cli/query.md) | 直接 `main`，不初始化 DB 表（trace 写时依赖已有库） |
| `python -m rag4mac.ingest` | [ingest/pipeline.md](rag4mac/ingest/pipeline.md) | 只碰 Chroma，不碰 SQLite |

只有 Web 启动时会主动 `init_db`；CLI 和 ingest 都不在文档里描述建表步骤。

---

## 六、依赖小结（谁离不开谁）

```text
                    ┌─────────────┐
                    │  ingest     │  离线，独立
                    └──────┬──────┘
                           │ 写 Chroma
                           ▼
┌────────┐    ┌────────┐  Chroma  ┌────────┐
│  web   │───▶│  core  │◀────────│  cli   │
└───┬────┘    └────────┘         └───┬────┘
    │                                │
    ├──────────┬─────────────────────┤
    ▼          ▼                     ▼
┌────────┐  ┌────────┐          ┌────────┐
│ db/chat│◀─│ trace  │          │ trace  │
└────────┘  └────────┘          └────────┘
    ▲
    │ 仅 web 还直接调 ensure_session / append_turn / 会话 CRUD
```

**枢纽模块**：[core.md](core.md)（问答逻辑）、[db/chat.md](rag4mac/db/chat.md)（所有 SQLite 写入）。

**叶子入口**：[web/app.md](rag4mac/web/app.md)、[cli/query.md](rag4mac/cli/query.md)、[ingest/pipeline.md](rag4mac/ingest/pipeline.md)（各对应一种使用场景）。

**桥接模块**：[trace/store.md](rag4mac/trace/store.md)（把 RAG 过程结构化后交给 `db/chat`）。

---

*手写维护 · 改跨模块调用关系时请同步更新本文与各模块 `.md`*
