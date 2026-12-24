"""
RAG Pipeline 编排器：串联检索、重排序、生成的全流程

这是整个问答系统的核心调度中心，协调各服务按顺序工作：
缓存查询 → 查询重写 → 混合检索 → 重排序 → 上下文组装 → LLM 生成 → 引用提取 → 写缓存

使用方式：
    # 非流式（自动缓存）
    pipeline = RAGPipeline(db)
    result = await pipeline.ask("什么是年假？")

    # 流式（需手动保存缓存）
    pipeline = RAGPipeline(db)
    chunks = await pipeline.search("什么是年假？")  # 先检索
    citations = pipeline.citations                   # 获取引用
    async for token in pipeline.generate("什么是年假？"):  # 再流式生成
        ...
    await pipeline.save_cache("什么是年假？", full_answer)  # 完成后保存缓存
"""
import logging
import uuid
from contextlib import contextmanager
from typing import AsyncIterator, List, Optional

try:
    import sentry_sdk
    from sentry_sdk import ai as sentry_ai
except ImportError:  # 未装 sentry-sdk 时追踪自动降级为无操作
    sentry_sdk = None
    sentry_ai = None


@contextmanager
def _trace_span(name: str, operation: str, **attributes):
    """Sentry 手动 span：未启用 Sentry 时完全无操作，不影响业务逻辑。

    attributes 只放计数/布尔等元数据，绝不放文档内容或用户提问原文。
    """
    if sentry_sdk is None or not sentry_sdk.get_client().is_active():
        yield None
        return
    attrs = {
        "sentry.op": f"gen_ai.{operation}",
        "gen_ai.operation.name": operation,
    }
    attrs.update(attributes)
    with sentry_sdk.start_span(name=name, attributes=attrs) as span:
        yield span


def _set_span_attribute(span, key, value) -> None:
    if span is not None:
        span.set_attribute(key, value)
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.cache_service import search_cache, save_to_cache
from app.services.search_service import hybrid_search
from app.services.rerank_service import rerank
from app.core.errors import describe_exception
from app.services.llm_service import (
    generate_answer,
    generate_answer_stream,
    extract_citations,
    rewrite_query,
)

logger = logging.getLogger(__name__)

# 检索各阶段的文档数量
SEARCH_TOP_K = 20     # 混合检索返回数
RERANK_TOP_K = 5      # 重排序后保留数


class RAGPipeline:
    """
    RAG 问答流水线

    集成缓存、查询重写、检索、重排序、生成全流程。
    search() 先查询重写→检索+重排序，然后 citations 属性获取引用信息，
    generate() 或 ask() 基于检索结果生成回答。
    ask() 会自动读写缓存，流式模式需手动调用 save_cache() 保存结果。
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self._reranked: Optional[List[dict]] = None   # 重排序后的结果
        self._search_results: Optional[List[dict]] = None  # 检索原始结果
        self._cached = False   # 是否来自缓存
        self._original_question: str = ""   # 用户原始问题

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

    @property
    def is_cached(self) -> bool:
        """本次回答是否来自缓存"""
        return self._cached

    async def search(self, question: str) -> List[dict]:
        """
        执行检索+重排序（不生成回答）

        流程：查询重写 → 混合检索 → 重排序

        Returns:
            重排序后的文档片段列表，同时可通过 citations 属性获取引用信息
        """
        if not question.strip():
            raise ValueError("问题不能为空")

        self._original_question = question

        # === 阶段6新增：查询重写 ===
        # 将用户口语化问题转成更精准的检索关键词
        search_query = await rewrite_query(question)
        logger.info(f"检索开始: 原始='{question[:50]}...' → 搜索词='{search_query}'")

        # 1. 混合检索（使用改写后的查询词）
        with _trace_span(
            "execute_tool hybrid_search", "execute_tool",
            **{"gen_ai.tool.name": "hybrid_search"},
        ) as _span:
            self._search_results = await hybrid_search(
                query=search_query,
                db=self.db,
                vector_top_k=SEARCH_TOP_K,
                bm25_top_k=SEARCH_TOP_K,
                fusion_top_k=SEARCH_TOP_K,
            )
            _set_span_attribute(_span, "rag.result_count", len(self._search_results))

        if not self._search_results:
            logger.info("未找到相关文档")
            self._reranked = []
            return []

        logger.info(f"检索到 {len(self._search_results)} 条结果")

        # 2. 重排序（失败时降级：直接用检索结果）
        with _trace_span(
            "execute_tool rerank", "execute_tool",
            **{"gen_ai.tool.name": "rerank"},
        ) as _span:
            try:
                self._reranked = await rerank(
                    query=search_query,
                    documents=self._search_results,
                    top_k=RERANK_TOP_K,
                )
                _set_span_attribute(_span, "rag.rerank_fallback", False)
                logger.info(f"重排序后保留 {len(self._reranked)} 条")
            except Exception as e:
                _set_span_attribute(_span, "rag.rerank_fallback", True)
                _set_span_attribute(_span, "error.type", type(e).__name__)
                logger.warning("重排序失败，降级使用原始检索结果：%s", describe_exception(e))
                self._reranked = self._search_results[:RERANK_TOP_K]
            _set_span_attribute(_span, "rag.result_count", len(self._reranked))

        return self._reranked

    async def ask(self, question: str) -> dict:
        """非流式问答入口：包一层 invoke_agent 根 span 后走原实现。"""
        if sentry_ai is not None and sentry_sdk.get_client().is_active():
            sentry_ai.set_conversation_id(uuid.uuid4().hex)
        with _trace_span(
            "invoke_agent rag_qa", "invoke_agent",
            **{"gen_ai.agent.name": "rag_qa"},
        ):
            return await self._ask_impl(question)

    async def _ask_impl(self, question: str) -> dict:
        """
        非流式问答：输入问题，返回完整回答 + 引用信息

        阶段6新增：自动检查缓存 + 回答后存入缓存

        Returns:
            {
                "answer": "AI 生成的回答文本",
                "citations": [...],
                "search_results": [...],
                "from_cache": bool,
            }
        """
        # === 阶段6新增：检查语义缓存 ===
        with _trace_span(
            "execute_tool semantic_cache", "execute_tool",
            **{"gen_ai.tool.name": "semantic_cache"},
        ) as _span:
            cached = await search_cache(question)
            _set_span_attribute(_span, "rag.cache_hit", bool(cached))
        if cached:
            self._cached = True
            return {
                "answer": cached["answer"],
                "citations": cached["citations"],
                "search_results": [],
                "from_cache": True,
            }

        # 先检索（如果还没检索过）
        if self._reranked is None:
            await self.search(question)

        if not self._reranked:
            return {
                "answer": "抱歉，在知识库中未找到与您问题相关的信息。建议补充相关知识库内容后再试。",
                "citations": [],
                "search_results": [],
                "from_cache": False,
            }

        # AI 生成回答
        answer = await generate_answer(question=question, chunks=self._reranked)
        citations = self.citations

        # === 阶段6新增：将问答结果写入缓存 ===
        citation_dicts = [dict(c) for c in citations]
        await save_to_cache(question, answer, citation_dicts)

        return {
            "answer": answer,
            "citations": citations,
            "search_results": self.search_results_detail,
            "from_cache": False,
        }

    async def save_cache(self, question: str, answer: str) -> None:
        """
        流式问答完成后，由调用方手动保存缓存

        因为流式生成是逐 Token 输出的，需要等全部生成完才能拿到完整答案，
        所以缓存保存不能自动完成，需要 API 层在流式结束后调用此方法。

        Args:
            question: 用户原始问题
            answer: 完整的 AI 回答文本
        """
        if not answer or answer == "抱歉，在知识库中未找到与您问题相关的信息。":
            return  # 无意义回答不缓存
        citation_dicts = [dict(c) for c in self.citations]
        await save_to_cache(question, answer, citation_dicts)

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
