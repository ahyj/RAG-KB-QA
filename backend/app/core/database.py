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
    hide_parameters=True,      # SQL 日志和异常不输出绑定参数（含密码哈希）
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
    初始化数据库 - 创建所有表 + 性能索引

    在应用启动时调用，确保所有模型对应的表都已存在，
    并创建阶段6新增的查询性能索引（使用 IF NOT EXISTS 确保幂等）
    """
    from sqlalchemy import text

    async with engine.begin() as conn:
        # 创建所有表（新表）
        await conn.run_sync(Base.metadata.create_all)
        # 向量维度自愈：老库的 embedding 列可能是旧维度（如 1536），
        # 与当前 VECTOR_DIMENSION 不一致时自动改成配置的维度。
        # 只有表里没有向量数据时才能安全转换；有数据则给出明确报错，避免悄悄丢数据。
        await conn.execute(text(f"""
            DO $$
            DECLARE
                current_type text;
            BEGIN
                SELECT format_type(atttypid, atttypmod)
                  INTO current_type
                  FROM pg_attribute
                 WHERE attrelid = 'document_chunks'::regclass
                   AND attname = 'embedding';

                IF current_type IS NOT NULL
                   AND current_type <> 'vector({settings.VECTOR_DIMENSION})' THEN
                    IF EXISTS (SELECT 1 FROM document_chunks WHERE embedding IS NOT NULL) THEN
                        RAISE EXCEPTION
                            'document_chunks.embedding 当前为 %，与配置的 vector(%) 不一致；请清空已有文档后重新入库',
                            current_type, {settings.VECTOR_DIMENSION};
                    END IF;
                    ALTER TABLE document_chunks
                        ALTER COLUMN embedding TYPE vector({settings.VECTOR_DIMENSION});
                END IF;
            END $$;
        """))
        # 创建阶段6新增的性能索引（对已有表安全，不存在则创建）
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_documents_uploader_id ON documents(uploader_id)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_documents_created_at ON documents(created_at)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_conversations_updated_at ON conversations(updated_at)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_messages_created_at ON messages(created_at)"))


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
