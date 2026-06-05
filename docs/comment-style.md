# Rag4Mac 注释规范（以 `core.py` 为范本）

本文约定两类注释的分工与写法：

| 类型 | 位置 | 回答的问题 |
|------|------|------------|
| **调用链文档** | `docs/rag4mac/.../*.md` + `.py` 文件头 | 谁调谁、调用顺序、**代码级**条件（如 `force_general?`） |
| **代码注释** | 函数 / 类 docstring、少量行内 `#` | 入参出参、**业务规则**（何时 course/general、何谓命中） |

二者不重复：调用链**不写业务语义**（如「命中 PDF」「未命中不塞资料」）；业务含义写在 **decide_mode** 等方法的 `Note:` / `Args` / `Returns` 里。调用链不写 `Args`/`Returns`；docstring 不画调用树。

---

## 一句话指令

要对**本项目所有（或指定）`.py` 文件**补齐调用链 Markdown、规范 docstring，只需说：

> **按照 `comment-style.md` 整理文档**

执行方默认按本文全文办理，无需再复述细则，包括但不限于：

1. 为 §5.2 所列业务模块（及你点名的其他 `.py`）编写 `docs/rag4mac/<包路径>/<模块>.md`
2. 调用链结构遵循 §一（图例、约定、Mermaid 流程图、功能目录）
3. 函数 / 类注释遵循 §二（Google docstring）
4. 已手写的模块加入 `scripts/gen_module_docs.py` 的 `SKIP_FILES`
5. `.py` 文件头与对应 `.md` 保持同步（或改为 §5.4 摘要 + 链接）

可附带范围，例如：

- `按照 comment-style.md 整理文档` — 全项目 §5.2 模块
- `按照 comment-style.md 整理 app.py` — 只整理指定文件
- `按照 comment-style.md 整理文档，core 迁到镜像路径` — 整理并迁移目录

---

## 一、文件头 Markdown 调用链文档

### 1.1 维护位置

| 文件 | 角色 |
|------|------|
| `docs/<模块>.md` 或 `docs/rag4mac/<包路径>/<模块>.md` | **主文档**（见 §五），侧边预览（`Cmd+Shift+V`） |
| `rag4mac/<包路径>/<模块>.py` 顶部 `"""..."""` | **摘要 + 链接**（或完整同步，见 §五） |
| `scripts/gen_module_docs.py` | 已手写 Markdown 的模块加入 `SKIP_FILES`，避免覆盖 |

示例：`rag4mac/rag/core.py` ↔ [`docs/core.md`](core.md)

改调用关系时：**`.py` 与对应 `.md` 一起改**。页脚保留：

> *手写维护 · 改调用关系请同步更新*

### 1.2 文档结构（按顺序）

```markdown
# 模块名

一句话职责

与 `rag4mac/.../module.py` 同步维护。注释规范见 [comment-style.md](comment-style.md)。

## 图例          ← 节点类型图例（入口 / 外部库 / 子方法 / 条件 / 结束）
## 约定          ← Mermaid 排版约定；**不含** course/general 等业务表
## 外部调用链路  ← 调用方如何调本模块（`text` 箭头，不是 Mermaid）
## 功能目录      ← 主功能表 + 子功能表（表格）
---
## 【N】 各功能调用树  ← 仅有下级调用或主功能才写正文
---
*手写维护 · 改调用关系请同步更新*
```

**图例**（固定五行列表）：

- **入口方法** — 本模块对外 `def`
- **chromadb / ollama** — 外部库
- **本文件子方法** — 对应 `.py` 内部调用
- **条件判断** — 菱形分支
- **结束 / 返回** — 流程结束

**约定**（固定三条列表）：

- 调用树为 **Mermaid 流程图**，节点 **上行方法名** · **下行中文说明**（节点内用 Mermaid 换行，不用 HTML）
- 菱形 = 条件分支，边上标 **是** / **否**
- 调用链**不写业务规则**；`course` / `general` 等见各方法 docstring

**外部调用链路**

- 节首一句说明：本节为 `text` 文字箭头，不是 Mermaid；流程图见下方 **【1】** 起
- 每个调用方一个 `###` 小节，标题含路径与场景（范本：`### Web web/app.py — 浏览器，流式`）
- 正文用 ` ```text ` 块，多行 `→` 箭头；分支行前缩进，标 `【跳过检索】` / `【正常】` 等

**功能目录**

- **主功能**（1–6）：对外入口；表格列 `# | 方法 | 说明 | 调用方`
- **子功能**（7–19）：内部 `def`；表格列 `# | 方法 | 说明 | 被谁调`
- 子功能注明：*仅目录；无下级调用的见主功能调用树*

**调用树正文**（`## 【N】` 节）

- **写**：主功能（1–6）；有下级调用的子功能（如 7、13–17）
- **不写**：无下级调用的叶子（如 `parse_direct_answer`、8–12、18–19）——只在目录表出现

每节固定元信息（列表）：

- 主功能：**调用方**、**产出**（若有 dataclass）
- 子功能：**被谁调**

### 1.3 调用树写法（Mermaid 流程图）

**目的**：只描述 **方法之间的调用**，不描述方法内部的 `if` / `for` 逻辑。

**格式**：每个 `## 【N】` 节内用 ` ```mermaid ` + `flowchart TD`。

**节点**（方法名 + 换行 + 中文，**禁止 HTML 标签**）：

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontSize':'26px','fontFamily':'PingFang SC, Microsoft YaHei, sans-serif','primaryTextColor':'#1e293b','lineColor':'#64748b'},'flowchart':{'htmlLabels':false,'curve':'basis','padding':18,'nodeSpacing':45,'rankSpacing':55}}}%%
flowchart TD
  EQ["embed_query<br/>问题转向量"]
  EQ --> E1["ollama.Client.embed<br/>调 embedding 模型"]
  classDef entry fill:#dbeafe,stroke:#2563eb,stroke-width:3px,color:#1e3a8a
  classDef ext fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  class EQ entry
  class E1 ext
```

- 每个图开头加统一 `%%{init:...}%%`：`fontSize: 26px`、`fontFamily`（中文）、`htmlLabels: false`、`curve: basis`、`padding` / `nodeSpacing` / `rankSpacing`
- 节点只用 `["方法名<br/>中文说明"]`；**不要** `<b>` / `<span style>`（预览会当纯文本露出）
- 用 `classDef` 配色（含 `color`）：**蓝**入口、**橙**外部库、**绿**子方法、**黄**条件、**灰**结束
- 本文件 `def` 与外部库调用都画入图中
- 调到其他项目文件时，在元信息或边上注明路径（如 `web/app.py`）
- 同一方法被调两次 → **两个节点**（如 `plan_rag` 里两次 `best_content_distance`）

**条件分支**：菱形节点 + 边标注

```mermaid
flowchart TD
  NT["_normalize_chinese_token<br/>去掉问句前缀"] --> C{"HYBRID_KEYWORD_ENABLED<br/>且 keywords 非空?"}
  C -->|是| RK["_retrieve_keyword<br/>原文检索"]
  C -->|否| SORT["vector_hits 排序<br/>直接返回"]
```

- 条件写 **贴近代码** 的判断（配置名、参数名）
- 每个分支列全该支路上的调用
- 节点内避免 `$` 等特殊字符（可写「contains」等）

### 1.4 Markdown 排版

**纯 Markdown**，禁止 HTML 标签、禁止 CSS、禁止 `@import`、禁止另生成 `.html`。

| 元素 | 用法 |
|------|------|
| `#` / `##` / `###` | 标题；功能节用 `## 【N】 方法名 — 说明` |
| `- **调用方**` / `- **被谁调**` | 列表写元信息 |
| 表格 | 功能目录；**单元格内勿嵌 HTML** |
| `course` / `general` 等业务含义 | **禁止**写在调用链文档；写在 `decide_mode` 等 **Note:** |
| ` ```mermaid ` | 调用树（见 §1.3） |
| ` ```text ` | 外部调用链路箭头 |

预览用侧边 **`Cmd+Shift+V`**（或 `Cmd+K` `V`）；项目已设 `markdown.mermaid.enabled`。**不要用**编辑器右上角 **Preview / Markdown** 内联切换——Cursor 内联预览不渲染 Mermaid，流程图会空白。

### 1.5 同步检查清单

- [ ] 新增/删除 `def` → 更新功能目录序号与表
- [ ] 改动调用顺序 → 重排 Mermaid 节点与边
- [ ] 新增外部调用 → 补上 chromadb/ollama 节点
- [ ] 新增入口调用方 → 更新外部调用链路与「调用方」列
- [ ] `docs/.../*.md` 与对应 `.py` 文件头已同步

---

## 二、`core.py` 代码注释（函数 / 类 / 常量）

### 2.1 分工

| 写什么 | 写在哪 |
|--------|--------|
| 调用关系、流程、门控分支 | 文件头 Markdown（上一节） |
| 参数含义、返回值结构、字段说明 | 函数 / 类 **Google 风格** docstring |
| 常量集合用途（停词表、触发词等） | 行上或行尾 **一行** `#` |
| 非显而易见的业务规则 | 必要时 `Note:` 或短 `#` |

### 2.2 函数 docstring（Google 风格）

**公开函数**（`retrieve`、`plan_rag` 等）：完整 docstring。

```python
def retrieve(question: str, top_k: int | None = None) -> RetrieveResult:
    """
    混合检索主入口：向量语义 + 可选关键词字面，合并后返回。

    Args:
        question: 用户问题，同时作为 embedding query 和关键词抽取源
        top_k: 返回条数上限；None 时使用 config.TOP_K

    Returns:
        hits 命中列表、embed_dim 向量维度、keywords 索引词
    """
```

**固定结构**

1. 第一行：一句话说明 **做什么**（不是调用链）
2. 空行
3. `Args:` — 每个参数一行 `name: 说明`
4. `Returns:` — 返回值含义；结构复杂时列出字段
5. 可选 `Note:` — 门控阈值、优先级规则等实现细节

**私有函数 `_xxx`**

- 逻辑简单、见名知意 → **一行** docstring 即可：

```python
def _hit_key(meta: dict) -> str:
    """返回 Chroma 块去重键 ``source_path:chunk_index``。"""
```

- 参数多或返回结构复杂 → 与公开函数相同，写 `Args` / `Returns`

**不写**

- 在 docstring 里重复文件头的 Mermaid 调用树
- 在 docstring 里罗列「被谁调用」（那是 Markdown 目录的事）

### 2.3 类 / dataclass

```python
@dataclass
class RetrieveResult:
    """
    retrieve() 的返回值，封装检索结果。

    Attributes:
        hits: 命中列表，每项含 document/metadata/distance/...
        embed_dim: 查询向量的维度，用于 trace 记录
        keywords: 从问题抽出的索引词，供前端来源面板展示
    """
```

- 第一行说明 **谁返回的 / 表示什么**
- 用 `Attributes:` 逐字段说明，不重复调用链

### 2.4 模块级常量与行内注释

```python
# 不参与 $contains 字面匹配的词（口语/疑问/虚词）
_KEYWORD_STOPWORDS_ZH = { ... }
```

- 模块级大段常量：常量 **上方一行** `#` 说明用途
- 不在常量块内部逐行注释
- `COURSE_SYSTEM_PROMPT` 等多行字符串：内容即配置，一般不加额外注释

### 2.5 语言与风格

- 中文表述，术语保留英文：`embedding`、`top_k`、`course` / `general`
- 完整句子，避免电报式省略
- 与实现不一致时 **以代码为准**，先改代码再改注释

---

## 三、快速对照示例

| 场景 | 文件头 Markdown | 函数 docstring |
|------|-----------------|----------------|
| `retrieve` 混合检索流程 | 【1】Mermaid 流程图 + 条件菱形 | 一句话 + Args/Returns |
| `best_content_distance` 含义 | 目录表第 8 行 | Returns 说明 999.0 含义 |
| `_hit_key` 去重键格式 | 目录表第 18 行；树上出现即可 | 一行 docstring |
| `HYBRID_KEYWORD_ENABLED` 分支 | 【当 …】节点 | 可不写（非 API 层面） |
| `RetrieveResult.hits` 字段 | 产出括号里列名 | `Attributes:` 展开结构 |

---

## 四、全项目 Python 模块

所有业务 `.py` 均按本规范整理（`core.py` 为范本）：

- **代码注释**：§二 Google 风格 docstring
- **调用链**：§一 Markdown 结构；每个模块一份独立 `.md`

`gen_module_docs.py` 的旧自动生成格式 **不再使用**；手写完成的模块路径加入 `scripts/gen_module_docs.py` 的 `SKIP_FILES`。

---

## 五、`docs/` 目录镜像存放

### 5.1 路径规则

在仓库根目录下，**保持与 `rag4mac/` 包内相同的相对路径**，扩展名改为 `.md`：

| 源码 | 调用链文档 |
|------|------------|
| `rag4mac/rag/core.py` | `docs/core.md`（范本，已手写） |
| `rag4mac/web/app.py` | `docs/rag4mac/web/app.md` |
| `rag4mac/cli/query.py` | `docs/rag4mac/cli/query.md` |
| `rag4mac/db/chat.py` | `docs/rag4mac/db/chat.md` |
| `rag4mac/ingest/pipeline.py` | `docs/rag4mac/ingest/pipeline.md` |
| `rag4mac/trace/store.py` | `docs/rag4mac/trace/store.md` |

规则：`rag4mac/<子目录>/<文件名>.py` → `docs/rag4mac/<子目录>/<文件名>.md`

### 5.2 建议纳入的模块

| 模块 | 说明 |
|------|------|
| `rag/core.py` | 已完成范本 |
| `web/app.py` | Web 入口、SSE 链路 |
| `cli/query.py` | CLI 入口 |
| `db/chat.py` | 会话存储 |
| `ingest/pipeline.py` | 入库流水线 |
| `trace/store.py` | trace 落盘 |

### 5.3 可不单独建 `.md` 的文件

| 文件 | 原因 |
|------|------|
| `__init__.py` | 通常无业务逻辑 |
| `config.py` | 仅配置常量 |
| `__main__.py` | 薄入口，一行调用 |
| 无 `def` 或无可述调用关系的脚本 | 在父模块文档中提及即可 |

### 5.4 `.py` 文件头与 `.md` 的同步方式

任选其一（项目内建议统一）：

1. **完整同步**：`"""` 内与 `docs/.../*.md` 全文相同（当前 `core.py` 做法）
2. **摘要 + 链接**（推荐）：`.py` 只保留模块名、一句话职责、指向对应 `.md` 的相对链接，正文仅在 `docs/` 维护

摘要示例：

```python
"""
rag4mac.rag.core — RAG 核心：混合检索 → 规划消息 → 调 Ollama。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/core.md`](../../docs/core.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""
```

### 5.5 整理顺序建议

1. 按调用链从外到内：`web/app.py`、`cli/query.py` → `rag/core.py`（已有）→ `db/`、`ingest/`、`trace/`
2. 每完成一个模块：写入镜像路径 `.md`，更新 `.py` docstring，并将该文件加入 `SKIP_FILES`
3. 路径统一：范本 `docs/core.md` 已就位；其余模块优先写入 §5.1 镜像路径，并更新 `.py` 链接

### 5.6 `docs/` 目录结构（目标）

```text
docs/
  comment-style.md          # 本规范
  core.md                   # rag/core.py 范本（已手写）
  rag4mac/
    web/
      app.md
    cli/
      query.md
    db/
      chat.md
    ingest/
      pipeline.md
    trace/
      store.md
```
