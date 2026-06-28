"""问答 API 测试。"""

import pytest


@pytest.mark.anyio
async def test_chat_no_kb(client):
    """无知识库时问答 → 404。"""
    resp = await client.post(
        "/api/v1/chat",
        json={
            "question": "猫呕吐怎么办",
            "knowledge_base_id": "nonexistent",
        },
    )
    assert resp.status_code == 404


@pytest.mark.anyio
async def test_chat_empty_question(client, test_kb):
    """空问题 → 422（Pydantic 校验）。"""
    resp = await client.post(
        "/api/v1/chat",
        json={
            "question": "",
            "knowledge_base_id": test_kb,
        },
    )
    assert resp.status_code == 422


@pytest.mark.anyio
async def test_chat_stream_endpoint(client, test_kb):
    """流式端点 SSE 响应头正确。"""
    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "question": "狗感冒有什么症状",
            "knowledge_base_id": test_kb,
        },
        timeout=30,
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "text/event-stream; charset=utf-8"
    assert "data:" in resp.text
