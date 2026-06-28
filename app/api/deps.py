"""FastAPI 依赖注入 —— 为路由提供常用组件。"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db

# 直接引用 session 中的 get_db，让路由使用
__all__ = ["get_db"]
