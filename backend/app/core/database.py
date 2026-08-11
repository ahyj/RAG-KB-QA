"""
数据库连接管理模块

使用 SQLAlchemy 异步引擎连接 PostgreSQL，通过 pgvector 扩展支持向量存储
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.core.config import get_settings

settings = get_settings()

# 异步数据库连接URL
DATABASE_URL = (
    f"postgresql+asyncpg://{settings.DB_USER}:{settings.DB_PASSWORD}"
    f"@{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}"
)

# 同步数据库连接URL（用于 pgvector 注册等需要同步操作场景）
DATABASE_URL_SYNC = (
    f"postgresql+psycopg2://{settings.DB_USER}:{settings.DB_PASSWORD}"
    f"@{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}"
)

# 创建异步引擎
engine = create_async_engine(
    DATABASE_URL,
    echo=settings.DEBUG,       # 开发环境打印SQL日志
    pool_size=20,              # 连接池大小
    max_overflow=10,           # 最大溢出连接数
    pool_pre_ping=True,        # 连接前检查可用性
)

# 异步会话工厂
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """SQLAlchemy 声明式基类，所有数据模型继承自此类"""
    pass


async def get_db() -> AsyncSession:
    """
    获取数据库会话（依赖注入用）

    用法示例：
        @app.get("/users")
        async def get_users(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db():
    """
    初始化数据库 - 创建所有表

    在应用启动时调用，确保所有模型对应的表都已存在
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def enable_pgvector():
    """
    启用 pgvector 向量扩展

    在应用启动时调用，确保向量功能可用
    """
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


async def close_db():
    """关闭数据库连接"""
    await engine.dispose()
