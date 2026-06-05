"""
rag4mac.ingest.pipeline — PDF 入库：扫描 → 分块 → Ollama 嵌入 → 写入 Chroma。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/rag4mac/ingest/pipeline.md`](../../docs/rag4mac/ingest/pipeline.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import chromadb
import ollama
from pypdf import PdfReader
from tqdm import tqdm

from rag4mac import config

SKIP_DIR_NAMES = {"__pycache__", ".git", "node_modules", ".venv", "venv"}
_ollama = ollama.Client(host=config.OLLAMA_HOST)


def get_roots() -> list[Path]:
    """
    根据配置决定扫描哪些根目录。

    Returns:
        PILOT_DIRS 为 None 时 [SOURCE_ROOT]；
                    否则 SOURCE_ROOT 下各子目录路径列表
    """
    if not config.PILOT_DIRS:
        return [config.SOURCE_ROOT]
    return [config.SOURCE_ROOT / d for d in config.PILOT_DIRS]


def iter_target_files(roots: list[Path]) -> list[Path]:
    """
    递归收集待入库文件。

    Args:
        roots: 扫描根目录列表

    Returns:
        符合 CONTENT_EXTENSIONS 的文件路径，已排序
    """
    files: list[Path] = []
    for root in roots:
        if not root.exists():
            print(f"警告: 目录不存在，跳过 {root}")
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in config.CONTENT_EXTENSIONS:
                continue
            if any(part in SKIP_DIR_NAMES for part in path.parts):
                continue
            if path.name in config.SKIP_NAMES:
                continue
            if path.suffix.lower() in config.SKIP_EXTENSIONS:
                continue
            files.append(path)
    return sorted(files)


def classify_file(path: Path) -> str:
    """
    判断单个文件的入库策略。

    Args:
        path: 本地文件路径

    Returns:
        "content" 全文分块向量化 | "filename_only" 仅索引路径
    """
    ext = path.suffix.lower()
    if ext in config.CONTENT_EXTENSIONS:
        try:
            if path.stat().st_size > config.MAX_CONTENT_BYTES:
                return "filename_only"
        except OSError:
            return "filename_only"
        return "content"
    return "filename_only"


def read_text_file(path: Path) -> str:
    """
    读取纯文本文件，多编码回退。

    Args:
        path: 文本文件路径

    Returns:
        文件全文；无法解码的字符以替换符保留
    """
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def load_pdf(path: Path) -> str:
    """
    从 PDF 逐页提取文本。

    Args:
        path: PDF 文件路径

    Returns:
        各页文本用换行拼接的全文
    """
    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            parts.append(text)
    return "\n".join(parts)


def load_content(path: Path) -> str:
    """
    按扩展名分发到 PDF 或文本读取。

    Args:
        path: 待读取文件路径

    Returns:
        文件全文内容
    """
    if path.suffix.lower() == ".pdf":
        return load_pdf(path)
    return read_text_file(path)


def chunk_text(text: str) -> list[str]:
    """
    将长文本切分为固定大小块。

    Args:
        text: 原始全文

    Returns:
        分块列表；空文本返回 []；短于 CHUNK_SIZE 返回单元素列表
    """
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not text:
        return []
    if len(text) <= config.CHUNK_SIZE:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + config.CHUNK_SIZE
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = end - config.CHUNK_OVERLAP
    return chunks


def make_id(source_path: str, chunk_index: int) -> str:
    """
    生成 Chroma 文档稳定 id。

    Args:
        source_path: 相对 SOURCE_ROOT 的路径
        chunk_index: 块序号，filename_index 时为 0

    Returns:
        SHA256 前 32 位 hex，同路径同块序号幂等
    """
    raw = f"{source_path}::{chunk_index}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def rel_path(path: Path) -> str:
    """
    计算文件相对课程根目录的路径。

    Args:
        path: 绝对或相对文件路径

    Returns:
        相对 SOURCE_ROOT 的路径字符串，写入 metadata.source_path
    """
    return str(path.relative_to(config.SOURCE_ROOT))


def build_records(files: list[Path]) -> list[dict]:
    """
    将扫描到的文件列表转为 Chroma upsert 记录。

    Args:
        files: iter_target_files() 产出的路径列表

    Returns:
        每项 {id, document, metadata}，metadata 含 entry_type 等
    """
    records: list[dict] = []
    for path in files:
        rp = rel_path(path)
        mode = classify_file(path)
        ext = path.suffix.lower()
        base_meta = {
            "source_path": rp,
            "file_name": path.name,
            "file_ext": ext or "(none)",
            "chapter": path.relative_to(config.SOURCE_ROOT).parts[0],
        }

        if mode == "filename_only":
            records.append(
                {
                    "id": make_id(rp, 0),
                    "document": f"[文件索引] {rp}",
                    "metadata": {**base_meta, "entry_type": "filename_index"},
                }
            )
            continue

        try:
            content = load_content(path)
        except Exception as exc:
            print(f"解析失败，改为文件名索引: {rp} ({exc})")
            records.append(
                {
                    "id": make_id(rp, 0),
                    "document": f"[文件索引] {rp}",
                    "metadata": {**base_meta, "entry_type": "filename_index", "parse_error": str(exc)[:200]},
                }
            )
            continue

        chunks = chunk_text(content)
        if not chunks:
            records.append(
                {
                    "id": make_id(rp, 0),
                    "document": f"[空文件索引] {rp}",
                    "metadata": {**base_meta, "entry_type": "filename_index"},
                }
            )
            continue

        for i, chunk in enumerate(chunks):
            records.append(
                {
                    "id": make_id(rp, i),
                    "document": chunk,
                    "metadata": {
                        **base_meta,
                        "entry_type": "content",
                        "chunk_index": i,
                        "chunk_total": len(chunks),
                    },
                }
            )
    return records


def embed_batch(texts: list[str]) -> list[list[float]]:
    """
    批量调用 Ollama 生成 embedding。

    Args:
        texts: 待嵌入文本列表，长度不超过 EMBED_BATCH_SIZE

    Returns:
        与 texts 等长的向量列表，每向量维度为 EMBED_DIM

    Raises:
        ValueError: 任一向量维度与 EMBED_DIM 不一致
    """
    resp = _ollama.embed(model=config.EMBED_MODEL, input=texts)
    vectors = list(resp["embeddings"])
    for i, vec in enumerate(vectors):
        if len(vec) != config.EMBED_DIM:
            raise ValueError(f"向量维度异常: chunk {i} 期望 {config.EMBED_DIM}, 实际 {len(vec)}")
    return vectors


def upsert_records(collection, records: list[dict]) -> None:
    """
    分批嵌入并写入 Chroma。

    Args:
        collection: Chroma collection 实例
        records: build_records() 产出的记录列表

    """
    for i in tqdm(range(0, len(records), config.CHROMA_UPSERT_BATCH_SIZE), desc="写入 Chroma"):
        batch = records[i : i + config.CHROMA_UPSERT_BATCH_SIZE]
        texts = [r["document"] for r in batch]

        embeddings: list[list[float]] = []
        for j in range(0, len(texts), config.EMBED_BATCH_SIZE):
            sub = texts[j : j + config.EMBED_BATCH_SIZE]
            embeddings.extend(embed_batch(sub))

        collection.upsert(
            ids=[r["id"] for r in batch],
            documents=texts,
            embeddings=embeddings,
            metadatas=[r["metadata"] for r in batch],
        )


def print_summary(records: list[dict]) -> None:
    """
    在终端打印入库统计摘要。

    Args:
        records: 全部待写入记录

    """
    content = sum(1 for r in records if r["metadata"]["entry_type"] == "content")
    indexed = sum(1 for r in records if r["metadata"]["entry_type"] == "filename_index")
    print(f"\n入库摘要:")
    print(f"  内容块 (content):     {content}")
    print(f"  文件名索引 (index):   {indexed}")
    print(f"  合计:                 {len(records)}")


def get_or_replace_collection(client: chromadb.HttpClient):
    """
    获取或重建 Chroma collection。

    Args:
        client: Chroma HTTP 客户端

    Returns:
        cosine 空间、含 embed_model 元数据的 collection
    """
    if getattr(config, "REPLACE_COLLECTION", False):
        try:
            client.delete_collection(config.COLLECTION_NAME)
            print(f"已删除旧 Collection: {config.COLLECTION_NAME}")
        except Exception:
            pass
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embed_model": config.EMBED_MODEL},
    )


def main() -> int:
    """
    入库命令行入口：扫描 → 建记录 → 嵌入 → 写入 Chroma。

    Returns:
        0 成功；1 无记录可入库
    """
    roots = get_roots()
    print("入库目录:")
    for r in roots:
        print(f"  - {r}")
    print(f"文件类型: {', '.join(sorted(config.CONTENT_EXTENSIONS))}")
    print(f"大小上限: {config.MAX_CONTENT_BYTES // 1024 // 1024} MB")

    files = iter_target_files(roots)
    print(f"扫描到 {len(files)} 个文件")

    records = build_records(files)
    print_summary(records)
    if not records:
        print("没有可入库记录，退出。")
        return 1

    client = chromadb.HttpClient(host=config.CHROMA_HOST, port=config.CHROMA_PORT)
    print(f"Chroma heartbeat: {client.heartbeat()}")

    collection = get_or_replace_collection(client)
    upsert_records(collection, records)

    print(f"\n完成。Collection `{config.COLLECTION_NAME}` 当前文档数: {collection.count()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
