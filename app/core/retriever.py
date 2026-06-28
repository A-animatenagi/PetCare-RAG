"""混合检索 —— 向量语义检索 + BM25 关键词检索 + RRF 融合。"""

from __future__ import annotations

import asyncio
import re
from typing import Sequence

from langchain_core.documents import Document as LCDocument
from rank_bm25 import BM25Okapi

from app.config import get_settings
from app.core.embedding import build_embeddings
from app.db.vector_store import get_or_create_collection


def _tokenize(text: str) -> list[str]:
    """语言感知分词：中文用 jieba，英文/数字用空格分词，混合文本同时使用。

    返回词级 token 列表（而非字符级），大幅提升 BM25 检索质量。
    """
    tokens: list[str] = []

    # 1. 提取中文片段 → jieba 分词
    chinese_pattern = re.compile(r"[一-鿿㐀-䶿]+")
    chinese_spans = list(chinese_pattern.finditer(text))

    if chinese_spans:
        import jieba
        for match in chinese_spans:
            tokens.extend(jieba.lcut(match.group()))

    # 2. 提取非中文片段（英文/数字/标点）→ 空格分词
    # 移除中文字符后按空格和标点拆分
    non_chinese = chinese_pattern.sub(" ", text)
    # 拆分英文单词和数字（保留 2 字符以上的 token）
    en_tokens = re.findall(r"[a-zA-Z0-9]{2,}", non_chinese)
    tokens.extend(t.lower() for t in en_tokens)

    return tokens if tokens else [text]  # fallback：整段文本作为一个 token


class HybridRetriever:
    """混合检索器：维护每个知识库的 BM25 索引 + Chroma 向量检索。"""

    def __init__(self, knowledge_base_id: str):
        self.kb_id = knowledge_base_id
        self.collection = get_or_create_collection(knowledge_base_id)
        self._bm25: BM25Okapi | None = None
        self._bm25_texts: list[str] = []

    # -----------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        similarity_threshold: float | None = None,
    ) -> list[LCDocument]:
        """执行混合检索，返回融合排序后的文档列表。

        流程：向量检索 + BM25 → RRF 粗排 → (可选) CrossEncoder 精排 → 阈值过滤。
        """
        settings = get_settings()
        top_k = top_k or settings.RETRIEVAL_TOP_K
        threshold = (
            similarity_threshold
            if similarity_threshold is not None
            else settings.RETRIEVAL_SIMILARITY_THRESHOLD
        )
        vec_weight = settings.VECTOR_WEIGHT
        bm25_weight = settings.BM25_WEIGHT

        # 并行执行双路检索，扩充召回量供后续精排筛选
        candidate_k = max(top_k * 3, 15) if settings.RERANK_ENABLED else top_k * 2
        vec_results, bm25_results = await asyncio.gather(
            self._vector_search(query, candidate_k),
            self._bm25_search(query, candidate_k),
        )

        # RRF 融合（粗排）
        fused = self._reciprocal_rank_fusion(
            vec_results, bm25_results,
            vec_weight=vec_weight, bm25_weight=bm25_weight,
            top_k=candidate_k,
        )

        if not fused:
            return []

        # CrossEncoder 精排
        if settings.RERANK_ENABLED:
            fused = await self._rerank(query, fused, top_k=top_k)

        # 相似度阈值过滤
        filtered = [doc for doc in fused if doc.metadata.get("score", 0) >= threshold]

        return filtered[:top_k]

    async def refresh_bm25(self) -> None:
        """重建 BM25 索引 —— 文档入库/删除后调用。"""
        # 读取 Chroma 中所有文档文本
        try:
            all_data = self.collection.get(include=["documents"])
        except Exception:
            self._bm25 = None
            self._bm25_texts = []
            return

        texts = all_data.get("documents") or []
        if not texts:
            self._bm25 = None
            self._bm25_texts = []
            return

        # 分词 (简单空格 + 字符级)
        tokenized = [_tokenize(text) for text in texts]
        self._bm25_texts = list(texts)
        self._bm25 = BM25Okapi(tokenized)

    # -----------------------------------------------------------------
    # Internal
    # -----------------------------------------------------------------

    async def _vector_search(self, query: str, k: int) -> list[LCDocument]:
        """Chroma 语义检索。"""
        try:
            embeddings = build_embeddings()
            # embed_query 是同步阻塞调用，放到线程池避免阻塞事件循环
            query_vec = await asyncio.to_thread(embeddings.embed_query, query)

            results = self.collection.query(
                query_embeddings=[query_vec],
                n_results=k,
                include=["documents", "metadatas", "distances"],
            )
        except Exception:
            return []

        docs = []
        if not results["ids"] or not results["ids"][0]:
            return docs

        for i, doc_id in enumerate(results["ids"][0]):
            text = results["documents"][0][i]
            metadata = results["metadatas"][0][i] if results["metadatas"] else {}
            distance = results["distances"][0][i] if results["distances"] else 1.0
            # 距离 → 相似度（余弦距离 → 余弦相似度）
            score = 1.0 - distance if distance is not None else 0.0

            docs.append(
                LCDocument(
                    id=doc_id,
                    page_content=text,
                    metadata={
                        **metadata,
                        "score": round(score, 4),
                        "source": "vector",
                    },
                )
            )

        return docs

    async def _bm25_search(self, query: str, k: int) -> list[LCDocument]:
        """BM25 关键词检索。"""
        if self._bm25 is None:
            await self.refresh_bm25()
        if self._bm25 is None or not self._bm25_texts:
            return []

        tokenized_query = _tokenize(query)
        scores = self._bm25.get_scores(tokenized_query)
        # 取 Top-K 索引
        indexed = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)[:k]

        docs = []
        for idx, score in indexed:
            if score <= 0:
                continue
            docs.append(
                LCDocument(
                    page_content=self._bm25_texts[idx],
                    metadata={"score": round(float(score), 4), "source": "bm25"},
                )
            )
        return docs

    # ---- Reranker (class-level lazy load) ----
    _reranker_model = None
    _reranker_model_name: str | None = None

    @classmethod
    def _get_reranker(cls):
        """懒加载 CrossEncoder 重排序模型（全局单例）。"""
        settings = get_settings()
        model_name = settings.RERANK_MODEL

        if cls._reranker_model is not None and cls._reranker_model_name == model_name:
            return cls._reranker_model

        from sentence_transformers import CrossEncoder
        cls._reranker_model = CrossEncoder(model_name)
        cls._reranker_model_name = model_name
        return cls._reranker_model

    async def _rerank(
        self, query: str, docs: list[LCDocument], top_k: int,
    ) -> list[LCDocument]:
        """CrossEncoder 精排：对粗排结果逐对打分，返回重排后的 top_k 文档。"""
        if not docs or len(docs) <= 1:
            return docs

        try:
            model = self._get_reranker()
            # 构建 (query, doc) 对
            pairs = [(query, doc.page_content) for doc in docs]
            scores = await asyncio.to_thread(model.predict, pairs)

            # 更新文档分数
            for doc, score in zip(docs, scores):
                doc.metadata["rerank_score"] = round(float(score), 4)
                doc.metadata["score"] = round(float(score), 4)  # 覆盖 RRF 分数
                doc.metadata["source"] = "reranked"

            # 按新分数降序排列
            docs.sort(key=lambda d: d.metadata.get("rerank_score", 0), reverse=True)
        except Exception:
            # reranker 不可用时降级为原始结果
            pass

        return docs[:top_k]

    @staticmethod
    def _reciprocal_rank_fusion(
        vec_docs: list[LCDocument],
        bm25_docs: list[LCDocument],
        vec_weight: float = 0.7,
        bm25_weight: float = 0.3,
        top_k: int = 5,
        k: int = 60,
    ) -> list[LCDocument]:
        """RRF 融合两路检索结果。

        RRF_score(doc) = Σ w_i / (k + rank_i)
        """
        # 按内容去重映射
        seen: dict[str, LCDocument] = {}
        scores: dict[str, float] = {}

        for rank, doc in enumerate(vec_docs):
            key = doc.page_content[:200]  # 用前 200 字符作为特征 key
            if key not in seen:
                seen[key] = doc
                scores[key] = 0.0
            scores[key] += vec_weight / (k + rank + 1)

        for rank, doc in enumerate(bm25_docs):
            key = doc.page_content[:200]
            if key not in seen:
                seen[key] = doc
                scores[key] = 0.0
            scores[key] += bm25_weight / (k + rank + 1)

        # 排序
        sorted_keys = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)[:top_k]

        result = []
        for key in sorted_keys:
            doc = seen[key]
            doc.metadata["score"] = round(scores[key], 4)
            doc.metadata["source"] = "hybrid"
            result.append(doc)

        return result
