"""
核心配置模块 - 管理所有环境变量和应用配置

通过 pydantic-settings 自动从 .env 文件和环境变量中加载配置。

【优先级约定】.env 文件 > 系统环境变量 > 代码默认值。

为什么这样定：Windows 上如果以前用过 `setx DEEPSEEK_API_KEY ...`，系统环境变量会
覆盖 .env，导致"明明改了 .env，程序却还在用旧 Key"（表现为接口一直 401），
排查成本极高。所以这里显式让 .env 优先，并在两者冲突时打印警告。
"""
import logging
import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# 计算 .env 文件的绝对路径（确保无论从哪里运行都能找到）
# config.py 在 backend/app/core/ 下，需要向上3级到 backend/
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_ENV_FILE = os.path.join(_BACKEND_DIR, ".env")

logger = logging.getLogger(__name__)

# 这些配置只在 backend/.env 里维护；若系统里还存在同名环境变量，启动时给出提示
_ENV_CONFLICT_HINT = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "DASHSCOPE_API_KEY",
)


class Settings(BaseSettings):
    """应用配置类"""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 应用基础配置
    APP_NAME: str = "RAG-KB-QA"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = True

    # 数据库配置
    DB_HOST: str = "localhost"
    # 宿主机 5432 被本机 PostgreSQL 18 服务占用，Docker 数据库映射到 5433
    DB_PORT: int = 5433
    DB_USER: str = "ragbkb"
    DB_PASSWORD: str = "ragbkb123"
    DB_NAME: str = "rag_kb_qa"

    # Redis 配置
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0

    # JWT 认证配置
    JWT_SECRET_KEY: str = "rag-kb-qa-secret-key-change-in-production-2024"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24小时

    # 管理员默认配置（仅在首次启动时使用）
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "123456"

    # LLM 对话配置（阶段4使用）
    # 当前接的是百炼平台的 OpenAI 兼容接口，具体 Key / 地址 / 模型名都只在 backend/.env 里配置，
    # 代码里不放真实 Key（仓库是公开的）
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = ""
    DEEPSEEK_MODEL: str = ""

    # 百炼 Embedding 配置（阶段3使用）
    DASHSCOPE_API_KEY: str = ""
    DASHSCOPE_EMBEDDING_MODEL: str = "qwen3.7-text-embedding-flash"

    # 百炼 Rerank 配置（阶段4使用）
    DASHSCOPE_RERANK_MODEL: str = "qwen3.7-text-rerank"

    # 向量配置
    # 注意：qwen3.7-text-embedding-flash 最大只支持 1024 维（请求 1536 也只会返回 1024），
    # 数据库 pgvector 列维度必须与这里保持一致，否则写入会报维度错误
    VECTOR_DIMENSION: int = 1024

    # 文档上传配置
    MAX_UPLOAD_SIZE_MB: int = 50
    UPLOAD_DIR: str = "uploads"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        """调整配置来源优先级：.env 文件 > 系统环境变量 > 默认值"""
        return (init_settings, dotenv_settings, env_settings, file_secret_settings)


@lru_cache()
def get_settings() -> Settings:
    """
    获取应用配置（带缓存）
    使用 lru_cache 确保全局只创建一个 Settings 实例
    """
    settings = Settings()

    # 如果系统环境变量和 .env 冲突（例如以前 setx 过旧 Key），提示一下，避免"改了 .env 不生效"
    for name in _ENV_CONFLICT_HINT:
        env_value = os.environ.get(name)
        file_value = getattr(settings, name, "")
        if env_value and file_value and env_value != file_value:
            logger.warning(
                "系统环境变量 %s 与 backend/.env 不一致，已按 .env 生效（环境变量被忽略）；"
                "如果以后想用环境变量，请先删除系统里的这个变量",
                name,
            )
    return settings
