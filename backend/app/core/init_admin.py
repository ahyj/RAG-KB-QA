"""
管理员初始化模块

应用启动时自动检查并创建默认管理员账号

安全约定：
- 初始密码不再有默认值，首次创建管理员时必须显式配置 ADMIN_PASSWORD；
- 管理员账号已存在时不读 ADMIN_PASSWORD，老部署不需要补配置也能正常启动；
- 日志里只记用户名，绝不记密码（也不记哈希）。
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.user import User, UserRole
from app.core.security import hash_password
from app.core.config import InsecureConfigError, get_settings, validate_first_admin_password

logger = logging.getLogger(__name__)
settings = get_settings()


async def init_admin_user(db: AsyncSession):
    """
    初始化管理员账号

    检查 admin 用户是否存在，不存在则自动创建。
    创建时使用配置中的 ADMIN_USERNAME 和 ADMIN_PASSWORD；
    ADMIN_PASSWORD 缺失或仍是旧弱默认值 → 抛 InsecureConfigError，启动失败。

    Args:
        db: 数据库会话（由调用方负责 commit/rollback）
    """
    result = await db.execute(
        select(User).where(User.username == settings.ADMIN_USERNAME)
    )
    admin = result.scalar_one_or_none()

    if admin is not None:
        if admin.role != UserRole.ADMIN:
            raise InsecureConfigError(
                "启动失败：ADMIN_USERNAME 配置冲突，同名账号不是管理员。"
                "请配置其他管理员用户名；现有账号及角色保持不变。"
            )
        # 已有管理员：不校验 ADMIN_PASSWORD，避免老部署因为没配密码而起不来
        logger.info("管理员账号已存在: %s", settings.ADMIN_USERNAME)
        return

    # 只有"确实要新建管理员"时才要求显式配置初始密码
    password = validate_first_admin_password(settings.ADMIN_PASSWORD)

    admin = User(
        username=settings.ADMIN_USERNAME,
        password_hash=hash_password(password),
        role=UserRole.ADMIN,
    )
    db.add(admin)
    await db.flush()
    # 只记用户名：日志里不得出现任何凭据
    logger.info("✅ 管理员账号已创建: %s", settings.ADMIN_USERNAME)
