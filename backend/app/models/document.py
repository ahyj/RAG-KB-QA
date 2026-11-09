"""
知识库文档数据模型

定义文档表和文档分段表的结构
"""
from datetime import datetime
from sqlalchemy import String, Integer, Text, DateTime, ForeignKey, Enum as SQLEnum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector
import enum
from app.core.database import Base
from app.core.config import get_settings

settings = get_settings()


class DocumentStatus(str, enum.Enum):
    """文档处理状态"""
    UPLOADED = "uploaded"        # 已上传，待处理
    CHUNKING = "chunking"         # 正在分段
    CHUNKED = "chunked"           # 已分段，待向量化
    EMBEDDING = "embedding"       # 正在向量化
    COMPLETED = "completed"       # 处理完成
    FAILED = "failed"             # 处理失败


class Document(Base):
    """
    文档表 - 存储上传的原始文档元信息

    字段说明：
    - id: 主键
    - filename: 原始文件名
    - file_type: 文件类型（pdf/docx/txt/md/html）
    - file_size: 文件大小（字节）
    - file_path: 文件在服务器上的存储路径
    - status: 处理状态（uploaded → chunking → chunked → embedding → completed）
    - chunk_count: 分段数量
    - uploader_id: 上传者用户ID
    - created_at: 上传时间
    """
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    uploader_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        SQLEnum(DocumentStatus),
        default=DocumentStatus.UPLOADED,
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    # 关联关系
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        "DocumentChunk", back_populates="document", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Document(id={self.id}, filename='{self.filename}', status='{self.status}')>"


class DocumentChunk(Base):
    """
    文档分段表 - 存储分段后的文本块及向量

    字段说明：
    - id: 主键
    - document_id: 所属文档ID
    - chunk_index: 分段序号（用于保持原文顺序）
    - content: 分段文本内容
    - content_hash: 内容哈希（用于去重）
    - token_count: 估算的 Token 数量
    - embedding: pgvector 向量（1024 维，由 VECTOR_DIMENSION 配置决定）
    - created_at: 创建时间
    """
    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(settings.VECTOR_DIMENSION), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # 关联关系
    document: Mapped["Document"] = relationship("Document", back_populates="chunks")

    def __repr__(self) -> str:
        return f"<DocumentChunk(id={self.id}, doc_id={self.document_id}, index={self.chunk_index})>"
