"""知识库 CRUD API 测试。"""

import os
import pytest


@pytest.mark.anyio
async def test_create_kb(client):
    """创建知识库 → 201。"""
    unique_name = f"test-cat-med-{os.urandom(4).hex()}"
    resp = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": unique_name, "description": "猫咪医疗知识"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == unique_name
    assert data["document_count"] == 0
    assert "id" in data


@pytest.mark.anyio
async def test_create_duplicate_kb(client):
    """重复名称创建 → 500 (SQLite UNIQUE constraint)。"""
    unique_name = f"dup-test-{os.urandom(6).hex()}"
    # 第一次创建
    resp1 = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": unique_name},
    )
    assert resp1.status_code == 201, f"第一次创建失败: {resp1.text}"
    kb_id = resp1.json()["id"]

    try:
        # 第二次用相同名称 → 应返回 409 Conflict
        resp2 = await client.post(
            "/api/v1/knowledge-bases",
            json={"name": unique_name},
        )
        assert resp2.status_code == 409, f"期望 409，实际 {resp2.status_code}: {resp2.text}"
    finally:
        # 清理
        await client.delete(f"/api/v1/knowledge-bases/{kb_id}")


@pytest.mark.anyio
async def test_list_kb(client, test_kb):
    """列表 → 200 且包含 fixture 创建的知识库。"""
    resp = await client.get("/api/v1/knowledge-bases")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    ids = [kb["id"] for kb in data["items"]]
    assert test_kb in ids


@pytest.mark.anyio
async def test_get_kb(client, test_kb):
    """获取详情 → 200。"""
    resp = await client.get(f"/api/v1/knowledge-bases/{test_kb}")
    assert resp.status_code == 200
    assert resp.json()["id"] == test_kb


@pytest.mark.anyio
async def test_delete_kb(client):
    """删除 → 204 且后续获取 → 404。"""
    # 创建专门的 KB 用于删除测试
    name = f"delete-me-{os.urandom(4).hex()}"
    resp = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": name},
    )
    kb_id = resp.json()["id"]

    resp = await client.delete(f"/api/v1/knowledge-bases/{kb_id}")
    assert resp.status_code == 204

    resp = await client.get(f"/api/v1/knowledge-bases/{kb_id}")
    assert resp.status_code == 404


@pytest.mark.anyio
async def test_get_nonexistent_kb(client):
    """不存在的知识库 → 404。"""
    resp = await client.get("/api/v1/knowledge-bases/nonexistent-id")
    assert resp.status_code == 404
