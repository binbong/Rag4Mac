"""
rag4mac.trace.store — 单轮 RAG trace：构建 JSON → 写 SQLite → 可选导出 Markdown。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/rag4mac/trace/store.md`](../../docs/rag4mac/trace/store.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from rag4mac import config
from rag4mac.db import chat as chat_db


def _now() -> datetime:
    """
    获取当前本地时间。

    Returns:
        用于 trace 记录的 timestamp 字段
    """
    return datetime.now()


def _hit_for_log(hit: dict, index: int) -> dict[str, Any]:
    """
    将单条检索命中精简为可 JSON 序列化的日志结构。

    Args:
        hit: 检索命中，含 document/metadata/distance/match_type/matched_keywords
        index: 在列表中的序号（从 1 开始）

    Returns:
        {index, distance, match_type, matched_keywords, entry_type,
               source_path, file_name, chapter, chunk_index, document}
    """
    meta = hit.get("metadata", {})
    return {
        "index": index,
        "distance": round(hit.get("distance", 0), 6),
        "match_type": hit.get("match_type"),
        "matched_keywords": hit.get("matched_keywords", []),
        "entry_type": meta.get("entry_type"),
        "source_path": meta.get("source_path"),
        "file_name": meta.get("file_name"),
        "chapter": meta.get("chapter"),
        "chunk_index": meta.get("chunk_index"),
        "document": hit.get("document", ""),
    }


def _sources_for_log(hits: list[dict]) -> list[dict[str, Any]]:
    """
    从命中列表提取实际写入 trace 的来源子集（过滤弱相关块）。

    Args:
        hits: 完整检索命中列表

    Returns:
        通过 MIN_RELEVANCE 过滤后的 _hit_for_log 结构列表
    """
    items: list[dict[str, Any]] = []
    for i, hit in enumerate(hits, 1):
        meta = hit.get("metadata", {})
        entry_type = meta.get("entry_type", "unknown")
        dist = hit.get("distance", 0)
        if dist > config.MIN_RELEVANCE and entry_type != "content":
            continue
        items.append(_hit_for_log(hit, i))
    return items


def build_trace_record(
    *,
    session_id: str,
    turn_id: str,
    question: str,
    history: list[dict[str, str]],
    hits: list[dict],
    embed_dim: int,
    context: str,
    messages: list[dict[str, str]],
    answer: str,
    error: str | None = None,
    rag_mode: str = "course",
    best_distance: float | None = None,
) -> dict[str, Any]:
    """
    构建单轮对话的完整 trace JSON（5 步流水线 + 配置快照）。

    Args:
        session_id: 所属会话 id
        turn_id: 轮次编号
        question: 用户原始问题
        history: 本轮之前的历史消息
        hits: 检索命中列表
        embed_dim: 查询向量维度
        context: 注入 LLM 的参考资料
        messages: 发给 Ollama 的完整消息列表
        answer: 最终回答文本
        error: 错误信息；成功时为 None
        rag_mode: "course" | "general"
        best_distance: 最佳 content 距离

    Returns:
        含 session_id, turn_id, timestamp, models, config, rag_mode,
              best_distance, steps[1..5] 的完整 trace 对象
    """
    ts = _now()
    used_sources = _sources_for_log(hits)
    all_hits = [_hit_for_log(h, i) for i, h in enumerate(hits, 1)]

    return {
        "session_id": session_id,
        "turn_id": turn_id,
        "timestamp": ts.isoformat(timespec="seconds"),
        "models": {
            "embed_model": config.EMBED_MODEL,
            "chat_model": config.CHAT_MODEL,
        },
        "config": {
            "collection": config.COLLECTION_NAME,
            "chroma_host": f"{config.CHROMA_HOST}:{config.CHROMA_PORT}",
            "top_k": config.TOP_K,
            "min_relevance": config.MIN_RELEVANCE,
            "rag_gate_threshold": config.RAG_GATE_THRESHOLD,
        },
        "rag_mode": rag_mode,
        "best_distance": best_distance,
        "steps": [
            {
                "step": 1,
                "name": "用户输入",
                "description": "接收用户问题，作为向量检索的 query",
                "input": {
                    "question": question,
                    "history_turns": len(history) // 2,
                },
                "output": {
                    "retrieval_query": question,
                },
            },
            {
                "step": 2,
                "name": "向量检索",
                "description": "将问题 embedding 后从 Chroma 检索 top-k 片段",
                "input": {
                    "query": question,
                    "embed_model": config.EMBED_MODEL,
                    "embed_dim": embed_dim,
                    "collection": config.COLLECTION_NAME,
                    "top_k": config.TOP_K,
                },
                "output": {
                    "raw_hit_count": len(hits),
                    "hits": all_hits,
                },
            },
            {
                "step": 3,
                "name": "拼接上下文",
                "description": "过滤弱相关结果，拼成 LLM 参考资料",
                "input": {
                    "hits": all_hits,
                    "min_relevance": config.MIN_RELEVANCE,
                },
                "output": {
                    "used_source_count": len(used_sources),
                    "context": context,
                    "used_sources": used_sources,
                },
            },
            {
                "step": 4,
                "name": "组装 LLM 请求",
                "description": "system + 历史对话 + 本轮 user（含参考资料）",
                "input": {
                    "system_prompt": messages[0]["content"] if messages else "",
                    "history": history,
                    "question": question,
                    "context": context,
                },
                "output": {
                    "messages": messages,
                    "message_count": len(messages),
                },
            },
            {
                "step": 5,
                "name": "LLM 生成",
                "description": "调用 Ollama 流式生成最终回答",
                "input": {
                    "chat_model": config.CHAT_MODEL,
                    "messages": messages,
                },
                "output": {
                    "answer": answer,
                    "answer_length": len(answer),
                    "error": error,
                },
            },
        ],
    }


def _fence(text: str) -> str:
    """
    转义文本中的 Markdown 代码块标记，避免导出时格式错乱。

    Args:
        text: 原始 context 文本

    Returns:
        将 ``` 替换为 ~~~ 后的安全文本
    """
    return text.replace("```", "~~~")


def render_markdown(record: dict[str, Any]) -> str:
    """
    将 trace JSON 渲染为人类可读的 Markdown 文档。

    Args:
        record: build_trace_record() 产出的 trace 对象

    Returns:
        含标题、元信息、各步骤输入输出的 Markdown 全文
    """
    lines: list[str] = []
    r = record
    lines.append(f"# 对话追踪 · Turn {r['turn_id']}")
    lines.append("")
    lines.append(f"- **时间**: {r['timestamp']}")
    lines.append(f"- **Session**: `{r['session_id']}`")
    lines.append(
        f"- **模型**: embedding=`{r['models']['embed_model']}` | chat=`{r['models']['chat_model']}`"
    )
    lines.append(
        f"- **向量库**: `{r['config']['collection']}` @ {r['config']['chroma_host']}"
    )
    lines.append(
        f"- **模式**: {r.get('rag_mode', 'course')}"
        + (
            f" | 最佳距离 `{r['best_distance']:.4f}`"
            if r.get("best_distance") is not None
            else ""
        )
    )
    lines.append("")

    for step in r["steps"]:
        n = step["step"]
        name = step["name"]
        desc = step.get("description", "")
        lines.append(f"## 步骤 {n}：{name}")
        if desc:
            lines.append(f"> {desc}")
        lines.append("")
        lines.append("**输入**")
        lines.append("")
        lines.append(
            f"```json\n{json.dumps(step.get('input', {}), ensure_ascii=False, indent=2)}\n```"
        )
        lines.append("")
        lines.append("**输出**")
        lines.append("")
        out = step.get("output", {})
        if n == 3 and isinstance(out.get("context"), str):
            lines.append("```text")
            lines.append(_fence(out["context"]))
            lines.append("```")
            rest = {k: v for k, v in out.items() if k != "context"}
            if rest:
                lines.append("")
                lines.append(
                    f"```json\n{json.dumps(rest, ensure_ascii=False, indent=2)}\n```"
                )
        else:
            lines.append(
                f"```json\n{json.dumps(out, ensure_ascii=False, indent=2)}\n```"
            )
        lines.append("")

    return "\n".join(lines)


def save_turn_trace(
    *,
    session_id: str,
    question: str,
    history: list[dict[str, str]],
    hits: list[dict],
    embed_dim: int,
    context: str,
    messages: list[dict[str, str]],
    answer: str,
    sources: list[dict] | None = None,
    error: str | None = None,
    rag_mode: str = "course",
    best_distance: float | None = None,
) -> dict[str, Any]:
    """
    保存单轮对话 trace 到 SQLite（Web/CLI 结束时调用）。

    Args:
        session_id: 会话 id；"cli" 用于命令行
        question: 用户原始问题
        history: 历史消息
        hits: 检索命中
        embed_dim: 向量维度；跳过检索时为 0
        context: 参考资料正文
        messages: Ollama 消息列表
        answer: 回答文本
        sources: 来源面板数据；None 时从 hits 推导
        error: 错误信息
        rag_mode: "course" | "general"
        best_distance: 门控距离

    Returns:
        {turn_id, trace_id, session_id, created_at}，供前端 done 事件展示
    """
    turn_id = chat_db.next_turn_id(session_id)
    record = build_trace_record(
        session_id=session_id,
        turn_id=turn_id,
        question=question,
        history=history,
        hits=hits,
        embed_dim=embed_dim,
        context=context,
        messages=messages,
        answer=answer,
        error=error,
        rag_mode=rag_mode,
        best_distance=best_distance,
    )

    log_hits = [_hit_for_log(h, i) for i, h in enumerate(hits, 1)]
    log_sources = sources if sources is not None else _sources_for_log(hits)

    saved = chat_db.save_trace_turn(
        session_id=session_id,
        turn_id=turn_id,
        question=question,
        answer=answer,
        rag_mode=rag_mode,
        best_distance=best_distance,
        embed_model=config.EMBED_MODEL,
        chat_model=config.CHAT_MODEL,
        source_count=len(log_sources),
        context=context,
        sources=log_sources,
        hits=log_hits,
        trace_record=record,
        error=error,
    )

    return {
        "turn_id": turn_id,
        "trace_id": saved["id"],
        "session_id": session_id,
        "created_at": saved["created_at"],
    }
