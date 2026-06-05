# rag4mac.rag.core

RAG 核心：混合检索 → 规划消息 → 调 Ollama。

与 `rag4mac/rag/core.py` 同步维护。注释规范见 [comment-style.md](comment-style.md)。

## 图例

- **入口方法** — 本模块对外 `def`
- **chromadb / ollama** — 外部库
- **本文件子方法** — `core.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

## 约定

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

## 外部调用链路

调用方如何按顺序调用本模块公开方法。本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起。

### Web `web/app.py` — 浏览器，流式

```text
parse_direct_answer
  →【跳过检索】 plan_rag(force_general) → general_answer_prefix? → stream_messages
  →【正常】     retrieve → plan_rag → general_answer_prefix? → stream_messages
```

### CLI `cli/query.py` — 终端，一次性

```text
parse_direct_answer
  →【跳过检索】 plan_rag(force_general) → generate_answer
  →【正常】     retrieve → plan_rag → generate_answer
```

## 功能目录

### 主功能

| # | 方法 | 说明 | 调用方 |
|:-:|------|------|--------|
| **1** | `retrieve` | 查 Chroma 课程 PDF 库 | `web/app.py`, `cli/query.py` |
| **2** | `plan_rag` | 组装 `RagPlan` | `web/app.py`, `cli/query.py` |
| **3** | `generate_answer` | CLI 非流式生成 | `cli/query.py` |
| **4** | `stream_answer` | 流式生成（core 封装） | 无 |
| **5** | `stream_messages` | 流式吐 token | `web/app.py` |
| **6** | `parse_direct_answer` | 识别是否跳过检索 | `web/app.py`, `cli/query.py` |

### 子功能

> 仅目录；无下级调用的见主功能流程图。

| # | 方法 | 说明 | 被谁调 |
|:-:|------|------|--------|
| 7 | `decide_mode` | 返回 `RagMode` | `plan_rag` |
| 8 | `best_content_distance` | 取最佳正文块距离 | `decide_mode`, `plan_rag` |
| 9 | `build_context` | 拼参考资料正文 | `plan_rag` |
| 10 | `format_sources` | 拼来源面板 JSON | `plan_rag` |
| 11 | `build_messages` | 拼 Ollama 消息 | `plan_rag`, `generate_answer`, `stream_answer` |
| 12 | `general_answer_prefix` | 拼回答前缀 Markdown | `generate_answer`, `stream_answer`, `web/app.py` |
| 13 | `embed_query` | 问题转向量 | `retrieve` |
| 14 | `extract_keywords` | 抽关键词 | `retrieve` |
| 15 | `_retrieve_vector` | 向量语义检索 | `retrieve` |
| 16 | `_retrieve_keyword` | 关键词字面检索 | `retrieve` |
| 17 | `_merge_hybrid_hits` | 合并双路结果 | `retrieve` |
| 18 | `_hit_key` | 块去重键 | `_retrieve_keyword`, `_merge_hybrid_hits` |
| 19 | `_normalize_chinese_token` | 去掉问句前缀 | `extract_keywords` |

---

## 【1】 `retrieve` — 混合检索主入口

- **调用方**：`web/app.py`, `cli/query.py`
- **产出**：`RetrieveResult`（`hits`, `embed_dim`, `keywords`）

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  R["retrieve<br/>混合检索主入口"]
  R --> H1["chromadb.HttpClient<br/>连接 Chroma 向量库"]
  H1 --> H2["HttpClient.get_collection<br/>取课程 collection"]
  H2 --> EQ["embed_query<br/>问题转向量"]
  EQ --> E1["ollama.Client.embed<br/>调 embedding 模型"]
  E1 --> RV["_retrieve_vector<br/>向量语义 top-k"]
  RV --> Q1["Collection.query<br/>按向量查 PDF 块"]
  Q1 --> EK["extract_keywords<br/>从问题抽关键词"]
  EK --> NT["_normalize_chinese_token<br/>去掉问句前缀"]
  NT --> C{"HYBRID_KEYWORD_ENABLED<br/>且 keywords 非空?"}
  C -->|是| RK["_retrieve_keyword<br/>原文 contains 检索"]
  RK --> G1["Collection.get<br/>每个关键词查匹配块"]
  G1 --> HK1["_hit_key<br/>块去重"]
  HK1 --> MG["_merge_hybrid_hits<br/>双路合并 P0>P1>P2"]
  MG --> HK2["_hit_key<br/>合并去重"]
  C -->|否| SORT["vector_hits 排序<br/>直接返回"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class R entry
  class H1,H2,E1,Q1,G1 ext
  class EQ,RV,EK,RK,MG,HK1,HK2,NT inner
  class C cond
  class SORT endnode
```

## 【2】 `plan_rag` — 组装 RagPlan

- **调用方**：`web/app.py`, `cli/query.py`
- **产出**：`RagPlan`（`mode`, `best_distance`, `hits`, `context`, `sources`, `messages`, `user_forced`）

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  P["plan_rag<br/>拼 context/sources/messages"]
  P --> C{force_general?}
  C -->|是| BC["build_context<br/>拼参考资料正文"]
  BC --> FS["format_sources<br/>拼来源面板 JSON"]
  FS --> BM["build_messages<br/>拼 Ollama 消息"]
  C -->|否| DM["decide_mode<br/>返回 RagMode"]
  DM --> B1["best_content_distance<br/>decide_mode 内取最佳距离"]
  B1 --> B2["best_content_distance<br/>plan_rag 再取 best_distance"]
  B2 --> BC2["build_context<br/>拼参考资料正文"]
  BC2 --> FS2["format_sources<br/>拼来源面板 JSON"]
  FS2 --> BM2["build_messages<br/>拼 Ollama 消息"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  class P entry
  class BC,FS,BM,DM,B1,B2,BC2,FS2,BM2 inner
  class C cond
```

## 【3】 `generate_answer` — CLI 非流式生成

- **调用方**：`cli/query.py`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  G["generate_answer<br/>一次性返回全文"]
  G --> M["build_messages<br/>拼 Ollama 消息"]
  M --> C["ollama.Client.chat<br/>同步调大模型"]
  C --> D{mode == general?}
  D -->|是| P["general_answer_prefix<br/>回答前加 Markdown 前缀"]
  D -->|否| R["直接返回<br/>LLM 正文"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class G entry
  class C ext
  class M,P inner
  class D cond
  class R endnode
```

## 【4】 `stream_answer` — 流式生成（core 封装）

- **调用方**：无

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  S["stream_answer<br/>yield 增量文本"]
  S --> M["build_messages<br/>拼 Ollama 消息"]
  M --> D{mode == general?}
  D -->|是| P["general_answer_prefix<br/>先 yield 前缀"]
  P --> SM["stream_messages<br/>流式调大模型"]
  D -->|否| SM2["stream_messages<br/>流式调大模型"]
  SM --> O1["ollama.Client.chat<br/>stream=True"]
  SM2 --> O2["ollama.Client.chat<br/>stream=True"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  class S entry
  class O1,O2 ext
  class M,P,SM,SM2 inner
  class D cond
```

## 【5】 `stream_messages` — 流式调 Ollama

- **调用方**：`web/app.py`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  S["stream_messages<br/>逐段 yield LLM 输出"]
  S --> C["ollama.Client.chat<br/>stream=True 流式生成"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  class S entry
  class C ext
```

## 【7】 `decide_mode` — 返回 RagMode

- **被谁调**：`plan_rag`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  D["decide_mode<br/>返回 RagMode"]
  D --> B["best_content_distance<br/>取 PDF 正文块最小距离"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class D entry
  class B inner
```

## 【13】 `embed_query` — 问题转向量

- **被谁调**：`retrieve`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  E["embed_query<br/>用户问题转 embedding"]
  E --> O["ollama.Client.embed<br/>调 embedding 模型"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  class E entry
  class O ext
```

## 【14】 `extract_keywords` — 从问题抽关键词

- **被谁调**：`retrieve`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  E["extract_keywords<br/>抽英文词和中文词"]
  E --> N["_normalize_chinese_token<br/>去掉问句前缀"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class E entry
  class N inner
```

## 【15】 `_retrieve_vector` — Chroma 向量语义检索

- **被谁调**：`retrieve`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  V["_retrieve_vector<br/>cosine 距离 top-k"]
  V --> Q["Collection.query<br/>按向量查 PDF 块"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  class V entry
  class Q ext
```

## 【16】 `_retrieve_keyword` — Chroma 关键词字面检索

- **被谁调**：`retrieve`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  K["_retrieve_keyword<br/>原文 contains 匹配"]
  K --> G["Collection.get<br/>每个关键词查匹配块"]
  G --> H["_hit_key<br/>每条命中块去重"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class K entry
  class G ext
  class H inner
```

## 【17】 `_merge_hybrid_hits` — 合并双路检索结果

- **被谁调**：`retrieve`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  M["_merge_hybrid_hits<br/>向量路+关键词路去重排序"]
  M --> H["_hit_key<br/>建 vector_by_key 时块去重"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class M entry
  class H inner
```

---

*手写维护 · 改调用关系请同步更新*
