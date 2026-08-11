"""
文档相关的 Pydantic 请求/响应模型
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ============ 响应模型 ============

class DocumentInfoResponse(BaseModel):
    """文档信息响应"""
    id: int
    filename: str
    file_type: str
    file_size: int
    status: str
    chunk_count: int
    uploader_id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class DocumentListResponse(BaseModel):
    """文档列表响应"""
    total: int = Field(description="文档总数")
    documents: list[DocumentInfoResponse] = Field(description="文档列表")


class DocumentChunkResponse(BaseModel):
    """文档分段响应"""
    id: int
    chunk_index: int
    content: str
    token_count: int

    class Config:
        from_attributes = True


class DocumentDetailResponse(BaseModel):
    """文档详情响应（含分段列表）"""
    document: DocumentInfoResponse
    chunks: list[DocumentChunkResponse]


class MessageResponse(BaseModel):
    """通用消息响应"""
    message: str


class UploadResponse(BaseModel):
    """上传文档响应"""
    message: str
    document_id: int
    filename: str
    status: str
