# rag4mac.ingest.pipeline

PDF 入库：扫描课程目录 → 分块 → Ollama 嵌入 → 写入 Chroma。

与 `rag4mac/ingest/pipeline.py` 同步维护。注释规范见 [comment-style.md](../../comment-style.md)。

## 图例

- **入口方法** — 本模块对外 `def`
- **chromadb / ollama** — 外部库
- **本文件子方法** — `pipeline.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

## 约定

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

## 外部调用链路

调用方如何按顺序调用本模块公开方法。本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起。

### CLI `python -m rag4mac.ingest` — 终端入库

```text
main
  → get_roots → iter_target_files → build_records → print_summary
  → chromadb.HttpClient → get_or_replace_collection → upsert_records
```

## 功能目录

### 主功能

| # | 方法 | 说明 | 调用方 |
|:-:|------|------|--------|
| **1** | `main` | 入库命令行入口 | `python -m rag4mac.ingest` |

### 子功能

> 仅目录；无下级调用的见主功能流程图。

| # | 方法 | 说明 | 被谁调 |
|:-:|------|------|--------|
| 2 | `build_records` | 文件列表转 upsert 记录 | `main` |
| 3 | `upsert_records` | 分批嵌入写 Chroma | `main` |
| 4 | `get_roots` | 决定扫描根目录 | `main` |
| 5 | `iter_target_files` | 递归收集待入库文件 | `main` |
| 6 | `classify_file` | 判断 content / filename_only | `build_records` |
| 7 | `load_content` | 按扩展名读全文 | `build_records` |
| 8 | `load_pdf` | PDF 逐页提取 | `load_content` |
| 9 | `read_text_file` | 纯文本多编码读取 | `load_content` |
| 10 | `chunk_text` | 固定大小分块 | `build_records` |
| 11 | `make_id` | 生成 Chroma 稳定 id | `build_records` |
| 12 | `rel_path` | 相对 SOURCE_ROOT 路径 | `build_records` |
| 13 | `embed_batch` | 批量 Ollama embed | `upsert_records` |
| 14 | `get_or_replace_collection` | 获取或重建 collection | `main` |
| 15 | `print_summary` | 终端打印统计 | `main` |

---

## 【1】 `main` — 入库命令行入口

- **调用方**：`python -m rag4mac.ingest`
- **产出**：退出码 `0` 成功 / `1` 无记录

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  M["main<br/>扫描并写入 Chroma"]
  M --> GR["get_roots<br/>PILOT_DIRS 或 SOURCE_ROOT"]
  GR --> IT["iter_target_files<br/>递归收集文件"]
  IT --> BR["build_records<br/>转 upsert 记录"]
  BR --> PS["print_summary<br/>打印 content/index 统计"]
  PS --> C{records<br/>非空?}
  C -->|否| E1["return 1"]
  C -->|是| H1["chromadb.HttpClient<br/>连接向量库"]
  H1 --> GC["get_or_replace_collection<br/>cosine collection"]
  GC --> UR["upsert_records<br/>分批嵌入写入"]
  UR --> OK["return 0"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class M entry
  class H1 ext
  class GR,IT,BR,PS,GC,UR inner
  class C cond
  class E1,OK endnode
```

## 【2】 `build_records` — 文件转 upsert 记录

- **被谁调**：`main`
- **产出**：`[{id, document, metadata}, ...]`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  B["build_records<br/>逐文件建记录"]
  B --> RP["rel_path<br/>算 source_path"]
  RP --> CF["classify_file<br/>content 或 filename_only"]
  CF --> C1{mode ==<br/>filename_only?}
  C1 -->|是| IDX["make_id + filename_index<br/>仅索引路径"]
  C1 -->|否| LC["load_content<br/>读 PDF/文本全文"]
  LC --> C2{解析失败<br/>或 chunks 空?}
  C2 -->|是| IDX2["降级 filename_index"]
  C2 -->|否| CH["chunk_text<br/>固定大小分块"]
  CH --> MK["make_id<br/>每块稳定 id"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  classDef endnode fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,color:#475569
  class B entry
  class RP,CF,LC,CH,MK inner
  class C1,C2 cond
  class IDX,IDX2 endnode
```

## 【3】 `upsert_records` — 分批嵌入写 Chroma

- **被谁调**：`main`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  U["upsert_records<br/>按 CHROMA_UPSERT_BATCH_SIZE"]
  U --> EB["embed_batch<br/>子批 EMBED_BATCH_SIZE"]
  EB --> O["ollama.Client.embed<br/>调 embedding 模型"]
  O --> UP["Collection.upsert<br/>写 ids/docs/embeddings"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  class U entry
  class O,UP ext
  class EB inner
```

## 【7】 `load_content` — 按扩展名读全文

- **被谁调**：`build_records`

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  L["load_content<br/>扩展名分发"]
  L --> C{suffix<br/>== .pdf?}
  C -->|是| P["load_pdf<br/>PdfReader 逐页"]
  C -->|否| R["read_text_file<br/>utf-8/gbk 回退"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef inner fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#166534
  classDef cond fill:#fef9c3,stroke:#ca8a04,stroke-width:2px,color:#854d0e
  class L entry
  class P,R inner
  class C cond
```

---

*手写维护 · 改调用关系请同步更新*
