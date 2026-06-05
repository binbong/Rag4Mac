"""
rag4mac.rag.core — RAG 核心：混合检索 → 规划消息 → 调 Ollama。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/core.md`](../../docs/core.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""


from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

import chromadb
import ollama

from rag4mac import config

RagMode = Literal["course", "general"]
MatchType = Literal["both", "keyword", "vector"]

COURSE_SYSTEM_PROMPT = """你是课程知识库助手，根据提供的参考资料回答问题。
规则：
1. 只依据参考资料作答；资料不足时明确说「资料中未找到相关信息」。
2. 回答使用中文，条理清晰，必要时用 Markdown 格式（标题、列表、表格、代码块）。
3. 不要编造参考资料里没有的内容。"""

GENERAL_SYSTEM_PROMPT = """你是通用编程与学习助手。本轮未使用课程资料，请用通用知识直接回答。
规则：
1. 回答使用中文，条理清晰，使用 Markdown（标题、列表、代码块等）。
2. 写代码时给出完整示例，放入 Markdown 代码块并标注语言（如 ```python）。
3. 不要假装引用了课程讲义或 PDF。"""

GENERAL_ANSWER_PREFIX = (
    "> **通用回答**：未命中课程资料，以下由大模型直接生成。\n\n"
)

USER_DIRECT_ANSWER_PREFIX = (
    "> **直接回答**：已跳过课程检索，以下由大模型直接生成。\n\n"
)

_DIRECT_ANSWER_TRIGGER = "直接回答"
_DIRECT_ANSWER_SEPARATORS = "：:，, \t"

# 不参与 $contains 字面匹配的词（口语/疑问/虚词）
_KEYWORD_STOPWORDS_ZH = {
    "给我讲讲",
    "讲讲",
    "介绍一下",
    "什么是",
    "什么叫",
    "是什么",
    "怎么",
    "如何",
    "为什么",
    "请问",
    "告诉我",
    "说说",
    "一下",
    "关于",
    "有没有",
    "能不能",
    "可以吗",
    "是否",
    "直接回答",
    "我们",
    "你们",
    "他们",
    "这个",
    "那个",
    "东西",
    "意思",
    "原理",
    "概念",
    "方法",
    "步骤",
    "帮我",
    "给我",
    "中的",
    "里面",
    "以及",
    "或者",
    "通过",
    "进行",
    "使用",
    "一个",
    "一些",
}

_KEYWORD_PREFIXES_ZH = (
    "什么是",
    "什么叫",
    "是什么",
    "如何",
    "怎么",
    "请你",
    "请问",
    "给我",
    "帮我",
)

_ollama = ollama.Client(host=config.OLLAMA_HOST)


@dataclass
class RetrieveResult:
    """
    retrieve() 的返回值，封装检索结果。

    Attributes:
        hits: 命中列表，每项含 document/metadata/distance/match_type/matched_keywords
        embed_dim: 查询向量的维度，用于 trace 记录
        keywords: 从问题抽出的索引词，供前端来源面板展示
    """

    hits: list[dict]
    embed_dim: int
    keywords: list[str] = field(default_factory=list)


@dataclass
class RagPlan:
    """
    plan_rag() 的返回值，本轮 RAG 流水线全部中间结果。

    Attributes:
        mode: RagMode；业务含义见 decide_mode() 与 plan_rag() 的 docstring
        best_distance: 最佳 content 块 cosine 距离；-1.0 表示用户强制跳过检索
        hits: 原始检索命中（与 RetrieveResult.hits 相同结构）
        context: 拼给 LLM 的参考资料正文
        sources: 前端来源面板 JSON 列表
        messages: 发给 Ollama 的完整消息数组 [{role, content}, ...]
        user_forced: True 表示用户以「直接回答」开头，跳过了检索
    """

    mode: RagMode
    best_distance: float
    hits: list[dict]
    context: str
    sources: list[dict[str, Any]]
    messages: list[dict[str, str]]
    user_forced: bool = False


def parse_direct_answer(question: str) -> tuple[str, bool]:
    """
    解析用户是否要求跳过检索，直接让 LLM 回答。

    Args:
        question: 用户原始输入，可能以「直接回答」开头

    Returns:
        二元组 (清理后的问题, 是否跳过检索)。仅当去空白后最前面为「直接回答」时，
        第二项为 True。
    """
    q = question.strip()
    if not q.startswith(_DIRECT_ANSWER_TRIGGER):
        return q, False
    rest = q[len(_DIRECT_ANSWER_TRIGGER) :].lstrip(_DIRECT_ANSWER_SEPARATORS)
    return rest.strip(), True


def general_answer_prefix(*, user_forced: bool = False) -> str:
    """
    返回 general 模式回答前的 Markdown 提示条。

    Args:
        user_forced: True 用「直接回答」前缀；False 用「通用回答」前缀

    Returns:
        带 > 引用的 Markdown 段落，拼在 LLM 回答最前面

    Note:
        仅当 RagPlan.mode=="general" 时由调用方拼接；
        user_forced 区分「直接回答」与检索未过门控两种 general 场景。
    """
    if user_forced:
        return USER_DIRECT_ANSWER_PREFIX
    return GENERAL_ANSWER_PREFIX


def _normalize_chinese_token(token: str) -> str:
    """去掉「什么是」「怎么」等前缀，便于 $contains 匹配核心词。"""
    text = token
    for prefix in _KEYWORD_PREFIXES_ZH:
        if text.startswith(prefix) and len(text) > len(prefix) + 1:
            text = text[len(prefix) :]
    return text


def extract_keywords(question: str) -> list[str]:
    """
    从问题中提取用于 Chroma 原文 $contains 字面匹配的词。

    Args:
        question: 用户问题原文

    Returns:
        英文词 + 中文词，去重后最多 HYBRID_KEYWORD_MAX 个
    """
    text = question.strip()
    keywords: list[str] = []
    seen: set[str] = set()

    for word in re.findall(r"[A-Za-z]{2,}", text):
        if word not in seen:
            seen.add(word)
            keywords.append(word)

    chinese_text = re.sub(r"[A-Za-z]+", " ", text)
    for token in re.findall(r"[\u4e00-\u9fff]{2,}", chinese_text):
        token = _normalize_chinese_token(token)
        if len(token) < 2 or token in _KEYWORD_STOPWORDS_ZH:
            continue
        if token not in seen:
            seen.add(token)
            keywords.append(token)

    return keywords[: config.HYBRID_KEYWORD_MAX]


def _hit_key(meta: dict) -> str:
    """返回 Chroma 块去重键 ``source_path:chunk_index``。"""
    return f"{meta.get('source_path', '')}:{meta.get('chunk_index', '')}"


def embed_query(question: str) -> list[float]:
    """
    调用 Ollama 将用户问题转为 embedding 向量。

    Args:
        question: 检索 query 文本

    Returns:
        长度为 EMBED_DIM 的浮点向量。
    """
    resp = _ollama.embed(model=config.EMBED_MODEL, input=question)
    return list(resp["embeddings"][0])


def _retrieve_vector(
    collection: chromadb.Collection,
    vec: list[float],
    top_k: int,
) -> list[dict]:
    """
    向量语义检索：按 cosine 距离从 Chroma 取 top_k 条。

    Args:
        collection: 已连接的 Chroma collection
        vec: 查询 embedding 向量
        top_k: 最多返回条数

    Returns:
        每项含 document, metadata, distance, match_type="vector",
                    match_priority=2, matched_keywords=[]
    """
    results = collection.query(
        query_embeddings=[vec],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )
    hits: list[dict] = []
    for doc, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        hits.append(
            {
                "document": doc,
                "metadata": meta,
                "distance": dist,
                "match_type": "vector",
                "match_priority": 2,
                "matched_keywords": [],
            }
        )
    return hits


def _retrieve_keyword(
    collection: chromadb.Collection,
    keywords: list[str],
) -> dict[str, dict]:
    """
    关键词字面检索：在 Chroma document 字段上做 $contains 匹配。

    Args:
        collection: 已连接的 Chroma collection
        keywords: extract_keywords() 产出的词列表

    Returns:
        键为 _hit_key(metadata)，值为
            {document, metadata, matched_keywords}，无 distance（合并时合成）
    """
    found: dict[str, dict] = {}
    for kw in keywords:
        try:
            result = collection.get(
                where_document={"$contains": kw},
                limit=config.HYBRID_KEYWORD_LIMIT,
                include=["documents", "metadatas"],
            )
        except Exception:
            continue
        for doc, meta in zip(result["documents"], result["metadatas"]):
            if meta.get("entry_type") != "content":
                continue
            key = _hit_key(meta)
            if key not in found:
                found[key] = {
                    "document": doc,
                    "metadata": meta,
                    "matched_keywords": [kw],
                }
            elif kw not in found[key]["matched_keywords"]:
                found[key]["matched_keywords"].append(kw)
    return found


def _merge_hybrid_hits(
    vector_hits: list[dict],
    keyword_hits: dict[str, dict],
    top_k: int,
) -> list[dict]:
    """
    合并向量路与关键词路，按优先级去重排序后取 top_k。

    Args:
        vector_hits: _retrieve_vector() 返回值
        keyword_hits: _retrieve_keyword() 返回值
        top_k: 最终保留条数上限

    Returns:
        合并后的命中列表，match_type 为 both/keyword/vector，
                    match_priority 0/1/2 越小越优先，distance 越小越相关

    Note:
        P0 both    — 向量 + 关键词都命中；distance 用向量距离
        P1 keyword — 仅关键词命中；distance 用 HYBRID_KEYWORD_DISTANCE
        P2 vector  — 仅向量命中；distance 用向量距离
    """
    vector_by_key = {_hit_key(h["metadata"]): h for h in vector_hits}
    all_keys = set(vector_by_key) | set(keyword_hits)

    merged: list[dict] = []
    for key in all_keys:
        vector_hit = vector_by_key.get(key)
        keyword_hit = keyword_hits.get(key)

        if vector_hit and keyword_hit:
            merged.append(
                {
                    "document": vector_hit["document"],
                    "metadata": vector_hit["metadata"],
                    "distance": vector_hit["distance"],
                    "match_type": "both",
                    "match_priority": 0,
                    "matched_keywords": keyword_hit["matched_keywords"],
                }
            )
        elif keyword_hit:
            merged.append(
                {
                    "document": keyword_hit["document"],
                    "metadata": keyword_hit["metadata"],
                    "distance": config.HYBRID_KEYWORD_DISTANCE,
                    "match_type": "keyword",
                    "match_priority": 1,
                    "matched_keywords": keyword_hit["matched_keywords"],
                }
            )
        elif vector_hit:
            merged.append(
                {
                    "document": vector_hit["document"],
                    "metadata": vector_hit["metadata"],
                    "distance": vector_hit["distance"],
                    "match_type": "vector",
                    "match_priority": 2,
                    "matched_keywords": [],
                }
            )

    merged.sort(
        key=lambda h: (
            h["match_priority"],
            0 if h["metadata"].get("entry_type") == "content" else 1,
            -len(h.get("matched_keywords") or []),
            h["distance"],
        )
    )
    return merged[:top_k]


def retrieve(question: str, top_k: int | None = None) -> RetrieveResult:
    """
    混合检索主入口：向量语义 + 可选关键词字面，合并后返回。

    Args:
        question: 用户问题，同时作为 embedding query 和关键词抽取源
        top_k: 返回条数上限；None 时使用 config.TOP_K

    Returns:
        hits 命中列表、embed_dim 向量维度、keywords 索引词
    """
    k = top_k or config.TOP_K
    client = chromadb.HttpClient(host=config.CHROMA_HOST, port=config.CHROMA_PORT)
    collection = client.get_collection(config.COLLECTION_NAME)

    vec = embed_query(question)
    vector_hits = _retrieve_vector(collection, vec, k)

    keywords = extract_keywords(question)
    if config.HYBRID_KEYWORD_ENABLED and keywords:
        keyword_hits = _retrieve_keyword(collection, keywords)
        hits = _merge_hybrid_hits(vector_hits, keyword_hits, k)
    else:
        hits = vector_hits
        hits.sort(
            key=lambda h: (
                0 if h["metadata"].get("entry_type") == "content" else 1,
                h["distance"],
            )
        )

    return RetrieveResult(hits=hits, embed_dim=len(vec), keywords=keywords)


def best_content_distance(hits: list[dict]) -> float:
    """
    计算所有 PDF 正文块（entry_type=content）中的最小 cosine 距离。

    Args:
        hits: retrieve() 返回的命中列表

    Returns:
        最小 distance；无 content 块时返回 999.0，用于触发 general 模式
    """
    content_hits = [
        h for h in hits if h["metadata"].get("entry_type") == "content"
    ]
    if not content_hits:
        return 999.0
    return min(h["distance"] for h in content_hits)


def decide_mode(hits: list[dict]) -> RagMode:
    """
    根据最佳 content 距离返回本轮 RagMode。

    Args:
        hits: 检索命中列表

    Returns:
        "course" 或 "general"

    Note:
        course：best_content_distance(hits) <= config.RAG_GATE_THRESHOLD，
                表示检索到足够相关的课程 PDF 块，后续会注入参考资料。
        general：超过门控阈值，表示未命中足够相关的课程资料，
                后续不注入 PDF，按通用对话回答。
    """
    if best_content_distance(hits) > config.RAG_GATE_THRESHOLD:
        return "general"
    return "course"


_MATCH_TYPE_LABEL = {
    "both": "双路命中",
    "keyword": "字面命中",
    "vector": "仅语义",
}


def format_sources(hits: list[dict], mode: RagMode = "course") -> list[dict[str, Any]]:
    """
    将检索命中转为前端来源面板所需的 JSON 结构。

    Args:
        hits: 检索命中列表
        mode: "general" 时直接返回空列表

    Returns:
        每项含 index, distance, entry_type, match_type, match_label,
                    matched_keywords, source_path, file_name, chapter, preview
    """
    if mode != "course":
        return []

    sources: list[dict[str, Any]] = []
    for i, hit in enumerate(hits, 1):
        meta = hit["metadata"]
        entry_type = meta.get("entry_type", "unknown")
        dist = hit["distance"]
        if dist > config.MIN_RELEVANCE and entry_type != "content":
            continue

        doc = hit["document"]
        match_type = hit.get("match_type", "vector")
        sources.append(
            {
                "index": i,
                "distance": round(dist, 4),
                "entry_type": entry_type,
                "match_type": match_type,
                "match_label": _MATCH_TYPE_LABEL.get(match_type, match_type),
                "matched_keywords": hit.get("matched_keywords", []),
                "source_path": meta.get("source_path", "unknown"),
                "file_name": meta.get("file_name", ""),
                "chapter": meta.get("chapter", ""),
                "preview": doc[:400] + ("..." if len(doc) > 400 else ""),
            }
        )
    return sources


def build_context(hits: list[dict], mode: RagMode = "course") -> str:
    """
    过滤弱相关块，拼接成注入 LLM 的参考资料正文。

    Args:
        hits: 检索命中列表
        mode: 本轮 RagMode，由 decide_mode 或 force_general 决定

    Returns:
        多段参考资料文本，段间空行分隔；无足够相关结果时返回提示语

    Note:
        mode=="course"：过滤弱相关块后拼接课程 PDF 正文，注入 LLM prompt。
        mode=="general"：不注入 PDF，返回固定占位「（未使用课程资料）」。
    """
    if mode != "course":
        return "（未使用课程资料）"

    if not hits:
        return "（无检索结果）"

    parts: list[str] = []
    for i, hit in enumerate(hits, 1):
        meta = hit["metadata"]
        entry_type = meta.get("entry_type", "unknown")
        source = meta.get("source_path", "unknown")
        dist = hit["distance"]
        if dist > config.MIN_RELEVANCE and entry_type != "content":
            continue

        label = "内容" if entry_type == "content" else "文件索引"
        match_type = hit.get("match_type", "vector")
        match_note = _MATCH_TYPE_LABEL.get(match_type, match_type)
        kw = hit.get("matched_keywords") or []
        kw_note = f", 匹配词={','.join(kw)}" if kw else ""
        parts.append(
            f"【资料{i}】({label}, {match_note}, 相关度={dist:.3f}{kw_note})\n"
            f"来源: {source}\n"
            f"{hit['document']}"
        )
    return "\n\n".join(parts) if parts else "（无足够相关的检索结果）"


def build_messages(
    question: str,
    context: str,
    history: list[dict[str, str]] | None = None,
    mode: RagMode = "course",
) -> list[dict[str, str]]:
    """
    组装发给 Ollama 的 messages 数组。

    Args:
        question: 用户本轮实际问题（已去掉「直接回答」前缀）
        context: build_context() 产出的参考资料文本
        history: 历史对话 [{role, content}, ...]；None 表示无历史
        mode: "course" 时 user 消息含参考资料；"general" 时仅含问题

    Returns:
        [system, ...history(最多10轮), user]
    """
    system_prompt = (
        COURSE_SYSTEM_PROMPT if mode == "course" else GENERAL_SYSTEM_PROMPT
    )
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]

    if history:
        for msg in history[-10:]:
            role = msg.get("role", "")
            content = msg.get("content", "").strip()
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})

    if mode == "course":
        user_prompt = f"""参考资料：
{context}

问题：{question}"""
    else:
        user_prompt = question

    messages.append({"role": "user", "content": user_prompt})
    return messages


def plan_rag(
    question: str,
    hits: list[dict],
    history: list[dict[str, str]] | None = None,
    *,
    force_general: bool = False,
) -> RagPlan:
    """
    根据检索结果规划本轮 RAG：判定模式、拼上下文、格式化来源、组装 messages。

    Args:
        question: 用户实际问题文本
        hits: 检索命中；force_general=True 时可为空列表
        history: 会话历史消息，供多轮对话上下文
        force_general: True 时跳过 decide_mode，直接 general（见 parse_direct_answer）

    Returns:
        含 mode, best_distance, hits, context, sources, messages, user_forced

    Note:
        force_general=True 通常来自用户句首「直接回答」，不注入课程 PDF。
        否则由 decide_mode() 按检索距离决定 course / general。
    """
    if force_general:
        mode: RagMode = "general"
        best_distance = -1.0
        user_forced = True
    else:
        mode = decide_mode(hits)
        best_distance = best_content_distance(hits)
        user_forced = False
    context = build_context(hits, mode)
    sources = format_sources(hits, mode)
    messages = build_messages(question, context, history, mode)
    return RagPlan(
        mode=mode,
        best_distance=best_distance,
        hits=hits,
        context=context,
        sources=sources,
        messages=messages,
        user_forced=user_forced,
    )


def generate_answer(
    question: str,
    context: str,
    history: list[dict[str, str]] | None = None,
    mode: RagMode = "course",
    *,
    user_forced: bool = False,
) -> str:
    """
    非流式调用 Ollama 生成完整回答（CLI 使用）。

    Args:
        question: 用户问题
        context: 参考资料正文
        history: 历史对话；None 表示单轮
        mode: "course" | "general"
        user_forced: general 模式下是否用「直接回答」前缀

    Returns:
        完整回答文本；general 模式含 Markdown 提示前缀
    """
    messages = build_messages(question, context, history, mode)
    resp = _ollama.chat(model=config.CHAT_MODEL, messages=messages)
    answer = resp["message"]["content"]
    if mode == "general":
        return general_answer_prefix(user_forced=user_forced) + answer
    return answer


def stream_messages(messages: list[dict[str, str]]) -> Iterator[str]:
    """
    流式调用 Ollama，逐 token 产出回答片段。

    Args:
        messages: build_messages() 产出的完整消息列表

    Returns:
        每次 yield 一段增量文本（可能为空串的 chunk 已过滤）
    """
    stream = _ollama.chat(model=config.CHAT_MODEL, messages=messages, stream=True)
    for chunk in stream:
        content = chunk.get("message", {}).get("content", "")
        if content:
            yield content


def stream_answer(
    question: str,
    context: str,
    history: list[dict[str, str]] | None = None,
    mode: RagMode = "course",
    *,
    user_forced: bool = False,
) -> Iterator[str]:
    """
    流式生成回答：general 模式先 yield 前缀，再 yield LLM token。

    Args:
        question: 用户问题
        context: 参考资料正文
        history: 历史对话
        mode: "course" | "general"
        user_forced: general 模式下是否用「直接回答」前缀

    Returns:
        先可能 yield 前缀，再 yield LLM 增量文本
    """
    messages = build_messages(question, context, history, mode)
    if mode == "general":
        yield general_answer_prefix(user_forced=user_forced)
    yield from stream_messages(messages)
