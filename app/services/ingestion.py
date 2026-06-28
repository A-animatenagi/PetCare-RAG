"""文档摄入流水线 —— 加载 → 分块 → 向量化 → 入库。"""

from __future__ import annotations

import logging
import os
import tempfile
import traceback
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.splitter import build_splitter
from app.core.embedding import build_embeddings
from app.db.session import async_session_factory
from app.db.vector_store import get_or_create_collection
from app.models.document import Document, DocumentStatus

logger = logging.getLogger(__name__)

settings = get_settings()

# 支持的文件扩展名
SUPPORTED_EXTENSIONS = {"pdf", "md", "txt"}

# 上传文件保存目录
UPLOAD_DIR = settings.PROJECT_ROOT / "uploads"


class DocumentIngestionError(Exception):
    """文档摄入过程中的预期错误。"""


async def ingest_document(doc_id: str) -> None:
    """后台任务：处理单个文档的完整摄入流程。

    1. 加载文件内容
    2. 文本分块
    3. 向量化
    4. 存入 Chroma
    5. 更新数据库状态
    """
    logger.info(f"[ingest] 开始处理文档 {doc_id}")
    async with async_session_factory() as db:
        try:
            await _ingest(doc_id, db)
            logger.info(f"[ingest] 文档 {doc_id} 处理完成")
        except Exception:
            err_msg = traceback.format_exc()
            logger.error(f"[ingest] 文档 {doc_id} 处理失败:\n{err_msg}")
            # 标记为失败
            try:
                result = await db.execute(select(Document).where(Document.id == doc_id))
                doc = result.scalar_one_or_none()
                if doc:
                    doc.status = DocumentStatus.FAILED
                    # 截取错误信息以适配数据库列长度
                    doc.error_message = err_msg[-2000:]
                    await db.commit()
                    logger.info(f"[ingest] 文档 {doc_id} 已标记为 FAILED")
                else:
                    logger.error(f"[ingest] 无法找到文档记录 {doc_id}，状态未能更新")
            except Exception as db_err:
                logger.error(f"[ingest] 更新文档 {doc_id} 失败状态时出错: {db_err}")


async def _ingest(doc_id: str, db: AsyncSession) -> None:
    """摄入核心逻辑。"""
    # ---- 1. 查询文档记录 ----
    result = await db.execute(select(Document).where(Document.id == doc_id))
    doc = result.scalar_one_or_none()
    if doc is None:
        raise DocumentIngestionError(f"文档 {doc_id} 不存在")

    # 标记为处理中
    doc.status = DocumentStatus.PROCESSING
    await db.commit()

    # ---- 2. 定位文件 ----
    file_path = UPLOAD_DIR / doc_id / doc.filename
    if not file_path.exists():
        # 兼容：检查旧版直接存放
        alt_path = UPLOAD_DIR / doc.filename
        if alt_path.exists():
            file_path = alt_path
        else:
            raise DocumentIngestionError(f"文件不存在: {file_path}")

    # ---- 3. 加载文档 ----
    ext = doc.file_type
    try:
        if ext == "pdf":
            loader = PyPDFLoader(str(file_path))
        elif ext in ("md", "txt"):
            loader = TextLoader(str(file_path), encoding="utf-8")
        else:
            raise DocumentIngestionError(f"不支持的文件类型: {ext}")

        raw_docs = loader.load()
    except Exception as e:
        raise DocumentIngestionError(f"文档加载失败: {e}") from e

    if not raw_docs:
        raise DocumentIngestionError("文档内容为空，无法解析")

    # ---- 4. 分块 ----
    splitter = build_splitter()
    chunks = splitter.split_documents(raw_docs)

    if not chunks:
        raise DocumentIngestionError("文档分块后无有效内容")

    # ---- 5. 向量化 & 入库 ----
    try:
        embeddings = build_embeddings()
        collection = get_or_create_collection(doc.knowledge_base_id)

        # 准备批量插入数据
        ids = [f"{doc_id}_chunk_{i}" for i in range(len(chunks))]
        texts = [chunk.page_content for chunk in chunks]
        metadatas = [
            {
                "document_id": doc_id,
                "filename": doc.filename,
                "chunk_index": i,
                "page_number": chunk.metadata.get("page", 0),
            }
            for i, chunk in enumerate(chunks)
        ]

        # 使用配置的 Embedding 模型显式计算向量（与检索时一致）
        # embed_documents 是同步阻塞调用，必须放到线程池避免阻塞事件循环
        import asyncio
        embedding_vectors = await asyncio.to_thread(embeddings.embed_documents, texts)

        collection.add(
            ids=ids,
            embeddings=embedding_vectors,
            documents=texts,
            metadatas=metadatas,
        )
    except Exception as e:
        raise DocumentIngestionError(f"向量化/入库失败: {e}") from e

    # ---- 6. 更新状态 ----
    doc.status = DocumentStatus.COMPLETED
    doc.chunk_count = len(chunks)
    doc.error_message = None
    await db.commit()

    # ---- 7. 刷新 BM25 索引 ----
    try:
        from app.core.retriever import HybridRetriever
        retriever = HybridRetriever(doc.knowledge_base_id)
        await retriever.refresh_bm25()
    except Exception:
        pass  # BM25 刷新失败不影响摄入结果，下次检索时延迟重建


async def remove_document_vectors(doc_id: str, knowledge_base_id: str) -> None:
    """从 Chroma 中删除指定文档的所有向量块。"""
    try:
        collection = get_or_create_collection(knowledge_base_id)
        # 按 metadata 过滤删除
        collection.delete(where={"document_id": doc_id})
    except Exception:
        # 向量库操作失败不影响数据库删除
        pass
