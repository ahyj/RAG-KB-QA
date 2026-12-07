"""
会话管理服务

提供会话的创建、列表、详情、重命名、删除功能，
以及会话内的消息保存和历史查询
"""
import logging
from typing import List, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete
from sqlalchemy.orm import selectinload
from app.models.conversation import Conversation, Message, MessageRole

logger = logging.getLogger(__name__)

# 多轮对话时携带的历史消息轮数
HISTORY_ROUNDS = 10


def _user_id(user: dict) -> int:
    """从用户字典中提取 user_id"""
    return user["user_id"]


def _username(user: dict) -> str:
    """从用户字典中提取 username"""
    return user.get("username", "未知")


async def create_conversation(
    user: dict,
    db: AsyncSession,
    title: str = "新对话",
) -> Conversation:
    """创建新会话"""
    conv = Conversation(user_id=_user_id(user), title=title)
    db.add(conv)
    await db.flush()
    logger.info(f"用户 '{_username(user)}' 创建会话: {conv.id}")
    return conv


async def get_conversation_list(
    user: dict,
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
) -> Tuple[List[dict], int]:
    """
    获取用户的会话列表（按最后活跃时间倒序）

    Returns:
        (会话列表, 总数)
    """
    uid = _user_id(user)

    # 总数（只统计有消息的会话，空对话不进入历史列表）
    count_result = await db.execute(
        select(func.count(Conversation.id))
        .where(
            Conversation.user_id == uid,
            Conversation.messages.any(),
        )
    )
    total = count_result.scalar()

    # 分页查询（同样只返回有消息的会话）
    result = await db.execute(
        select(Conversation)
        .where(
            Conversation.user_id == uid,
            Conversation.messages.any(),
        )
        .order_by(Conversation.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    conversations = result.scalars().all()

    # 统计每个会话的消息数
    conv_list = []
    for conv in conversations:
        msg_count = await db.execute(
            select(func.count(Message.id))
            .where(Message.conversation_id == conv.id)
        )
        count = msg_count.scalar()
        conv_list.append({
            "id": conv.id,
            "title": conv.title,
            "message_count": count,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
        })

    return conv_list, total


async def get_conversation_detail(
    conversation_id: int,
    user: dict,
    db: AsyncSession,
) -> Optional[Conversation]:
    """获取会话详情（含消息列表），仅限会话所有者"""
    result = await db.execute(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == _user_id(user),
        )
    )
    return result.scalar_one_or_none()


async def update_conversation_title(
    conversation_id: int,
    user: dict,
    title: str,
    db: AsyncSession,
) -> bool:
    """重命名会话，仅限会话所有者"""
    result = await db.execute(
        update(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == _user_id(user),
        )
        .values(title=title)
    )
    await db.flush()
    return result.rowcount > 0


async def delete_conversation(
    conversation_id: int,
    user: dict,
    db: AsyncSession,
) -> bool:
    """删除会话（级联删除所有消息），仅限会话所有者"""
    result = await db.execute(
        delete(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == _user_id(user),
        )
    )
    await db.flush()
    return result.rowcount > 0


async def save_message(
    conversation_id: int,
    role: MessageRole,
    content: str,
    db: AsyncSession,
    citations: Optional[List[dict]] = None,
    token_count: int = 0,
) -> Message:
    """保存一条消息到会话中"""
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        citations=citations,
        token_count=token_count,
    )
    db.add(msg)

    # 同时更新会话的最后活跃时间
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(updated_at=func.now())
    )

    await db.flush()
    return msg


async def get_conversation_history(
    conversation_id: int,
    db: AsyncSession,
    limit: int = HISTORY_ROUNDS * 2,  # 每轮2条（用户+AI），默认10轮
) -> List[Message]:
    """
    获取会话的历史消息（用于多轮对话上下文）

    返回最近 N 条消息，按时间正序排列
    """
    # 先查最新 N 条（倒序），再反转得到正序
    subquery = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit)
        .subquery()
    )
    result = await db.execute(
        select(Message)
        .where(Message.id.in_(select(subquery.c.id)))
        .order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())


async def auto_title_from_question(question: str) -> str:
    """根据第一个问题自动生成会话标题"""
    # 取前20字作为标题
    clean = question.strip().replace("\n", " ")
    if len(clean) > 20:
        return clean[:20] + "..."
    return clean
