"""
rag4mac.cli.query — 命令行 RAG 问答：检索 → 生成 → 写 trace。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/rag4mac/cli/query.md`](../../docs/rag4mac/cli/query.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""

from __future__ import annotations

import argparse
import sys

from rag4mac import config
from rag4mac.rag import core as rag
from rag4mac.trace import store as trace_log


def print_hits(hits: list[dict]) -> None:
    """
    在终端打印检索命中摘要。

    Args:
        hits: retrieve() 返回的命中列表

    """
    print("\n--- 检索结果 ---")
    for i, hit in enumerate(hits, 1):
        meta = hit["metadata"]
        preview = hit["document"][:100].replace("\n", " ")
        match = hit.get("match_type", "vector")
        kw = hit.get("matched_keywords") or []
        kw_s = f" kw={kw}" if kw else ""
        print(
            f"[{i}] dist={hit['distance']:.4f} match={match}{kw_s} "
            f"type={meta.get('entry_type')} "
            f"file={meta.get('source_path')}"
        )
        print(f"     {preview}...")


def main() -> int:
    """
    CLI 主入口：解析参数 → 检索/plan → 可选生成 → 写 trace。

    Args:
        question: 位置参数，要问的问题；省略时交互输入
        --top-k: 检索条数，默认 config.TOP_K
        --no-llm: 只检索并打印上下文，不调用 LLM

    Returns:
        0 成功；1 问题为空或「直接回答」后无内容
    """
    parser = argparse.ArgumentParser(description="RAG 课程知识库问答")
    parser.add_argument("question", nargs="?", help="要问的问题")
    parser.add_argument("--top-k", type=int, default=config.TOP_K, help="检索条数")
    parser.add_argument("--no-llm", action="store_true", help="只检索，不调用 LLM")
    args = parser.parse_args()

    question = args.question
    if not question:
        question = input("请输入问题: ").strip()
    if not question:
        print("问题不能为空。")
        return 1

    original_question = question.strip()
    question, force_direct = rag.parse_direct_answer(original_question)
    if force_direct and not question:
        print("请在「直接回答」后写上你的问题，例如：直接回答 写一个快排")
        return 1

    print(f"问题: {original_question}")
    print(f"Embedding: {config.EMBED_MODEL} | LLM: {config.CHAT_MODEL}")

    if force_direct:
        print("\n[直接回答] 跳过检索")
        hits: list[dict] = []
        embed_dim = 0
        plan = rag.plan_rag(question, hits, force_general=True)
    else:
        retrieval = rag.retrieve(question, top_k=args.top_k)
        hits = retrieval.hits
        embed_dim = retrieval.embed_dim
        if retrieval.keywords:
            print(f"关键词: {retrieval.keywords}")
        print_hits(hits)
        plan = rag.plan_rag(question, hits)

    print(f"\n模式: {plan.mode} | 最佳距离: {plan.best_distance:.4f}")

    if args.no_llm:
        print("\n--- 拼接上下文 ---")
        print(plan.context)
        return 0

    print("\n--- 生成回答 ---")
    if plan.user_forced:
        print("[直接回答] 已跳过课程检索，大模型直接生成\n")
    elif plan.mode == "general":
        print("[通用回答] 未命中课程资料，大模型直接生成\n")
    answer = rag.generate_answer(
        question,
        plan.context,
        mode=plan.mode,
        user_forced=plan.user_forced,
    )
    print(answer)

    paths = trace_log.save_turn_trace(
        session_id="cli",
        question=original_question,
        history=[],
        hits=plan.hits,
        embed_dim=embed_dim,
        context=plan.context,
        messages=plan.messages,
        answer=answer,
        sources=plan.sources,
        rag_mode=plan.mode,
        best_distance=plan.best_distance,
    )
    print(f"\n--- 追踪已写入 SQLite ---")
    print(f"  trace_id: {paths['trace_id']}")
    print(f"  turn_id:  {paths['turn_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
