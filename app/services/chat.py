"""对话业务逻辑 —— 会话管理 + 消息持久化。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, Message, MessageRole
from app.models.schemas import SourceInfo


async def get_or_create_conversation(
    db: AsyncSession,
    conversation_id: str | None,
    knowledge_base_id: str,
    first_question: str = "",
) -> Conversation:
    """获取已有会话，或创建新会话。"""
    if conversation_id:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conv = result.scalar_one_or_none()
        if conv:
            return conv

    # 自动标题 = 问题前 30 字符
    title = first_question[:30] + ("..." if len(first_question) > 30 else "")
    conv = Conversation(
        knowledge_base_id=knowledge_base_id,
        title=title if title else "新对话",
    )
    db.add(conv)
    await db.flush()
    await db.refresh(conv)
    return conv


async def save_message(
    db: AsyncSession,
    conversation_id: str,
    role: MessageRole,
    content: str,
    sources: list[dict] | None = None,
) -> Message:
    """持久化一条消息。"""
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        sources={"items": sources} if sources else None,
    )
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


async def get_chat_history(db: AsyncSession, conversation_id: str) -> list[Message]:
    """获取会话历史消息（按时间升序）。"""
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())
