"""
rag4mac.db.chat — Web 会话与 trace 的 SQLite 持久化。

调用链（Mermaid 流程图，方法名下为中文说明）：
  [`docs/rag4mac/db/chat.md`](../../docs/rag4mac/db/chat.md)

注释规范：[`docs/comment-style.md`](../../docs/comment-style.md)
"""


from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from rag4mac import config

DB_PATH = config.CHAT_DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '新对话',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    last_sources_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trace_turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    rag_mode TEXT NOT NULL DEFAULT 'course',
    best_distance REAL,
    embed_model TEXT,
    chat_model TEXT,
    source_count INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    context TEXT NOT NULL DEFAULT '',
    sources_json TEXT NOT NULL DEFAULT '[]',
    hits_json TEXT NOT NULL DEFAULT '[]',
    trace_json TEXT NOT NULL,
    UNIQUE(session_id, turn_id),
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_trace_turns_session ON trace_turns(session_id);
CREATE INDEX IF NOT EXISTS idx_trace_turns_created ON trace_turns(created_at);
"""


def _connect() -> sqlite3.Connection:
    """
    获取 SQLite 连接并开启 Row 模式与外键级联。

    Returns:
        指向 CHAT_DB_PATH 的连接，row_factory=Row
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now_ms() -> int:
    """
    当前 Unix 毫秒时间戳。

    Returns:
        用于 created_at / updated_at 排序
    """
    return int(time.time() * 1000)


def init_db() -> None:
    """
    创建 data/ 目录并执行建表 SQL。

    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def reset_db() -> None:
    """
    删除数据库文件并重新初始化（清空全部数据）。

    """
    if DB_PATH.exists():
        DB_PATH.unlink()
    init_db()


def _new_session_id() -> str:
    """
    生成新的会话唯一 id。

    Returns:
        格式 s_{毫秒时间戳}_{6位hex}，如 s_1780673084845_ce70ff
    """
    return f"s_{_now_ms()}_{uuid.uuid4().hex[:6]}"


def _title_from_messages(messages: list[dict[str, str]]) -> str:
    """
    从消息列表提取会话标题。

    Args:
        messages: [{role, content}, ...]

    Returns:
        首条 user 消息前 36 字；无 user 消息时返回「新对话」
    """
    for msg in messages:
        if msg.get("role") == "user":
            text = (msg.get("content") or "").strip()
            if text:
                return text[:36] + ("…" if len(text) > 36 else "")
    return "新对话"


def _row_to_session(row: sqlite3.Row, messages: list[dict], sources: list) -> dict[str, Any]:
    """
    将数据库行组装为前端 API 会话对象。

    Args:
        row: sessions 表一行
        messages: 已查询的消息列表
        sources: 解析后的 lastSources 数组

    Returns:
        {id, createdAt, updatedAt, messages, lastSources}
    """
    return {
        "id": row["id"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "messages": messages,
        "lastSources": sources,
    }


def create_session(session_id: str | None = None) -> dict[str, Any]:
    """
    新建空会话。

    Args:
        session_id: 可选指定 id；None 时自动生成

    Returns:
        空会话对象 {id, createdAt, updatedAt, messages=[], lastSources=[]}
    """
    sid = session_id or _new_session_id()
    now = _now_ms()
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO sessions (id, title, created_at, updated_at, last_sources_json)
            VALUES (?, '新对话', ?, ?, '[]')
            """,
            (sid, now, now),
        )
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
    return _row_to_session(row, [], [])


def session_exists(session_id: str) -> bool:
    """
    判断会话是否已存在。

    Args:
        session_id: 会话 id

    Returns:
        True 表示 sessions 表中有该 id
    """
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return row is not None


def ensure_session(session_id: str | None) -> str:
    """
    保证会话存在，不存在则创建。

    Args:
        session_id: 前端传入的 id；None 时新建会话

    Returns:
        最终使用的 session_id
    """
    if session_id and session_exists(session_id):
        return session_id
    if session_id:
        create_session(session_id)
        return session_id
    return create_session()["id"]


def list_sessions() -> list[dict[str, Any]]:
    """
    获取侧边栏会话列表。

    Returns:
        每项 {id, title, createdAt, updatedAt, messageCount}，按 updatedAt 倒序
    """
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at, s.updated_at,
                   (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count
            FROM sessions s
            ORDER BY s.updated_at DESC
            """
        ).fetchall()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
            "messageCount": r["message_count"],
        }
        for r in rows
    ]


def get_session(session_id: str) -> dict[str, Any] | None:
    """
    获取单个会话的完整详情。

    Args:
        session_id: 会话 id

    Returns:
        含 messages、lastSources；不存在时 None
    """
    with _connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return None
        msg_rows = conn.execute(
            """
            SELECT role, content, created_at FROM messages
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()
    messages = [
        {
            "role": r["role"],
            "content": r["content"],
            "createdAt": r["created_at"],
        }
        for r in msg_rows
    ]
    sources = json.loads(row["last_sources_json"] or "[]")
    return _row_to_session(row, messages, sources)


def append_turn(
    session_id: str,
    question: str,
    answer: str,
    sources: list[dict] | None = None,
) -> dict[str, Any] | None:
    """
    写入一轮对话（user + assistant）并更新会话元数据。

    Args:
        session_id: 目标会话 id
        question: 用户原始问题（含「直接回答」前缀的完整文本）
        answer: 助手完整回答
        sources: 本轮来源面板数据；None 表示空数组

    Returns:
        更新后的完整会话；session 不存在时 None
    """
    now = _now_ms()
    sources_json = json.dumps(sources or [], ensure_ascii=False)
    with _connect() as conn:
        if not conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
            return None
        conn.execute(
            """
            INSERT INTO messages (session_id, role, content, created_at, updated_at)
            VALUES (?, 'user', ?, ?, ?)
            """,
            (session_id, question, now, now),
        )
        conn.execute(
            """
            INSERT INTO messages (session_id, role, content, created_at, updated_at)
            VALUES (?, 'assistant', ?, ?, ?)
            """,
            (session_id, answer, now + 1, now + 1),
        )
        row = conn.execute("SELECT title FROM sessions WHERE id = ?", (session_id,)).fetchone()
        title = row["title"]
        if title == "新对话":
            title = _title_from_messages([{"role": "user", "content": question}])
        conn.execute(
            """
            UPDATE sessions
            SET title = ?, updated_at = ?, last_sources_json = ?
            WHERE id = ?
            """,
            (title, now, sources_json, session_id),
        )
    return get_session(session_id)


def next_turn_id(session_id: str) -> str:
    """
    生成当前会话内的 trace turn 编号。

    Args:
        session_id: 会话 id

    Returns:
        三位递增编号，如 "001"、"016"
    """
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM trace_turns WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return f"{int(row['cnt']) + 1:03d}"


def save_trace_turn(
    *,
    session_id: str,
    turn_id: str,
    question: str,
    answer: str,
    rag_mode: str,
    best_distance: float | None,
    embed_model: str,
    chat_model: str,
    source_count: int,
    context: str,
    sources: list[dict],
    hits: list[dict],
    trace_record: dict[str, Any],
    error: str | None = None,
) -> dict[str, Any]:
    """
    将单轮 RAG trace 写入 trace_turns 表。

    Args:
        session_id: 所属会话 id
        turn_id: 会话内轮次编号（next_turn_id 产出）
        question: 用户原始问题
        answer: 助手回答（可为部分，出错时可能为空）
        rag_mode: "course" | "general"
        best_distance: 最佳 content 距离；强制 general 时为 -1 或 None
        embed_model: 使用的 embedding 模型名
        chat_model: 使用的对话模型名
        source_count: 实际使用的来源条数
        context: 注入 LLM 的参考资料正文
        sources: 来源 JSON 列表
        hits: 检索命中 JSON 列表
        trace_record: build_trace_record() 产出的完整 trace 对象
        error: 出错信息；成功时为 None

    Returns:
        {id, session_id, turn_id, created_at, updated_at}，id 为自增主键
    """
    now = _now_ms()
    with _connect() as conn:
        if not conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
            raise ValueError(f"session not found: {session_id}")
        cur = conn.execute(
            """
            INSERT INTO trace_turns (
                session_id, turn_id, created_at, updated_at,
                question, answer, rag_mode, best_distance,
                embed_model, chat_model, source_count, error,
                context, sources_json, hits_json, trace_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                turn_id,
                now,
                now,
                question,
                answer,
                rag_mode,
                best_distance,
                embed_model,
                chat_model,
                source_count,
                error,
                context,
                json.dumps(sources, ensure_ascii=False),
                json.dumps(hits, ensure_ascii=False),
                json.dumps(trace_record, ensure_ascii=False),
            ),
        )
        trace_db_id = cur.lastrowid
    return {
        "id": trace_db_id,
        "session_id": session_id,
        "turn_id": turn_id,
        "created_at": now,
        "updated_at": now,
    }


def get_trace_turn(session_id: str, turn_id: str) -> dict[str, Any] | None:
    """
    读取单轮 trace 详情。

    Args:
        session_id: 会话 id
        turn_id: 轮次编号，如 "003"

    Returns:
        含 question, answer, hits, sources, trace 等；不存在时 None
    """
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM trace_turns
            WHERE session_id = ? AND turn_id = ?
            """,
            (session_id, turn_id),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "sessionId": row["session_id"],
        "turnId": row["turn_id"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "question": row["question"],
        "answer": row["answer"],
        "ragMode": row["rag_mode"],
        "bestDistance": row["best_distance"],
        "embedModel": row["embed_model"],
        "chatModel": row["chat_model"],
        "sourceCount": row["source_count"],
        "error": row["error"],
        "context": row["context"],
        "sources": json.loads(row["sources_json"] or "[]"),
        "hits": json.loads(row["hits_json"] or "[]"),
        "trace": json.loads(row["trace_json"] or "{}"),
    }


def delete_session(session_id: str) -> bool:
    """
    删除会话及其关联数据（外键级联删除 messages、trace_turns）。

    Args:
        session_id: 要删除的会话 id

    Returns:
        True 表示删除成功（rowcount > 0）
    """
    with _connect() as conn:
        cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        return cur.rowcount > 0
