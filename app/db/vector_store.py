"""Chroma 向量数据库封装 —— 每个知识库对应一个 Collection。"""

from __future__ import annotations

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import get_settings

settings = get_settings()

_chroma_client: chromadb.PersistentClient | None = None


def get_chroma_client() -> chromadb.PersistentClient:
    """获取 Chroma 持久化客户端（单例）。"""
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(
            path=settings.PROJECT_ROOT / settings.CHROMA_PERSIST_DIR,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
    return _chroma_client


def get_collection_name(knowledge_base_id: str) -> str:
    """知识库 ID → Chroma Collection 命名规则。"""
    return f"kb_{knowledge_base_id}"


def get_or_create_collection(knowledge_base_id: str):
    """获取或创建一个知识库对应的 Chroma Collection。"""
    client = get_chroma_client()
    name = get_collection_name(knowledge_base_id)
    return client.get_or_create_collection(name=name)


def delete_collection(knowledge_base_id: str) -> None:
    """删除知识库对应的 Chroma Collection。"""
    client = get_chroma_client()
    name = get_collection_name(knowledge_base_id)
    try:
        client.delete_collection(name=name)
    except (ValueError, Exception):
        pass  # Collection 不存在时忽略（不同 chromadb 版本异常类型不同）
