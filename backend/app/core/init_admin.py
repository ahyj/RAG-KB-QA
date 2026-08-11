"""
管理员初始化模块

应用启动时自动检查并创建默认管理员账号
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.user import User, UserRole
from app.core.security import hash_password
from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


async def init_admin_user(db: AsyncSession):
    """
    初始化管理员账号

    检查 admin 用户是否存在，不存在则自动创建
    使用配置中的 ADMIN_USERNAME 和 ADMIN_PASSWORD
    """
    result = await db.execute(
        select(User).where(User.username == settings.ADMIN_USERNAME)
    )
    admin = result.scalar_one_or_none()

    if admin is None:
        admin = User(
            username=settings.ADMIN_USERNAME,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            role=UserRole.ADMIN,
        )
        db.add(admin)
        await db.flush()
        logger.info(
            f"✅ 管理员账号已创建: {settings.ADMIN_USERNAME} / {settings.ADMIN_PASSWORD}"
        )
    else:
        logger.info(f"管理员账号已存在: {settings.ADMIN_USERNAME}")
