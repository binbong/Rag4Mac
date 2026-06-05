# Rag4Mac

本地 RAG 课程知识库：Ollama 嵌入 + Chroma 检索 + FastAPI Web UI。

## 目录结构

```
Rag4Mac/
├── rag4mac/              # 应用代码
│   ├── config.py         # 公开默认配置（可环境变量覆盖）
│   ├── config_local.example.py
│   ├── web/              # FastAPI + SSE
│   ├── rag/              # 混合检索与生成
│   ├── db/               # SQLite 对话与 trace
│   ├── trace/            # 追踪记录
│   ├── ingest/           # PDF 入库
│   └── cli/              # 命令行问答
├── static/               # 前端静态资源
├── data/                 # SQLite 与 PDF（本地，不提交）
├── logs/                 # 运行日志（本地，不提交）
└── requirements.txt
```

## 快速开始

```bash
# 1. 安装依赖
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. 本地私密配置（Ollama 地址、PDF 目录、Chroma collection 名）
cp rag4mac/config_local.example.py rag4mac/config_local.py
# 编辑 config_local.py

# 3. 启动 Chroma（示例：Docker）
# docker run -p 8000:8000 chromadb/chroma

# 4. 入库 PDF（需 Chroma + Ollama）
python -m rag4mac.ingest

# 5. 启动 Web UI → http://127.0.0.1:7860
python -m rag4mac

# 命令行问答
python -m rag4mac.cli "RAG 是什么"
```

## 配置说明

| 方式 | 用途 |
|------|------|
| `rag4mac/config_local.py` | 本地路径、Ollama/Chroma 地址（**不提交 Git**） |
| 环境变量 | `RAG4MAC_SOURCE_ROOT`、`RAG4MAC_OLLAMA_HOST`、`RAG4MAC_COLLECTION` 等 |
| `rag4mac/config.py` | 公开默认值，克隆后可直接用 |

**请勿将 PDF 课件、Chroma 向量数据、对话数据库上传到 GitHub。**

## 文档

详见 [`docs/index.md`](docs/index.md)。
