"""文档管理端点 —— 上传 / 列表 / 状态查询 / 删除。"""

import os
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, UploadFile, File
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.document import Document, DocumentStatus
from app.models.schemas import (
    DocumentResponse,
    DocumentListResponse,
    DocumentStatusResponse,
)
from app.services.ingestion import ingest_document, remove_document_vectors, UPLOAD_DIR

router = APIRouter()


@router.post(
    "/knowledge-bases/{kb_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    kb_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """上传文档到指定知识库，后台异步处理。"""
    from app.api.v1.knowledge_base import _get_kb_or_404
    await _get_kb_or_404(db, kb_id)

    # 验证文件类型
    filename = file.filename or "unknown"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("pdf", "md", "txt"):
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: .{ext}")

    # 读取并保存到磁盘
    content = await file.read()
    file_size = len(content)

    doc_id = str(uuid.uuid4())
    save_dir = UPLOAD_DIR / doc_id
    save_dir.mkdir(parents=True, exist_ok=True)
    file_path = save_dir / filename
    file_path.write_bytes(content)

    # 创建 PENDING 状态的数据库记录
    doc = Document(
        id=doc_id,
        knowledge_base_id=kb_id,
        filename=filename,
        file_type=ext,
        file_size=file_size,
        status=DocumentStatus.PENDING,
    )
    db.add(doc)
    await db.flush()
    await db.refresh(doc)

    # 先提交文档记录，确保后台任务能查到
    await db.commit()

    # 启动后台摄入任务
    background_tasks.add_task(ingest_document, doc_id)

    return _doc_to_response(doc)


@router.get("/knowledge-bases/{kb_id}/documents", response_model=DocumentListResponse)
async def list_documents(kb_id: str, db: AsyncSession = Depends(get_db)):
    """获取知识库下的文档列表。"""
    from app.api.v1.knowledge_base import _get_kb_or_404
    await _get_kb_or_404(db, kb_id)

    result = await db.execute(
        select(Document)
        .where(Document.knowledge_base_id == kb_id)
        .order_by(Document.created_at.desc())
    )
    docs = result.scalars().all()
    items = [_doc_to_response(d) for d in docs]
    return DocumentListResponse(items=items, total=len(items))


@router.get("/documents/{doc_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(doc_id: str, db: AsyncSession = Depends(get_db)):
    """轮询文档处理状态（前端定时请求）。"""
    doc = await _get_doc_or_404(db, doc_id)
    return DocumentStatusResponse(
        id=doc.id,
        filename=doc.filename,
        status=doc.status,
        chunk_count=doc.chunk_count,
        error_message=doc.error_message,
    )


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(doc_id: str, db: AsyncSession = Depends(get_db)):
    """删除文档及其向量数据。"""
    doc = await _get_doc_or_404(db, doc_id)
    kb_id = doc.knowledge_base_id
    await db.delete(doc)
    await db.flush()

    # 删除向量数据
    from app.services.ingestion import remove_document_vectors
    await remove_document_vectors(doc_id, kb_id)

    # 删除上传文件
    file_dir = UPLOAD_DIR / doc_id
    if file_dir.exists():
        import shutil
        shutil.rmtree(str(file_dir))


# ---------- helpers ----------

async def _get_doc_or_404(db: AsyncSession, doc_id: str) -> Document:
    result = await db.execute(select(Document).where(Document.id == doc_id))
    doc = result.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return doc


def _doc_to_response(doc: Document) -> DocumentResponse:
    return DocumentResponse(
        id=doc.id,
        knowledge_base_id=doc.knowledge_base_id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size=doc.file_size,
        chunk_count=doc.chunk_count,
        status=doc.status,
        error_message=doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )
