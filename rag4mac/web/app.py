"""
rag4mac.web.app — FastAPI Web UI：静态页、会话 API、SSE 流式 RAG 聊天。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/rag4mac/web/app.md`](../../docs/rag4mac/web/app.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""

from __future__ import annotations

import json
import time

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from rag4mac import config
from rag4mac.db import chat as chat_db
from rag4mac.rag import core as rag
from rag4mac.trace import store as trace_log

STATIC_DIR = config.STATIC_DIR

app = FastAPI(title=config.APP_TITLE)


@app.middleware("http")
async def disable_static_cache(request, call_next):
    """
    HTTP 中间件：开发期禁止浏览器缓存 /static 资源。

    Args:
        request: FastAPI Request
        call_next: 下一个中间件或路由处理器

    Returns:
        Response: 对 /static/* 响应附加 Cache-Control: no-cache
    """
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class HistoryMessage(BaseModel):
    """
    历史消息体（POST /api/chat 的 history 数组元素）。

    Attributes:
        role: "user" | "assistant"
        content: 消息正文
    """

    role: str
    content: str


class ChatRequest(BaseModel):
    """
    POST /api/chat 请求体。

    Attributes:
        question: 用户问题，1~4000 字
        history: 本轮之前的对话历史
        session_id: 会话 id；不传则服务端自动创建
    """

    question: str = Field(min_length=1, max_length=4000)
    history: list[HistoryMessage] = Field(default_factory=list)
    session_id: str | None = None


@app.get("/")
async def index() -> FileResponse:
    """
    返回前端单页应用入口。

    Returns:
        FileResponse: static/index.html
    """
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/config")
async def get_config() -> dict:
    """
    返回前端展示用的运行配置。

    Returns:
        {title, embed_model, chat_model, collection, top_k,
               rag_gate_threshold, hybrid_keyword_enabled}
    """
    return {
        "title": config.APP_TITLE,
        "embed_model": config.EMBED_MODEL,
        "chat_model": config.CHAT_MODEL,
        "collection": config.COLLECTION_NAME,
        "top_k": config.TOP_K,
        "rag_gate_threshold": config.RAG_GATE_THRESHOLD,
        "hybrid_keyword_enabled": config.HYBRID_KEYWORD_ENABLED,
    }


@app.on_event("startup")
async def startup() -> None:
    """
    应用启动钩子：初始化 SQLite 表结构。

    """
    chat_db.init_db()


@app.get("/api/sessions")
async def list_sessions() -> list[dict]:
    """
    获取侧边栏会话列表。

    Returns:
        [{id, title, createdAt, updatedAt, messageCount}, ...]
    """
    return chat_db.list_sessions()


@app.post("/api/sessions")
async def create_session() -> dict:
    """
    新建空会话。

    Returns:
        {id, createdAt, updatedAt, messages=[], lastSources=[]}
    """
    return chat_db.create_session()


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str) -> dict:
    """
    获取指定会话的消息历史。

    Args:
        session_id: 路径参数，会话 id

    Returns:
        完整会话对象

    Raises:
        HTTPException: 404 会话不存在
    """
    session = chat_db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="session not found")
    return session


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    """
    删除会话及其消息、trace。

    Args:
        session_id: 路径参数，会话 id

    Returns:
        {ok: bool} 是否删除成功
    """
    ok = chat_db.delete_session(session_id)
    return {"ok": ok}


def _sse(event: str, data: dict) -> str:
    """
    格式化为 SSE（Server-Sent Events）单条事件字符串。

    Args:
        event: 事件名，如 status / token / done
        data: 序列化为 JSON 的负载对象

    Returns:
        "event: ...\ndata: ...\n\n" 格式文本
    """
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    """
    聊天主接口：检索 → SSE 流式生成 → 持久化。

    Args:
        req: ChatRequest，含 question、history、session_id

    Returns:
        StreamingResponse: text/event-stream，依次推送
            status → mode → sources → token* → done（或 error）

    SSE 事件负载说明:
        status: {message, phase} phase=retrieve|skip|llm
        phase: {phase, ms} 阶段耗时
        mode: {mode, best_distance, label}
        sources: {items, mode, keywords}
        token: {content} 增量文本
        done: {trace, session, mode, label, timing}
        error: {message, trace, timing}
    """
    original_question = req.question.strip()
    question, force_direct = rag.parse_direct_answer(original_question)
    history = [{"role": m.role, "content": m.content} for m in req.history]
    session_id = chat_db.ensure_session(req.session_id)

    def event_stream():
        """
        SSE 生成器：驱动检索、流式生成、trace 持久化。

        Returns:
            多次 yield 的 SSE 事件字符串。
        """
        answer = ""
        error_msg = None
        retrieval = None
        context = ""
        messages: list[dict[str, str]] = []
        trace_paths: dict[str, str] = {}
        t0 = time.perf_counter()
        retrieve_ms = 0
        llm_ms = 0
        retrieve_skipped = force_direct

        try:
            if force_direct and not question:
                raise ValueError("请在「直接回答」后写上你的问题，例如：直接回答 写一个快排")

            if force_direct:
                yield _sse("status", {"message": "直接回答模式，跳过检索...", "phase": "skip"})
                plan = rag.plan_rag(question, [], history, force_general=True)
            else:
                yield _sse("status", {"message": "正在检索知识库...", "phase": "retrieve"})
                t_retrieve = time.perf_counter()
                retrieval = rag.retrieve(question)
                retrieve_ms = int((time.perf_counter() - t_retrieve) * 1000)
                plan = rag.plan_rag(question, retrieval.hits, history)
                yield _sse("phase", {"phase": "retrieve", "ms": retrieve_ms})

            yield _sse(
                "mode",
                {
                    "mode": plan.mode,
                    "best_distance": round(plan.best_distance, 4),
                    "label": (
                        "直接回答（跳过检索）"
                        if plan.user_forced
                        else (
                            "课程 RAG"
                            if plan.mode == "course"
                            else "通用回答（未检索）"
                        )
                    ),
                },
            )

            if plan.user_forced:
                yield _sse(
                    "status",
                    {
                        "message": "正在调用大模型...",
                        "phase": "llm",
                    },
                )
            elif plan.mode == "general":
                yield _sse(
                    "status",
                    {
                        "message": "正在调用大模型...",
                        "phase": "llm",
                    },
                )
            else:
                yield _sse(
                    "status",
                    {"message": "正在调用大模型...", "phase": "llm"},
                )

            yield _sse(
                "sources",
                {
                    "items": plan.sources,
                    "mode": plan.mode,
                    "keywords": retrieval.keywords if retrieval else [],
                },
            )

            t_llm = time.perf_counter()
            if plan.mode == "general":
                answer = rag.general_answer_prefix(user_forced=plan.user_forced)
                yield _sse("token", {"content": answer})

            for token in rag.stream_messages(plan.messages):
                answer += token
                yield _sse("token", {"content": token})

            llm_ms = int((time.perf_counter() - t_llm) * 1000)
            total_ms = int((time.perf_counter() - t0) * 1000)
            timing = {
                "retrieve_ms": retrieve_ms,
                "retrieve_skipped": retrieve_skipped,
                "llm_ms": llm_ms,
                "total_ms": total_ms,
            }
            yield _sse("phase", {"phase": "llm", "ms": llm_ms})

            trace_paths = trace_log.save_turn_trace(
                session_id=session_id,
                question=original_question,
                history=history,
                hits=plan.hits,
                embed_dim=retrieval.embed_dim if retrieval else 0,
                context=plan.context,
                messages=plan.messages,
                answer=answer,
                sources=plan.sources,
                rag_mode=plan.mode,
                best_distance=plan.best_distance,
            )
            saved = chat_db.append_turn(
                session_id, original_question, answer, plan.sources
            )
            yield _sse(
                "done",
                {
                    "trace": trace_paths,
                    "session": saved,
                    "mode": plan.mode,
                    "label": (
                        "直接回答（跳过检索）"
                        if plan.user_forced
                        else (
                            "课程 RAG"
                            if plan.mode == "course"
                            else "通用回答（未检索）"
                        )
                    ),
                    "timing": timing,
                },
            )
        except Exception as exc:
            error_msg = str(exc)
            total_ms = int((time.perf_counter() - t0) * 1000)
            if retrieval is not None or force_direct:
                try:
                    if force_direct:
                        plan = rag.plan_rag(
                            question, [], history, force_general=True
                        )
                        embed_dim = 0
                    else:
                        plan = rag.plan_rag(question, retrieval.hits, history)
                        embed_dim = retrieval.embed_dim
                    trace_paths = trace_log.save_turn_trace(
                        session_id=session_id,
                        question=original_question,
                        history=history,
                        hits=plan.hits,
                        embed_dim=embed_dim,
                        context=plan.context,
                        messages=plan.messages,
                        answer=answer,
                        sources=plan.sources,
                        error=error_msg,
                        rag_mode=plan.mode,
                        best_distance=plan.best_distance,
                    )
                except Exception:
                    pass
            yield _sse(
                "error",
                {
                    "message": error_msg,
                    "trace": trace_paths,
                    "timing": {
                        "retrieve_ms": retrieve_ms,
                        "retrieve_skipped": retrieve_skipped,
                        "llm_ms": llm_ms,
                        "total_ms": total_ms,
                    },
                },
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def main() -> None:
    """
    启动 uvicorn Web 服务（python -m rag4mac 调用）。

    Returns:
        None（阻塞运行直到进程退出）
    """
    config.TRACE_LOG_DIR.mkdir(parents=True, exist_ok=True)
    uvicorn.run(
        "rag4mac.web.app:app",
        host=config.WEB_HOST,
        port=config.WEB_PORT,
        reload=False,
    )


if __name__ == "__main__":
    main()
