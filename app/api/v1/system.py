"""系统管理端点。"""

import asyncio

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.config import get_settings
from app.db.vector_store import get_chroma_client
from app.db.redis_client import get_redis
from app.models.schemas import (
    SystemConfigResponse,
    SystemConfigUpdate,
    HealthCheckResponse,
)

router = APIRouter()


@router.get("/health", response_model=HealthCheckResponse)
async def health_check(db: AsyncSession = Depends(get_db)):
    """健康检查：DB + Chroma + Redis + LLM 连通性。"""
    components = {}

    # 1. 数据库
    try:
        await db.execute(text("SELECT 1"))
        components["database"] = {"status": "healthy"}
    except Exception as e:
        components["database"] = {"status": "unhealthy", "error": str(e)}

    # 2. Chroma
    try:
        client = get_chroma_client()
        client.heartbeat()
        components["chroma"] = {"status": "healthy"}
    except Exception as e:
        components["chroma"] = {"status": "unhealthy", "error": str(e)}

    # 3. Redis
    try:
        redis = await get_redis()
        if redis:
            await redis.ping()
            components["redis"] = {"status": "healthy"}
        else:
            components["redis"] = {"status": "degraded", "error": "Redis 未连接"}
    except Exception as e:
        components["redis"] = {"status": "degraded", "error": str(e)}

    # 汇总状态
    statuses = [c["status"] for c in components.values()]
    if all(s == "healthy" for s in statuses):
        overall = "healthy"
    elif any(s == "unhealthy" for s in statuses):
        overall = "unhealthy"
    else:
        overall = "degraded"

    return HealthCheckResponse(status=overall, components=components)


@router.get("/config", response_model=SystemConfigResponse)
async def get_config():
    """获取当前系统配置。"""
    s = get_settings()
    return SystemConfigResponse(
        llm_provider=s.LLM_PROVIDER,
        llm_model=s.LLM_MODEL,
        embedding_provider=s.EMBEDDING_PROVIDER,
        embedding_model=s.EMBEDDING_MODEL,
        retrieval_top_k=s.RETRIEVAL_TOP_K,
        retrieval_similarity_threshold=s.RETRIEVAL_SIMILARITY_THRESHOLD,
        bm25_weight=s.BM25_WEIGHT,
        vector_weight=s.VECTOR_WEIGHT,
        chunk_size=s.CHUNK_SIZE,
        chunk_overlap=s.CHUNK_OVERLAP,
    )


@router.put("/config", response_model=SystemConfigResponse)
async def update_config(body: SystemConfigUpdate):
    """更新检索参数（运行时生效，不持久化到 .env）。"""
    s = get_settings()
    if body.retrieval_top_k is not None:
        s.RETRIEVAL_TOP_K = body.retrieval_top_k
    if body.retrieval_similarity_threshold is not None:
        s.RETRIEVAL_SIMILARITY_THRESHOLD = body.retrieval_similarity_threshold
    if body.bm25_weight is not None:
        s.BM25_WEIGHT = body.bm25_weight
    if body.vector_weight is not None:
        s.VECTOR_WEIGHT = body.vector_weight
    return await get_config()
