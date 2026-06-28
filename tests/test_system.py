"""系统管理 API 测试。"""

import pytest


@pytest.mark.anyio
async def test_health(client):
    """健康检查 → 200。"""
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] in ("healthy", "degraded")
    assert "database" in data["components"]
    assert "chroma" in data["components"]


@pytest.mark.anyio
async def test_get_config(client):
    """获取配置 → 200。"""
    resp = await client.get("/api/v1/config")
    assert resp.status_code == 200
    data = resp.json()
    assert "llm_provider" in data
    assert "retrieval_top_k" in data


@pytest.mark.anyio
async def test_update_config(client):
    """更新检索参数 → 200。"""
    resp = await client.put(
        "/api/v1/config",
        json={"retrieval_top_k": 10, "bm25_weight": 0.5},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["retrieval_top_k"] == 10
    assert data["bm25_weight"] == 0.5
