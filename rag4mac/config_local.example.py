"""
本地私密配置示例。

用法:
    cp rag4mac/config_local.example.py rag4mac/config_local.py
    # 编辑 config_local.py 填入你的路径与地址

config_local.py 已在 .gitignore 中，不会上传到 GitHub。
"""

from pathlib import Path

# PDF 课程资料根目录
SOURCE_ROOT = Path("/path/to/your/pdfs")

# Ollama 服务地址（本机或局域网）
OLLAMA_HOST = "http://127.0.0.1:11434"

# Chroma collection 名称（入库与检索需一致）
COLLECTION_NAME = "rag4mac"

# 可选：覆盖默认模型
# EMBED_MODEL = "qwen3-embedding:8b"
# CHAT_MODEL = "deepseek-r1:14b"
