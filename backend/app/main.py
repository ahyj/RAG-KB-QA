"""
RAG-KB-QA 企业知识库问答系统 - FastAPI 应用入口
"""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.database import init_db, async_session_factory, enable_pgvector
from app.core.errors import RagServiceError, describe_exception
from app.core.init_admin import init_admin_user
from app.api import auth, knowledge, qa, conversations

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    应用生命周期管理

    启动时：启用 pgvector 扩展、初始化数据库表、创建管理员账号
    关闭时：清理资源
    """
    logger.info("🚀 RAG-KB-QA 服务启动中...")

    # 打印当前模型配置（不输出 Key 内容，只显示是否已配置），方便确认 .env 是否真的生效
    from app.core.config import get_settings
    _settings = get_settings()
    logger.info(
        "LLM 配置: base_url=%s | model=%s | key=%s",
        _settings.LLM_BASE_URL,
        _settings.LLM_MODEL,
        "已配置" if _settings.LLM_API_KEY else "未配置",
    )
    logger.info(
        "Embedding 配置: model=%s | 维度=%d | key=%s",
        _settings.EMBEDDING_MODEL,
        _settings.VECTOR_DIMENSION,
        "已配置" if _settings.EMBEDDING_API_KEY else "未配置",
    )
    logger.info(
        "Rerank 配置: model=%s | key=%s",
        _settings.RERANK_MODEL,
        "已配置" if _settings.RERANK_API_KEY else "未配置",
    )

    # 导入所有模型（必须在 init_db 之前，确保表被识别）
    import app.models  # noqa: F401

    # 启用 pgvector 向量扩展
    await enable_pgvector()
    logger.info("✅ pgvector 扩展已启用")

    # 初始化数据库表
    await init_db()
    logger.info("✅ 数据库表初始化完成")

    # 初始化管理员账号
    async with async_session_factory() as db:
        try:
            await init_admin_user(db)
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    logger.info("✅ 管理员账号检查完成")

    yield  # 应用运行中...

    logger.info("👋 RAG-KB-QA 服务关闭")


# Sentry Agent Tracing（可选）：DSN 为空时零影响；非必要数据采集全部关掉，
# gen_ai inputs/outputs 仅在合成 demo 数据时开启，不要用真实知识库内容跑演示。
from app.core.config import get_settings as _get_settings_for_sentry

_sentry_settings = _get_settings_for_sentry()
if _sentry_settings.SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(
        dsn=_sentry_settings.SENTRY_DSN,
        traces_sample_rate=_sentry_settings.SENTRY_TRACES_SAMPLE_RATE,
        data_collection={
            "gen_ai": {"inputs": True, "outputs": True},
            "http_bodies": [],
            "stack_frame_variables": False,
            "user_info": False,
            "database_query_data": False,
        },
    )
    logger.info("Sentry Agent Tracing 已启用")

app = FastAPI(
    title="RAG-KB-QA",
    description="企业级 RAG 知识库问答系统 - 支持知识库管理、智能问答、多用户会话",
    version="0.5.0",
    lifespan=lifespan,
)

# CORS 跨域配置（开发环境允许前端 Vite 开发服务器访问）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册 API 路由
app.include_router(auth.router)
app.include_router(knowledge.router)
app.include_router(qa.router)
app.include_router(conversations.router)


# ==================== 统一异常处理 ====================
# 约定：对外返回的错误信息必须能看懂（谁、做了什么、失败原因），
# 不要把 "Internal Server Error" 这种空信息直接丢给前端。

@app.exception_handler(RagServiceError)
async def rag_service_error_handler(request: Request, exc: RagServiceError):
    """业务异常（外部服务失败、文档处理失败等）：返回 502 + 可读原因"""
    logger.error(
        "接口处理失败 %s %s：%s",
        request.method, request.url.path, describe_exception(exc), exc_info=exc,
    )
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """兜底异常：记录完整异常链，返回 500 + 可读原因"""
    logger.error(
        "接口未处理异常 %s %s：%s",
        request.method, request.url.path, describe_exception(exc), exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": f"服务器内部错误：{describe_exception(exc)}"},
    )


@app.get("/")
async def root():
    """根路径 - 健康检查"""
    return {"message": "RAG-KB-QA 服务运行中", "version": "0.3.0"}


@app.get("/health")
async def health_check():
    """健康检查接口"""
    return {"status": "ok"}
