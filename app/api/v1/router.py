"""v1 API 路由聚合。"""

from fastapi import APIRouter

from app.api.v1 import knowledge_base, document, chat, conversation, system

router = APIRouter(prefix="/api/v1")

router.include_router(knowledge_base.router, tags=["知识库管理"])
router.include_router(document.router, tags=["文档管理"])
router.include_router(chat.router, tags=["智能问答"])
router.include_router(conversation.router, tags=["会话管理"])
router.include_router(system.router, tags=["系统管理"])
