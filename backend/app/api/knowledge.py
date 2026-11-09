"""
知识库管理 API 路由

提供文档上传、列表、详情、删除等功能（仅管理员可访问）
"""
import os
import uuid
import logging
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.auth_deps import require_admin
from app.core.errors import describe_exception
from app.models.document import Document, DocumentStatus
from app.services.document_parser import get_file_type, is_supported
from app.services.knowledge_service import (
    process_document,
    get_document_list,
    get_document_detail,
    get_document_chunks,
    delete_document,
    get_document_by_filename,
)
from app.schemas.document import (
    DocumentInfoResponse,
    DocumentListResponse,
    DocumentDetailResponse,
    DocumentChunkResponse,
    UploadResponse,
    MessageResponse,
)
from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/knowledge", tags=["知识库管理"])

# 文件类型 → MIME 类型映射
MIME_TYPES = {
    'pdf': 'application/pdf',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'txt': 'text/plain; charset=utf-8',
    'md': 'text/markdown; charset=utf-8',
    'html': 'text/html; charset=utf-8',
}


def get_upload_dir() -> str:
    """获取并确保上传目录存在"""
    upload_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        settings.UPLOAD_DIR,
    )
    os.makedirs(upload_dir, exist_ok=True)
    return upload_dir


@router.post("/upload", response_model=UploadResponse, summary="上传文档")
async def upload_document(
    file: UploadFile = File(..., description="文档文件"),
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    上传文档到知识库（仅管理员）

    - 支持 PDF、Word、TXT、Markdown、HTML 格式
    - 上传后自动触发处理流程（分段 + 向量化）
    - 文件大小限制为 MAX_UPLOAD_SIZE_MB
    """
    # 检查文件类型
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="文件名不能为空",
        )

    file_type = get_file_type(file.filename)
    if not file_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的文件格式，支持: PDF, Word, TXT, Markdown, HTML",
        )

    # 读取文件内容
    content = await file.read()
    file_size = len(content)

    # 检查文件大小
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"文件大小超过限制 ({settings.MAX_UPLOAD_SIZE_MB}MB)",
        )

    # 检查是否已存在同名文档
    existing = await get_document_by_filename(file.filename, db)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"文档「{file.filename}」已存在，请勿重复上传",
        )

    # 生成唯一文件名并保存（清洗文件名防止路径遍历）
    upload_dir = get_upload_dir()
    safe_filename = os.path.basename(file.filename) or "unnamed"
    unique_name = f"{uuid.uuid4().hex}_{safe_filename}"
    file_path = os.path.join(upload_dir, unique_name)

    with open(file_path, "wb") as f:
        f.write(content)

    # 创建文档记录
    document = Document(
        filename=file.filename,
        file_type=file_type,
        file_size=file_size,
        file_path=file_path,
        uploader_id=current_user["user_id"],
        status=DocumentStatus.UPLOADED,
    )
    db.add(document)
    await db.flush()
    await db.refresh(document)

    # 异步处理文档（分段+向量化）
    # 注意：实际生产环境应使用 Celery 等任务队列
    try:
        await process_document(document.id, db)
        await db.refresh(document)
    except Exception as e:
        # describe_exception 会拼出"异常类型 + 消息 + 最底层原因"，避免网络异常时消息为空
        message = str(e).strip() or describe_exception(e)
        logger.error(
            "文档上传处理失败（文件「%s」）：%s",
            file.filename, describe_exception(e), exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"文档处理失败：{message}",
        ) from e

    return UploadResponse(
        message="文档上传并处理成功",
        document_id=document.id,
        filename=document.filename,
        status=document.status.value,
    )


@router.get("/list", response_model=DocumentListResponse, summary="文档列表")
async def list_documents(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    获取知识库文档列表（分页，仅管理员）

    - 按上传时间倒序排列
    - 返回文档总数和当前页文档列表
    """
    documents, total = await get_document_list(db, page=page, page_size=page_size)

    return DocumentListResponse(
        total=total,
        documents=[
            DocumentInfoResponse(
                id=doc.id,
                filename=doc.filename,
                file_type=doc.file_type,
                file_size=doc.file_size,
                status=doc.status.value,
                chunk_count=doc.chunk_count,
                uploader_id=doc.uploader_id,
                created_at=doc.created_at,
            )
            for doc in documents
        ],
    )


@router.get("/{document_id}/content", summary="查看文档源内容")
async def get_document_content(
    document_id: int,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    获取文档的完整文本内容（拼接所有分段，按原文顺序，仅管理员）
    """
    doc = await get_document_detail(document_id, db)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    chunks = await get_document_chunks(document_id, db)
    content = "\n\n".join(c.content for c in chunks)

    return {
        "document_id": document_id,
        "filename": doc.filename,
        "content": content,
    }


@router.get("/{document_id}/file", summary="下载原始文件")
async def get_document_file(
    document_id: int,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    返回文档的原始文件（用于前端按原生格式预览，仅管理员）

    - PDF 文件浏览器会内嵌预览
    - HTML 文件浏览器会渲染展示
    - 其他类型触发下载
    """
    doc = await get_document_detail(document_id, db)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    if not os.path.exists(doc.file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="原始文件不存在，可能已被清理",
        )

    media_type = MIME_TYPES.get(doc.file_type, 'application/octet-stream')
    # PDF 和 HTML 内嵌展示，其他类型作为附件下载
    inline_types = {'pdf', 'html'}
    attachment = doc.file_type not in inline_types

    return FileResponse(
        path=doc.file_path,
        media_type=media_type,
        filename=doc.filename,
        content_disposition_type='inline' if not attachment else 'attachment',
    )


@router.get("/{document_id}", response_model=DocumentDetailResponse, summary="文档详情")
async def document_detail(
    document_id: int,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    获取文档详情（含分段内容，仅管理员）
    """
    doc = await get_document_detail(document_id, db)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    chunks = await get_document_chunks(document_id, db)

    return DocumentDetailResponse(
        document=DocumentInfoResponse(
            id=doc.id,
            filename=doc.filename,
            file_type=doc.file_type,
            file_size=doc.file_size,
            status=doc.status.value,
            chunk_count=doc.chunk_count,
            uploader_id=doc.uploader_id,
            created_at=doc.created_at,
        ),
        chunks=[
            DocumentChunkResponse(
                id=c.id,
                chunk_index=c.chunk_index,
                content=c.content,
                token_count=c.token_count,
            )
            for c in chunks
        ],
    )


@router.delete("/{document_id}", response_model=MessageResponse, summary="删除文档")
async def remove_document(
    document_id: int,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    删除文档及其所有分段数据（仅管理员）
    """
    success = await delete_document(document_id, db)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    return MessageResponse(message="文档已删除")
