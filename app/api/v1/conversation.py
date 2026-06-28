"""会话管理端点。"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.conversation import Conversation, Message
from app.models.schemas import (
    ConversationCreate,
    ConversationResponse,
    ConversationListResponse,
    MessageResponse,
)

router = APIRouter()


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(body: ConversationCreate, db: AsyncSession = Depends(get_db)):
    """新建会话。"""
    conv = Conversation(knowledge_base_id=body.knowledge_base_id, title=body.title)
    db.add(conv)
    await db.flush()
    await db.refresh(conv)
    return _conv_to_response(conv, 0)


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    knowledge_base_id: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """获取会话列表，可按知识库筛选。"""
    stmt = select(Conversation).order_by(Conversation.updated_at.desc())
    if knowledge_base_id:
        stmt = stmt.where(Conversation.knowledge_base_id == knowledge_base_id)

    result = await db.execute(stmt)
    convs = result.scalars().all()

    items = []
    for conv in convs:
        msg_count_result = await db.execute(
            select(func.count(Message.id)).where(Message.conversation_id == conv.id)
        )
        msg_count = msg_count_result.scalar() or 0
        items.append(_conv_to_response(conv, msg_count))

    return ConversationListResponse(items=items, total=len(items))


@router.get("/conversations/{conv_id}/messages", response_model=list[MessageResponse])
async def get_messages(conv_id: str, db: AsyncSession = Depends(get_db)):
    """获取指定会话的所有消息。"""
    conv = await _get_conv_or_404(db, conv_id)
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    return [_msg_to_response(m) for m in messages]


@router.delete("/conversations/{conv_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conv_id: str, db: AsyncSession = Depends(get_db)):
    """删除会话。"""
    conv = await _get_conv_or_404(db, conv_id)
    await db.delete(conv)


# ---------- helpers ----------

async def _get_conv_or_404(db: AsyncSession, conv_id: str) -> Conversation:
    result = await db.execute(select(Conversation).where(Conversation.id == conv_id))
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conv


def _conv_to_response(conv: Conversation, msg_count: int) -> ConversationResponse:
    return ConversationResponse(
        id=conv.id,
        knowledge_base_id=conv.knowledge_base_id,
        title=conv.title,
        message_count=msg_count,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def _msg_to_response(msg: Message) -> MessageResponse:
    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role.value,
        content=msg.content,
        sources=msg.sources.get("items") if msg.sources else None,
        created_at=msg.created_at,
    )
