"""
会话管理 - 请求/响应数据模型
"""
from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel


# ==================== 会话 ====================

class ConversationCreateRequest(BaseModel):
    """创建会话请求"""
    title: Optional[str] = "新对话"


class ConversationUpdateRequest(BaseModel):
    """更新会话标题请求"""
    title: str


class ConversationResponse(BaseModel):
    """会话列表项"""
    id: int
    title: str
    message_count: int = 0      # 消息数量
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ConversationDetailResponse(BaseModel):
    """会话详情（含消息列表）"""
    id: int
    title: str
    messages: List["MessageResponse"] = []
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ==================== 消息 ====================

class CitationInfo(BaseModel):
    """引用来源信息"""
    index: int
    filename: str
    document_id: Optional[int] = None
    chunk_id: Optional[int] = None
    content_summary: str


class MessageResponse(BaseModel):
    """消息列表项"""
    id: int
    role: str  # user / assistant
    content: str
    citations: Optional[List[CitationInfo]] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ==================== 会话内问答 ====================

class ConversationAskRequest(BaseModel):
    """会话内提问请求"""
    question: str


class ConversationAskResponse(BaseModel):
    """会话内问答响应"""
    answer: str
    citations: List[CitationInfo] = []
    message_id: int  # 保存后的消息ID
