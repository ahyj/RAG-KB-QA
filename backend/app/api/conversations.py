"""
会话管理 API 路由

提供会话 CRUD 和会话内问答接口：
- 会话：创建 / 列表 / 详情 / 重命名 / 删除
- 问答：POST /api/conversations/{id}/ask（非流式）
- 问答：POST /api/conversations/{id}/stream（SSE流式）
"""
import json
import logging
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.auth_deps import get_current_user
from app.models.conversation import MessageRole
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationUpdateRequest,
    ConversationResponse,
    ConversationDetailResponse,
    MessageResponse,
    CitationInfo,
    ConversationAskRequest,
    ConversationAskResponse,
)
from app.services.conversation_service import (
    create_conversation,
    get_conversation_list,
    get_conversation_detail,
    update_conversation_title,
    delete_conversation,
    save_message,
    get_conversation_history,
    auto_title_from_question,
)
from app.services.rag_pipeline import RAGPipeline
from app.services.cache_service import search_cache, save_to_cache
from app.services.llm_service import (
    get_client,
    SYSTEM_PROMPT,
    build_context,
    extract_citations,
    DEEPSEEK_MODEL,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversations", tags=["会话管理"])

# ==================== 会话 CRUD ====================

@router.post("", response_model=ConversationResponse, summary="创建新会话")
async def create_new_conversation(
    req: ConversationCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """创建新的对话会话"""
    conv = await create_conversation(current_user, db, title=req.title or "新对话")
    await db.commit()
    return ConversationResponse(
        id=conv.id,
        title=conv.title,
        message_count=0,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("", response_model=dict, summary="获取会话列表")
async def list_conversations(
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取当前用户的会话列表"""
    conv_list, total = await get_conversation_list(
        current_user, db, page=page, page_size=page_size
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "conversations": [ConversationResponse(**c) for c in conv_list],
    }


@router.get("/{conversation_id}", response_model=ConversationDetailResponse, summary="获取会话详情")
async def get_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取会话详情，包含消息列表"""
    conv = await get_conversation_detail(conversation_id, current_user, db)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")

    messages = [
        MessageResponse(
            id=m.id,
            role=m.role.value,
            content=m.content,
            citations=[CitationInfo(**c) for c in (m.citations or [])],
            created_at=m.created_at,
        )
        for m in (conv.messages or [])
    ]

    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        messages=messages,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.put("/{conversation_id}", summary="重命名会话")
async def rename_conversation(
    conversation_id: int,
    req: ConversationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """修改会话标题"""
    ok = await update_conversation_title(
        conversation_id, current_user, req.title, db
    )
    if not ok:
        raise HTTPException(status_code=404, detail="会话不存在")
    await db.commit()
    return {"message": "标题已更新"}


@router.delete("/{conversation_id}", summary="删除会话")
async def remove_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """删除会话及所有消息"""
    ok = await delete_conversation(conversation_id, current_user, db)
    if not ok:
        raise HTTPException(status_code=404, detail="会话不存在")
    await db.commit()
    return {"message": "会话已删除"}


# ==================== 会话内问答 ====================

@router.post("/{conversation_id}/ask", response_model=ConversationAskResponse, summary="会话内问答")
async def ask_in_conversation(
    conversation_id: int,
    req: ConversationAskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """
    在指定会话中提问（非流式）

    会自动：
    1. 保存用户问题到会话
    2. 检索知识库 + 结合对话历史生成回答
    3. 保存 AI 回答到会话
    """
    # 检查会话权限
    conv = await get_conversation_detail(conversation_id, current_user, db)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")

    # 首次提问时自动更新标题
    if conv.title == "新对话":
        new_title = await auto_title_from_question(req.question)
        await update_conversation_title(conversation_id, current_user, new_title, db)

    # 1. 保存用户问题
    user_msg = await save_message(
        conversation_id, MessageRole.USER, req.question, db
    )

    # 2. 获取对话历史（当前问题刚保存，取之前的）
    history = await get_conversation_history(conversation_id, db)

    # 3. 检查语义缓存（有对话历史上下文的简单问题优先查缓存）
    cached = await search_cache(req.question)
    if cached:
        # 缓存命中：直接使用缓存答案
        citation_dicts = cached.get("citations", [])
        ai_msg = await save_message(
            conversation_id,
            MessageRole.ASSISTANT,
            cached["answer"],
            db,
            citations=citation_dicts,
        )
        await db.commit()
        return ConversationAskResponse(
            answer=cached["answer"],
            citations=[
                CitationInfo(
                    index=c.get("index", i + 1),
                    filename=c.get("filename", ""),
                    document_id=c.get("document_id"),
                    chunk_id=c.get("chunk_id"),
                    content_summary=c.get("content_summary", ""),
                )
                for i, c in enumerate(citation_dicts)
            ],
            message_id=ai_msg.id,
        )

    # 4. RAG 检索 + 生成回答（缓存未命中时走正常流程）
    pipeline = RAGPipeline(db)
    chunks = await pipeline.search(req.question)

    # 5. 生成回答（带对话历史）
    answer, citations = await _generate_with_history(
        question=req.question,
        chunks=chunks,
        history=history,
    )

    # 6. 保存 AI 回答
    citation_dicts = [dict(c) for c in citations]
    ai_msg = await save_message(
        conversation_id,
        MessageRole.ASSISTANT,
        answer,
        db,
        citations=citation_dicts,
    )

    await db.commit()

    return ConversationAskResponse(
        answer=answer,
        citations=[
            CitationInfo(
                index=c.get("index", i + 1),
                filename=c.get("filename", ""),
                document_id=c.get("document_id"),
                chunk_id=c.get("chunk_id"),
                content_summary=c.get("content_summary", ""),
            )
            for i, c in enumerate(citation_dicts)
        ],
        message_id=ai_msg.id,
    )


@router.post("/{conversation_id}/stream", summary="会话内流式问答")
async def stream_in_conversation(
    conversation_id: int,
    req: ConversationAskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """
    在指定会话中流式提问

    SSE 事件格式：
    - `data: 文本片段` — 逐Token推送
    - `event: citations` — 引用来源
    - `data: [DONE]` — 完成
    """
    # 检查权限
    conv = await get_conversation_detail(conversation_id, current_user, db)
    if not conv:
        raise HTTPException(status_code=404, detail="会话不存在")

    async def event_stream():
        try:
            # 自动标题
            if conv.title == "新对话":
                new_title = await auto_title_from_question(req.question)
                await update_conversation_title(
                    conversation_id, current_user, new_title, db
                )

            # 保存用户问题
            await save_message(conversation_id, MessageRole.USER, req.question, db)

            # 检查语义缓存
            cached = await search_cache(req.question)
            if cached:
                # 缓存命中：直接推送缓存的回答
                full_answer = cached["answer"]
                citation_dicts = cached.get("citations", [])

                # 逐字推送（模拟流式效果）
                chunk_size = 5
                for i in range(0, len(full_answer), chunk_size):
                    yield f"data: {full_answer[i:i+chunk_size]}\n\n"

                # 推送引用
                if citation_dicts:
                    citations_json = json.dumps(citation_dicts, ensure_ascii=False)
                    yield f"event: citations\ndata: {citations_json}\n\n"

                # 保存 AI 回答到数据库
                await save_message(
                    conversation_id,
                    MessageRole.ASSISTANT,
                    full_answer,
                    db,
                    citations=citation_dicts,
                )
                await db.commit()

                yield "data: [DONE]\n\n"
                return

            # 缓���未命中：走正常 RAG 流程
            # 获取历史
            history = await get_conversation_history(conversation_id, db)

            # RAG 检索
            pipeline = RAGPipeline(db)
            chunks = await pipeline.search(req.question)

            # 流式生成
            full_answer = ""
            async for token in _generate_stream_with_history(
                question=req.question,
                chunks=chunks,
                history=history,
            ):
                full_answer += token
                yield f"data: {token}\n\n"

            # 获取引用
            citations = pipeline.citations
            citation_dicts = [dict(c) for c in citations]

            # 推送引用
            citations_json = json.dumps(citation_dicts, ensure_ascii=False)
            yield f"event: citations\ndata: {citations_json}\n\n"

            # 保存 AI 回答
            await save_message(
                conversation_id,
                MessageRole.ASSISTANT,
                full_answer,
                db,
                citations=citation_dicts,
            )
            await db.commit()

            # 保存语义缓存（相似问题下次直接命中）
            await pipeline.save_cache(req.question, full_answer)

            yield "data: [DONE]\n\n"

        except Exception as e:
            logger.error("会话流式问答异常：%s", describe_exception(e), exc_info=True)
            yield f"data: 抱歉，系统遇到错误，请稍后重试。\n\n"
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


# ==================== 带历史的生成辅助函数 ====================

def _build_history_messages(history: list) -> list:
    """
    将数据库中的历史消息转换为 LLM 的 messages 格式

    取最近 N 条消息（不包括刚保存的当前问题），
    按 user/assistant 角色组装
    """
    messages = []
    # 排除最后一条（即刚保存的用户问题），取前面的历史
    history_to_use = history[:-1] if len(history) > 1 else []

    for msg in history_to_use[-20:]:  # 最多取 20 条历史
        role = "assistant" if msg.role == MessageRole.ASSISTANT else "user"
        messages.append({"role": role, "content": msg.content})

    return messages


async def _generate_with_history(
    question: str,
    chunks: list,
    history: list,
) -> tuple:
    """
    带对话历史的非流式生成

    Returns:
        (answer_text, citations_list)
    """
    client = get_client()
    context = build_context(chunks) if chunks else "暂无相关参考资料"

    # 组装消息
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # 添加历史消息
    history_msgs = _build_history_messages(history)
    messages.extend(history_msgs)

    # 添加当前问题（含 RAG 上下文）
    current_prompt = f"""## 参考资料

{context}

## 用户问题

{question}

请根据以上参考资料回答问题："""
    messages.append({"role": "user", "content": current_prompt})

    response = await client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=messages,
        temperature=0.7,
        max_tokens=2048,
    )

    answer = response.choices[0].message.content
    citations = extract_citations(chunks) if chunks else []

    return answer, citations


async def _generate_stream_with_history(
    question: str,
    chunks: list,
    history: list,
):
    """带对话历史的流式生成"""
    client = get_client()
    context = build_context(chunks) if chunks else "暂无相关参考资料"

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    history_msgs = _build_history_messages(history)
    messages.extend(history_msgs)

    current_prompt = f"""## 参考资料

{context}

## 用户问题

{question}

请根据以上参考资料回答问题："""
    messages.append({"role": "user", "content": current_prompt})

    stream = await client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=messages,
        temperature=0.7,
        max_tokens=2048,
        stream=True,
    )

    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content
