"""
数据库重复文档清理脚本

功能：查找 documents 表中同名文件，每个文件名只保留 ID 最大的（最新上传），
      删除其余旧记录（物理文件 + 数据库记录 + 关联的分段数据）。

用法（在项目根目录运行）：
    cd "e:/developProject/VSCode/RAG问答"
    PYTHONUTF8=1 PYTHONPATH="e:/developProject/VSCode/RAG问答/backend" .venv/Scripts/python.exe backend/cleanup_duplicates.py
"""
import os
import asyncio
import logging

from sqlalchemy import select, func, delete
from app.core.database import async_session_factory
from app.models.document import Document

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)


async def cleanup_duplicates():
    """清理重复文档：同名文件只保留ID最大的，删除其余"""
    async with async_session_factory() as db:
        # 1. 找出所有有重复的文件名
        dup_result = await db.execute(
            select(
                Document.filename,
                func.count(Document.id).label('cnt'),
                func.max(Document.id).label('keep_id'),
                func.array_agg(Document.id).label('all_ids'),
            )
            .group_by(Document.filename)
            .having(func.count(Document.id) > 1)
        )
        duplicates = dup_result.all()

        if not duplicates:
            logger.info("没有发现重复文档，无需清理")
            return

        logger.info(f"发现 {len(duplicates)} 组重复文件名，开始清理...")

        total_deleted = 0

        for filename, cnt, keep_id, all_ids in duplicates:
            # 找出需要删除的ID（除了keep_id以外的所有）
            ids_to_delete = [id for id in all_ids if id != keep_id]
            logger.info(f"  「{filename}」: 共{cnt}条，保留ID={keep_id}，删除ID={ids_to_delete}")

            # 获取要删除的文档记录（为了删除物理文件）
            docs_result = await db.execute(
                select(Document).where(Document.id.in_(ids_to_delete))
            )
            docs_to_delete = docs_result.scalars().all()

            # 删除物理文件
            for doc in docs_to_delete:
                if doc.file_path and os.path.exists(doc.file_path):
                    try:
                        os.remove(doc.file_path)
                        logger.info(f"    已删除物理文件: {doc.file_path}")
                    except OSError as e:
                        logger.warning(f"    删除物理文件失败: {doc.file_path}, 错误: {e}")

            # 删除数据库记录（级联删除会自动删除关联的 chunks）
            await db.execute(
                delete(Document).where(Document.id.in_(ids_to_delete))
            )
            total_deleted += len(ids_to_delete)

        await db.commit()
        logger.info(f"\n清理完成！共删除 {total_deleted} 条重复记录")


if __name__ == '__main__':
    asyncio.run(cleanup_duplicates())
