"""
问答 API 路由

提供智能问答接口，支持：
- POST /api/qa/ask：非流式问答（一次性返回完整回答）
- POST /api/qa/stream：流式问答（SSE 逐字推送，类似 ChatGPT）
"""
import json
import logging
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.auth_deps import get_current_user
from app.models.user import User
from app.schemas.qa import AskRequest, AskResponse, CitationResponse, SearchResultResponse
from app.services.rag_pipeline import RAGPipeline
from app.core.errors import describe_exception

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/qa", tags=["智能问答"])


@router.post("/ask", response_model=AskResponse, summary="非流式问答")
async def ask_question(
    req: AskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    提交问题，获取完整回答 + 引用来源

    - **question**: 用户问题文本
    - 返回 AI 生成的回答、引用来源列表、检索结果详情
    """
    pipeline = RAGPipeline(db)
    result = await pipeline.ask(req.question)

    return AskResponse(
        answer=result["answer"],
        citations=[CitationResponse(**c) for c in result["citations"]],
        search_results=[
            SearchResultResponse(**s) for s in result["search_results"]
        ],
        from_cache=result.get("from_cache", False),
    )


@router.post("/stream", summary="流式问答（SSE）")
async def ask_stream(
    req: AskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    提交问题，通过 SSE 流式返回回答（逐字显示）

    事件格式：
    - `data: "文本片段"` — 回答内容，逐 Token 推送（JSON 编码，避免换行被拆散）
    - `event: citations` — 引用来源列表（生成完成后推送）
    - `data: [DONE]` — 回答结束标记
    """
    pipeline = RAGPipeline(db)

    async def event_stream():
        try:
            # 步骤1：检索 + 重排序
            await pipeline.search(req.question)

            # 步骤2：先发送引用信息（前端可以提前显示参考来源）
            citations = pipeline.citations
            if citations:
                citations_data = json.dumps(
                    [dict(c) for c in citations], ensure_ascii=False
                )
                yield f"event: citations\ndata: {citations_data}\n\n"

            # 步骤3：流式生成回答
            full_answer = ""
            async for token in pipeline.generate(req.question):
                full_answer += token
                yield f"data: {json.dumps(token, ensure_ascii=False)}\n\n"

            # 步骤4：保存语义缓存（相似问题下次直接命中）
            await pipeline.save_cache(req.question, full_answer)

            # 完成标记
            yield "data: [DONE]\n\n"

        except ValueError as e:
            logger.warning(f"问答参数错误: {e}")
            yield f"data: {json.dumps(str(e), ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            logger.error("流式问答异常：%s", describe_exception(e), exc_info=True)
            yield f"data: {json.dumps('抱歉，系统遇到错误，请稍后重试。', ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
