"""智能问答端点 —— RAG 引擎驱动，支持单轮 + SSE 流式。"""

import json
import traceback

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.rag_engine import RAGEngine, get_kb_overview
from app.models.conversation import MessageRole
from app.models.schemas import ChatRequest, ChatResponse, ChatStreamChunk
from app.services.chat import (
    get_or_create_conversation,
    save_message,
    get_chat_history,
)

router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, db: AsyncSession = Depends(get_db)):
    """单轮问答（非流式）：完整 RAG 链路，返回答案 + 溯源。"""
    # 验证知识库存在
    from app.api.v1.knowledge_base import _get_kb_or_404
    await _get_kb_or_404(db, request.knowledge_base_id)

    try:
        # 获取/创建会话
        conv = await get_or_create_conversation(
            db, request.conversation_id, request.knowledge_base_id, request.question
        )
        # 获取历史
        history = await get_chat_history(db, conv.id)
        # 保存用户问题
        await save_message(db, conv.id, MessageRole.USER, request.question)
        # 立即提交释放写锁，避免 LLM 调用期间阻塞其他数据库写入
        await db.commit()

        # RAG
        kb_overview = await get_kb_overview(request.knowledge_base_id)
        engine = RAGEngine(request.knowledge_base_id)
        result = await engine.query(
            question=request.question,
            history=history,
            top_k=request.top_k,
            kb_overview=kb_overview,
        )

        # 保存 AI 回答
        ai_msg = await save_message(
            db, conv.id, MessageRole.ASSISTANT, result["answer"], result["sources"]
        )

        return ChatResponse(
            conversation_id=conv.id,
            answer=result["answer"],
            sources=result["sources"],
            message_id=ai_msg.id,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"问答失败: {str(e)}")


@router.post("/chat/stream")
async def chat_stream(request: ChatRequest, db: AsyncSession = Depends(get_db)):
    """流式问答 (SSE)：答案逐字推送 + 最后附溯源信息。"""
    from app.api.v1.knowledge_base import _get_kb_or_404
    await _get_kb_or_404(db, request.knowledge_base_id)

    try:
        # 获取/创建会话
        conv = await get_or_create_conversation(
            db, request.conversation_id, request.knowledge_base_id, request.question
        )
        # 获取历史
        history = await get_chat_history(db, conv.id)
        # 获取知识库概览
        kb_overview = await get_kb_overview(request.knowledge_base_id)
        # 保存用户问题
        await save_message(db, conv.id, MessageRole.USER, request.question)
        # 立即提交释放写锁，避免 SSE generator 内新 session 写入冲突
        await db.commit()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"会话初始化失败: {str(e)}")

    async def event_generator():
        full_answer = ""
        sources = []
        try:
            engine = RAGEngine(request.knowledge_base_id)
            async for chunk in engine.query_stream(
                question=request.question,
                history=history,
                top_k=request.top_k,
                kb_overview=kb_overview,
            ):
                if chunk["type"] == "token":
                    full_answer += chunk["content"]
                    yield f"data: {json.dumps({'type': 'token', 'content': chunk['content']}, ensure_ascii=False)}\n\n"
                elif chunk["type"] == "sources":
                    sources = chunk.get("sources", [])
                elif chunk["type"] == "done":
                    # 保存 AI 回答
                    async for session in _db_generator():
                        try:
                            ai_msg = await save_message(
                                session, conv.id, MessageRole.ASSISTANT, full_answer, sources
                            )
                            yield f"data: {json.dumps({'type': 'done', 'conversation_id': conv.id, 'message_id': ai_msg.id, 'sources': sources}, ensure_ascii=False)}\n\n"
                        finally:
                            await session.commit()
                    return
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _db_generator():
    """获取独立的数据库会话（用于 SSE 流结束后保存）。"""
    from app.db.session import async_session_factory
    async with async_session_factory() as session:
        yield session
