"""Embedding 模型封装 —— 支持本地 HuggingFace 和远程 OpenAI 兼容 API。"""

from __future__ import annotations

from app.config import get_settings


def build_embeddings():
    """创建 Embedding 模型实例。

    根据 EMBEDDING_PROVIDER 选择：
    - huggingface (默认): 本地运行，无需 API Key，推荐中文模型 BAAI/bge-small-zh-v1.5
    - openai / deepseek / ...: OpenAI 兼容 API（需要 EMBEDDING_BASE_URL + API Key）
    """
    settings = get_settings()
    provider = settings.EMBEDDING_PROVIDER.lower()

    if provider == "huggingface":
        return _build_huggingface_embeddings(settings)

    # OpenAI 兼容模式（openai / deepseek / zhipu 等）
    return _build_openai_embeddings(settings)


def _build_huggingface_embeddings(settings):
    """本地 HuggingFace Embedding 模型。"""
    from langchain_huggingface import HuggingFaceEmbeddings

    model_name = settings.EMBEDDING_MODEL or "BAAI/bge-small-zh-v1.5"

    return HuggingFaceEmbeddings(
        model_name=model_name,
        model_kwargs={"device": settings.EMBEDDING_DEVICE or "cpu"},
        encode_kwargs={"normalize_embeddings": settings.EMBEDDING_NORMALIZE},
    )


def _build_openai_embeddings(settings):
    """OpenAI 兼容 Embedding API。"""
    from langchain_openai import OpenAIEmbeddings

    api_key = settings.EMBEDDING_API_KEY or settings.LLM_API_KEY
    base_url = settings.EMBEDDING_BASE_URL

    return OpenAIEmbeddings(
        model=settings.EMBEDDING_MODEL,
        api_key=api_key,
        base_url=base_url if base_url else None,
    )
