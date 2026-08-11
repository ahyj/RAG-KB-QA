"""
RAG Pipeline 编排器：串联检索、重排序、生成的全流程

这是整个问答系统的核心调度中心，协调各服务按顺序工作：
查询重写 → 混合检索 → 重排序 → 上下文组装 → LLM 生成 → 引用提取

使用方式：
    # 非流式
    pipeline = RAGPipeline(db)
    result = await pipeline.ask("什么是年假？")

    # 流式
    pipeline = RAGPipeline(db)
    chunks = await pipeline.search("什么是年假？")  # 先检索
    citations = pipeline.citations                   # 获取引用
    async for token in pipeline.generate("什么是年假？"):  # 再流式生成
        ...
"""
import logging
from typing import AsyncIterator, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.search_service import hybrid_search
from app.services.rerank_service import rerank
from app.services.llm_service import (
    generate_answer,
    generate_answer_stream,
    extract_citations,
)

logger = logging.getLogger(__name__)

# 检索各阶段的文档数量
SEARCH_TOP_K = 20     # 混合检索返回数
RERANK_TOP_K = 5      # 重排序后保留数


class RAGPipeline:
    """
    RAG 问答流水线

    search() 先检索+重排序，然后 citations 属性获取引用信息，
    generate() 或 ask() 基于检索结果生成回答，避免重复检索。
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self._reranked: Optional[List[dict]] = None   # 重排序后的结果
        self._search_results: Optional[List[dict]] = None  # 检索原始结果

    @property
    def citations(self) -> List[dict]:
        """获取当前检索结果的引用信息（search() 调用后可用）"""
        if self._reranked is None:
            return []
        return extract_citations(self._reranked)

    @property
    def search_results_detail(self) -> List[dict]:
        """获取当前检索结果的详细信息"""
        if self._reranked is None:
            return []
        return [
            {
                "chunk_id": r["chunk_id"],
                "content": r["content"],
                "filename": r["filename"],
                "score": r.get("rerank_score", r.get("score", 0)),
            }
            for r in self._reranked
        ]

    async def search(self, question: str) -> List[dict]:
        """
        执行检索+重排序（不生成回答）

        Returns:
            重排序后的文档片段列表，同时可通过 citations 属性获取引用信息
        """
        if not question.strip():
            raise ValueError("问题不能为空")

        # 1. 混合检索
        logger.info(f"开始检索: '{question[:50]}...'")
        self._search_results = await hybrid_search(
            query=question,
            db=self.db,
            vector_top_k=SEARCH_TOP_K,
            bm25_top_k=SEARCH_TOP_K,
            fusion_top_k=SEARCH_TOP_K,
        )

        if not self._search_results:
            logger.info("未找到相关文档")
            self._reranked = []
            return []

        logger.info(f"检索到 {len(self._search_results)} 条结果")

        # 2. 重排序（失败时降级：直接用检索结果）
        try:
            self._reranked = await rerank(
                query=question,
                documents=self._search_results,
                top_k=RERANK_TOP_K,
            )
            logger.info(f"重排序后保留 {len(self._reranked)} 条")
        except Exception as e:
            logger.warning(f"重排序失败，降级使用原始检索结果: {e}")
            self._reranked = self._search_results[:RERANK_TOP_K]

        return self._reranked

    async def ask(self, question: str) -> dict:
        """
        非流式问答：输入问题，返回完整回答 + 引用信息

        Returns:
            {
                "answer": "AI 生成的回答文本",
                "citations": [...],
                "search_results": [...],
            }
        """
        # 先检索（如果还没检索过）
        if self._reranked is None:
            await self.search(question)

        if not self._reranked:
            return {
                "answer": "抱歉，在知识库中未找到与您问题相关的信息。建议补充相关知识库内容后再试。",
                "citations": [],
                "search_results": [],
            }

        # AI 生成回答
        answer = await generate_answer(question=question, chunks=self._reranked)

        return {
            "answer": answer,
            "citations": self.citations,
            "search_results": self.search_results_detail,
        }

    async def generate(self, question: str) -> AsyncIterator[str]:
        """
        流式生成回答（需先调用 search() 完成检索）

        Yields:
            每次一小段文本
        """
        if self._reranked is None:
            await self.search(question)

        if not self._reranked:
            yield "抱歉，在知识库中未找到与您问题相关的信息。"
            return

        async for token in generate_answer_stream(
            question=question, chunks=self._reranked
        ):
            yield token
