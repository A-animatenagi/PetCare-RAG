"""pytest fixtures —— 共享测试基础设施。"""

import os
import sys

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./data/test_petcare.db"
os.environ["CHROMA_PERSIST_DIR"] = "./data/test_chroma"


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest_asyncio.fixture
async def client():
    """创建异步 HTTP 测试客户端。"""
    from app.config import get_settings
    get_settings.cache_clear()
    settings = get_settings()

    os.makedirs(settings.db_path.parent, exist_ok=True)
    os.makedirs(settings.chroma_path, exist_ok=True)

    # 同步建表
    from sqlalchemy import create_engine
    sync_url = settings.DATABASE_URL.replace("+aiosqlite", "")
    sync_engine = create_engine(sync_url, connect_args={"check_same_thread": False})
    from app.models.base import Base
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()

    from app.main import app
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def test_kb(client):
    """创建一个测试知识库（唯一名称），返回 ID。"""
    name = f"test-{os.urandom(4).hex()}"
    resp = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": name, "description": "pytest fixture"},
    )
    assert resp.status_code == 201, resp.text
    kb_id = resp.json()["id"]
    yield kb_id
    # 清理（忽略删除失败）
    try:
        await client.delete(f"/api/v1/knowledge-bases/{kb_id}")
    except Exception:
        pass
