"""Redis 客户端（预留 —— 用于会话缓存和异步任务队列）。"""

import redis.asyncio as aioredis

from app.config import get_settings

settings = get_settings()

_redis: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    """获取 Redis 连接（单例）。"""
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        # 快速健康检查（非致命）
        try:
            await _redis.ping()
        except Exception:
            _redis = None  # Redis 不可用时优雅降级
    return _redis
