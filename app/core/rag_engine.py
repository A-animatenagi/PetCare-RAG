"""RAG 全链路编排 —— 检索 → Prompt 组装 → LLM 生成。"""

from __future__ import annotations

from typing import AsyncIterator

from langchain_core.documents import Document as LCDocument
from sqlalchemy import select

from app.config import get_settings
from app.core.llm import generate, generate_stream
from app.core.prompt import build_rag_prompt, format_history
from app.core.retriever import HybridRetriever

# Query 改写 Prompt（轻量，仅做关键词提取和同义词扩展）
_QUERY_REWRITE_PROMPT = """你是一个搜索查询改写助手。将用户口语化的问题改写为更适合文档检索的查询词串。
规则：提取核心关键词，补充近义词和英文术语；输出仅保留查询词串，不要解释。

用户问题：{question}
检索查询："""

from app.db.session import async_session_factory
from app.models.conversation import Message
from app.models.document import Document, DocumentStatus


async def get_kb_overview(kb_id: str) -> str:
    """获取知识库概览 —— 列出所有已完成文档，用于回答元问题。"""
    async with async_session_factory() as db:
        result = await db.execute(
            select(Document).where(
                Document.knowledge_base_id == kb_id,
                Document.status == DocumentStatus.COMPLETED,
            )
        )
        docs = result.scalars().all()
        if not docs:
            return ""

        lines = [
            f"## 知识库概览",
            f"该知识库共有 {len(docs)} 篇已完成处理的文档：",
        ]
        for doc in docs:
            lines.append(f"- {doc.filename}（{doc.chunk_count} 个片段）")
        return "\n".join(lines)


class RAGEngine:
    """RAG 引擎：封装检索-生成全链路。"""

    def __init__(self, knowledge_base_id: str):
        self.kb_id = knowledge_base_id
        self.retriever = HybridRetriever(knowledge_base_id)

    # -----------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------

    async def query(
        self,
        question: str,
        history: list[Message] | None = None,
        top_k: int | None = None,
        kb_overview: str = "",
    ) -> dict:
        """非流式问答，返回完整答案 + 溯源。"""
        # 0. Query 改写：用搜索优化后的查询词做检索
        search_query = await self._rewrite_query(question) or question

        # 1. 检索
        docs = await self.retriever.retrieve(search_query, top_k=top_k)

        # 2. 构建上下文（概览 + 检索结果）
        context = self._docs_to_context(docs, kb_overview)
        history_text = format_history(history or [])

        # 3. Prompt（使用原始问题，而非改写后的查询词）
        prompt = build_rag_prompt(question=question, context=context, history=history_text)

        # 4. 生成
        answer = await generate(prompt)

        # 5. 溯源
        sources = self._extract_sources(docs)

        return {"answer": answer, "sources": sources}

    async def query_stream(
        self,
        question: str,
        history: list[Message] | None = None,
        top_k: int | None = None,
        kb_overview: str = "",
    ) -> AsyncIterator[dict]:
        """流式问答，逐 token 产出字典 {type, content, ...}。"""
        # 0. Query 改写
        search_query = await self._rewrite_query(question) or question

        # 1. 检索
        docs = await self.retriever.retrieve(search_query, top_k=top_k)

        # 2. 构建上下文（概览 + 检索结果）
        context = self._docs_to_context(docs, kb_overview)
        history_text = format_history(history or [])

        # 3. Prompt（使用原始问题）
        prompt = build_rag_prompt(question=question, context=context, history=history_text)

        # 4. 流式生成
        async for token in generate_stream(prompt):
            yield {"type": "token", "content": token}

        # 5. 溯源
        sources = self._extract_sources(docs)
        yield {"type": "sources", "content": "", "sources": sources}
        yield {"type": "done", "content": ""}

    # -----------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------

    @staticmethod
    def _docs_to_context(docs: list[LCDocument], kb_overview: str = "") -> str:
        """将检索到的文档块组装为上下文文本（概览在前）。"""
        parts: list[str] = []

        # 知识库概览：帮助 LLM 回答"知识库里有什么"等元问题
        if kb_overview:
            parts.append(kb_overview)

        if docs:
            if parts:
                parts.append("\n\n---\n\n")
            for i, doc in enumerate(docs, 1):
                filename = doc.metadata.get("filename", "未知来源")
                score = doc.metadata.get("score", 0)
                parts.append(
                    f"[片段 {i}] (来源: {filename}, 相关度: {score:.2f})\n{doc.page_content}"
                )

        return "".join(parts) if parts else ""

    @staticmethod
    async def _rewrite_query(question: str) -> str | None:
        """将用户问题改写为检索友好的查询词串。

        仅在 QUERY_REWRITE_ENABLED=true 时调用。
        失败或未启用时返回 None，调用方使用原始问题。
        """
        settings = get_settings()
        if not settings.QUERY_REWRITE_ENABLED:
            return None

        try:
            prompt = _QUERY_REWRITE_PROMPT.format(question=question)
            rewritten = await generate(prompt)
            # 清理输出：去除多余空白和说明文字
            rewritten = rewritten.strip().strip('"').strip("'")
            # 如果改写结果太短或太长（说明 LLM 输出了解释），退回原始问题
            if len(rewritten) < 2 or len(rewritten) > 500:
                return None
            return rewritten
        except Exception:
            return None  # 改写失败不影响主流程，静默降级

    @staticmethod
    def _extract_sources(docs: list[LCDocument]) -> list[dict]:
        """提取溯源信息。"""
        return [
            {
                "document_id": doc.metadata.get("document_id", ""),
                "filename": doc.metadata.get("filename", "未知来源"),
                "chunk_index": doc.metadata.get("chunk_index", 0),
                "text": doc.page_content[:300],
                "score": doc.metadata.get("score", 0),
            }
            for doc in docs
        ]
