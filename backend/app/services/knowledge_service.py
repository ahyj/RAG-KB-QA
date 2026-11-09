"""
知识库核心服务

整合文档解析、分段、向量化、存储的完整 Pipeline
"""
import os
import logging
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.schemas.document import DocumentInfoResponse, DocumentChunkResponse
from app.services.document_parser import parse_document, compute_content_hash
from app.services.embedding_service import embed_texts, estimate_tokens
from app.core.config import get_settings
from app.core.errors import DocumentProcessingError, describe_exception

logger = logging.getLogger(__name__)
settings = get_settings()

# 中文分段参数
CHUNK_SIZE = 500    # 每段约500字
CHUNK_OVERLAP = 50  # 重叠50字，保持上下文衔接


def split_text_semantic(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """
    中文语义分段：按自然段落+句子边界切分

    优先在段落、句号、问号、感叹号等自然边界处切分，
    避免在句子中间断开。每段控制在 chunk_size 字左右。

    Args:
        text: 原始文本
        chunk_size: 每段目标字数
        overlap: 段间重叠字数

    Returns:
        分段文本列表
    """
    if not text.strip():
        return []

    # 按自然段落切分
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks = []
    current_chunk = ""

    for para in paragraphs:
        # 如果当前段加入后超过目标大小，先保存当前段
        if current_chunk and len(current_chunk) + len(para) > chunk_size:
            chunks.append(current_chunk.strip())
            # 保留最后 overlap 字作为上下文
            if len(current_chunk) > overlap:
                current_chunk = current_chunk[-overlap:] + "\n" + para
            else:
                current_chunk = para
        else:
            if current_chunk:
                current_chunk += "\n" + para
            else:
                current_chunk = para

        # 处理超长段落：按句子边界再切分
        while len(current_chunk) > chunk_size * 1.5:
            # 找最佳切分点（句号、问号、感叹号、换行）
            split_pos = -1
            for sep in ["。", "！", "？", "；", "\n", ".", "!", "?"]:
                pos = current_chunk[:chunk_size].rfind(sep)
                if pos > split_pos:
                    split_pos = pos

            if split_pos > chunk_size // 2:
                chunks.append(current_chunk[: split_pos + 1].strip())
                current_chunk = current_chunk[split_pos + 1 :].strip()
            else:
                # 找不到好的切分点，硬切
                chunks.append(current_chunk[:chunk_size].strip())
                current_chunk = current_chunk[chunk_size:].strip()

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    # 过滤太短的段
    chunks = [c for c in chunks if len(c) >= 10]

    return chunks


async def process_document(document_id: int, db: AsyncSession) -> Document:
    """
    文档处理全流程：解析 → 分段 → 向量化 → 存储

    Args:
        document_id: 文档ID
        db: 数据库会话

    Returns:
        处理后的文档对象
    """
    # 1. 获取文档
    result = await db.execute(select(Document).where(Document.id == document_id))
    doc = result.scalar_one_or_none()
    if not doc:
        raise ValueError(f"文档不存在: {document_id}")

    try:
        # 2. 解析文档提取文本
        doc.status = DocumentStatus.CHUNKING
        await db.flush()

        text = parse_document(doc.file_path, doc.file_type)
        if not text.strip():
            raise ValueError("文档内容为空")

        # 3. 语义分段
        chunks_text = split_text_semantic(text)
        if not chunks_text:
            raise ValueError("分段结果为空")

        logger.info(f"文档 '{doc.filename}' 分为 {len(chunks_text)} 段")

        # 4. 保存分段到数据库
        doc.status = DocumentStatus.CHUNKED
        doc.chunk_count = len(chunks_text)
        await db.flush()

        for idx, chunk_text in enumerate(chunks_text):
            chunk = DocumentChunk(
                document_id=doc.id,
                chunk_index=idx,
                content=chunk_text,
                content_hash=compute_content_hash(chunk_text),
                token_count=estimate_tokens(chunk_text),
            )
            db.add(chunk)

        await db.flush()

        # 5. 向量化
        doc.status = DocumentStatus.EMBEDDING
        await db.flush()

        # 获取刚创建的分段（带ID）
        result = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index)
        )
        chunks = result.scalars().all()

        embeddings = await embed_texts([c.content for c in chunks])

        # 6. 保存向量
        for chunk, embedding in zip(chunks, embeddings):
            chunk.embedding = embedding

        doc.status = DocumentStatus.COMPLETED
        await db.flush()

        logger.info(f"文档 '{doc.filename}' 处理完成: {len(chunks)} 段")

    except Exception as e:
        doc.status = DocumentStatus.FAILED
        await db.flush()
        message = describe_exception(e)
        logger.error(
            "文档处理失败（文档「%s」，id=%s）：%s",
            doc.filename, document_id, message, exc_info=True,
        )
        if isinstance(e, DocumentProcessingError):
            raise
        raise DocumentProcessingError(f"文档「{doc.filename}」处理失败：{message}") from e

    return doc


async def get_document_list(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
) -> tuple[List[Document], int]:
    """
    获取文档列表（分页，同名文件去重保留最新）

    Returns:
        (文档列表, 总数)
    """
    # 去重子查询：每个文件名只保留ID最大的那条（最新上传）
    dedup_sub = (
        select(
            Document.filename,
            func.max(Document.id).label('max_id'),
        )
        .group_by(Document.filename)
    ).subquery()

    # 总数（去重后的文件数）
    count_result = await db.execute(
        select(func.count()).select_from(dedup_sub)
    )
    total = count_result.scalar()

    # 分页查询：只查每个文件名的最新版本，按ID升序
    result = await db.execute(
        select(Document)
        .join(
            dedup_sub,
            (Document.filename == dedup_sub.c.filename) & (Document.id == dedup_sub.c.max_id),
        )
        .order_by(Document.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    documents = result.scalars().all()

    return list(documents), total


async def get_document_by_filename(
    filename: str,
    db: AsyncSession,
) -> Optional[Document]:
    """按文件名查找文档（用于上传查重，检查所有状态）"""
    result = await db.execute(
        select(Document).where(
            Document.filename == filename,
        )
    )
    return result.scalar_one_or_none()


async def get_document_detail(
    document_id: int,
    db: AsyncSession,
) -> Optional[Document]:
    """获取文档详情"""
    result = await db.execute(select(Document).where(Document.id == document_id))
    return result.scalar_one_or_none()


async def get_document_chunks(
    document_id: int,
    db: AsyncSession,
) -> List[DocumentChunk]:
    """获取文档的所有分段（按序号排序）"""
    result = await db.execute(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
    )
    return list(result.scalars().all())


async def delete_document(
    document_id: int,
    db: AsyncSession,
) -> bool:
    """
    删除文档及其所有分段

    注意：文件本身保留在磁盘上（后续可做定时清理）
    """
    doc = await get_document_detail(document_id, db)
    if not doc:
        return False

    # 删除分段（级联删除在数据库层面处理）
    await db.execute(
        delete(Document).where(Document.id == document_id)
    )
    await db.flush()
    return True
