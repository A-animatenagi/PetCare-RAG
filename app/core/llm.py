"""LLM 调用封装 —— 支持 DeepSeek / OpenAI，同步 + 流式。"""

from __future__ import annotations

from typing import AsyncIterator

from langchain_openai import ChatOpenAI

from app.config import get_settings


def build_llm(streaming: bool = False) -> ChatOpenAI:
    """创建 LLM 实例（OpenAI 兼容 API）。"""
    settings = get_settings()

    return ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,
        temperature=settings.LLM_TEMPERATURE,
        streaming=streaming,
    )


async def generate(prompt: str) -> str:
    """同步生成：发 prompt，返回完整文本。"""
    llm = build_llm(streaming=False)
    response = await llm.ainvoke(prompt)
    return response.content  # type: ignore[no-any-return]


async def generate_stream(prompt: str) -> AsyncIterator[str]:
    """流式生成：逐 token 异步产出。"""
    llm = build_llm(streaming=True)
    async for chunk in llm.astream(prompt):
        content = chunk.content
        if content:
            yield content
