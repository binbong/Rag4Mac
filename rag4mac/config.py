"""
Rag4Mac 共享配置：入库、检索、Web、CLI 共用。

公开默认值适合克隆后直接改；本地私密项请复制 config_local.example.py 为
config_local.py（已 gitignore），或通过环境变量覆盖。
"""

from __future__ import annotations

import os
from pathlib import Path

# ── 项目路径（rag4mac/ 的上一级即仓库根）──
ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "logs"
STATIC_DIR = ROOT_DIR / "static"

# --- 数据源 ---
SOURCE_ROOT = Path(os.environ.get("RAG4MAC_SOURCE_ROOT", DATA_DIR / "pdfs"))

# 子目录列表；None 表示扫描 SOURCE_ROOT 全目录
PILOT_DIRS = None

# --- Ollama ---
OLLAMA_HOST = os.environ.get("RAG4MAC_OLLAMA_HOST", "http://127.0.0.1:11434")
EMBED_MODEL = os.environ.get("RAG4MAC_EMBED_MODEL", "qwen3-embedding:8b")
EMBED_DIM = 4096
CHAT_MODEL = os.environ.get("RAG4MAC_CHAT_MODEL", "deepseek-r1:14b")

# --- RAG 查询 ---
TOP_K = 6
# cosine distance，越小越相关
MIN_RELEVANCE = 0.55  # 拼上下文/来源面板时过滤弱相关块（filename_index 除外）
RAG_GATE_THRESHOLD = 0.40  # 最佳 content 距离超过此值 → 整轮走 general，不注入资料

# --- 混合检索：向量语义 + Chroma 原文 $contains 字面匹配 ---
HYBRID_KEYWORD_ENABLED = True
HYBRID_KEYWORD_MAX = 3  # 从问题中最多取几个词做字面匹配
HYBRID_KEYWORD_LIMIT = 10  # 每个词最多从 Chroma 捞几条
# P1（仅关键词命中）：提问的词在 PDF 原文出现过，但向量未优先召回
HYBRID_KEYWORD_DISTANCE = 0.38

# --- Chroma ---
CHROMA_HOST = os.environ.get("RAG4MAC_CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.environ.get("RAG4MAC_CHROMA_PORT", "8000"))
COLLECTION_NAME = os.environ.get("RAG4MAC_COLLECTION", "rag4mac")

# --- 文件策略 ---
CONTENT_EXTENSIONS = {".pdf"}
SKIP_EXTENSIONS = {".pyc", ".ipynb", ".DS_Store", ".csv", ".tsv"}
SKIP_NAMES = {".DS_Store", "Thumbs.db"}

# 超过此大小的文件不做全文向量化，仅记录文件名
MAX_CONTENT_BYTES = 15 * 1024 * 1024  # 15 MB（覆盖全部 PDF）

# 入库前删除并重建 collection（覆盖旧数据）
REPLACE_COLLECTION = True

# --- 分块 ---
CHUNK_SIZE = 900
CHUNK_OVERLAP = 150

# --- 入库批大小 ---
EMBED_BATCH_SIZE = 8
CHROMA_UPSERT_BATCH_SIZE = 50

# --- Web UI ---
WEB_HOST = "127.0.0.1"
WEB_PORT = 7860
APP_TITLE = "Rag4Mac · 课程知识库"

# --- 对话追踪日志 ---
TRACE_LOG_DIR = LOGS_DIR

# --- 对话 SQLite（免登录，本地单用户）---
CHAT_DB_PATH = DATA_DIR / "rag4mac.db"

# 本地私密覆盖（不提交 Git）：rag4mac/config_local.py
try:
    from rag4mac.config_local import *  # noqa: F403
except ImportError:
    pass
