"""知识库 CRUD 端点。"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.db.vector_store import delete_collection
from app.models.knowledge_base import KnowledgeBase
from app.models.document import Document
from app.models.schemas import (
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
    KnowledgeBaseResponse,
    KnowledgeBaseListResponse,
)

router = APIRouter()


@router.post("/knowledge-bases", response_model=KnowledgeBaseResponse, status_code=status.HTTP_201_CREATED)
async def create_knowledge_base(body: KnowledgeBaseCreate, db: AsyncSession = Depends(get_db)):
    """创建新知识库。"""
    kb = KnowledgeBase(name=body.name, description=body.description)
    db.add(kb)
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"知识库名称 '{body.name}' 已存在",
        )
    await db.refresh(kb)
    return _to_response(kb, 0)


@router.get("/knowledge-bases", response_model=KnowledgeBaseListResponse)
async def list_knowledge_bases(db: AsyncSession = Depends(get_db)):
    """获取所有知识库列表（含文档数量）。"""
    # 子查询：每个知识库的文档数
    result = await db.execute(
        select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc())
    )
    kbs = result.scalars().all()

    items = []
    for kb in kbs:
        doc_count_result = await db.execute(
            select(func.count(Document.id)).where(Document.knowledge_base_id == kb.id)
        )
        doc_count = doc_count_result.scalar() or 0
        items.append(_to_response(kb, doc_count))

    return KnowledgeBaseListResponse(items=items, total=len(items))


@router.get("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseResponse)
async def get_knowledge_base(kb_id: str, db: AsyncSession = Depends(get_db)):
    """获取单个知识库详情。"""
    kb = await _get_kb_or_404(db, kb_id)
    doc_count_result = await db.execute(
        select(func.count(Document.id)).where(Document.knowledge_base_id == kb.id)
    )
    doc_count = doc_count_result.scalar() or 0
    return _to_response(kb, doc_count)


@router.patch("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseResponse)
async def update_knowledge_base(kb_id: str, body: KnowledgeBaseUpdate, db: AsyncSession = Depends(get_db)):
    """更新知识库名称或描述。"""
    kb = await _get_kb_or_404(db, kb_id)
    if body.name is not None:
        kb.name = body.name
    if body.description is not None:
        kb.description = body.description
    await db.flush()
    await db.refresh(kb)

    doc_count_result = await db.execute(
        select(func.count(Document.id)).where(Document.knowledge_base_id == kb.id)
    )
    doc_count = doc_count_result.scalar() or 0
    return _to_response(kb, doc_count)


@router.delete("/knowledge-bases/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge_base(kb_id: str, db: AsyncSession = Depends(get_db)):
    """删除知识库及所有关联的向量数据。"""
    kb = await _get_kb_or_404(db, kb_id)
    await db.delete(kb)
    await db.flush()
    # 删除 Chroma 向量数据
    delete_collection(kb_id)


# ---------- helpers ----------

async def _get_kb_or_404(db: AsyncSession, kb_id: str) -> KnowledgeBase:
    result = await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    kb = result.scalar_one_or_none()
    if kb is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    return kb


def _to_response(kb: KnowledgeBase, doc_count: int) -> KnowledgeBaseResponse:
    return KnowledgeBaseResponse(
        id=kb.id,
        name=kb.name,
        description=kb.description,
        document_count=doc_count,
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )
