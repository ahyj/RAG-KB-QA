"""
核心配置模块 - 管理所有环境变量和应用配置

通过 pydantic-settings 自动从 .env 文件和环境变量中加载配置。

【优先级约定】.env 文件 > 系统环境变量 > 代码默认值。

为什么这样定：Windows 上如果以前用过 `setx LLM_API_KEY ...`，系统环境变量会
覆盖 .env，导致"明明改了 .env，程序却还在用旧 Key"（表现为接口一直 401），
排查成本极高。所以这里显式让 .env 优先，并在两者冲突时打印警告。
"""
import logging
import os
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

# 计算 .env 文件的绝对路径（确保无论从哪里运行都能找到）
# config.py 在 backend/app/core/ 下，需要向上3级到 backend/
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_ENV_FILE = os.path.join(_BACKEND_DIR, ".env")

logger = logging.getLogger(__name__)

# 旧版本写死在公开代码里的默认值。这些值谁都能看到，等于没有保护，
# 所以现在只用来"识别出没改过的配置"，不再作为可用的默认值。
LEGACY_JWT_SECRET_KEY = "rag-kb-qa-secret-key-change-in-production-2024"
LEGACY_ADMIN_PASSWORD = "123456"


class InsecureConfigError(RuntimeError):
    """
    安全相关配置缺失，或仍是旧版本的固定默认值。

    约定：异常信息只说明"哪个配置不对、应该怎么配"，绝不包含配置值本身，
    避免密钥/密码被写进日志、报错页面或工单截图里。
    """


# 这些配置只在 backend/.env 里维护；若系统里还存在同名环境变量，启动时给出提示
_ENV_CONFLICT_HINT = (
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "EMBEDDING_API_KEY",
    "EMBEDDING_BASE_URL",
    "EMBEDDING_MODEL",
    "RERANK_API_KEY",
    "RERANK_BASE_URL",
    "RERANK_MODEL",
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
    DEBUG: bool = False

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
    # JWT_SECRET_KEY 没有可用默认值：必须在 backend/.env 里显式配置（见 validate_jwt_secret_key）
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24小时

    # 管理员默认配置（仅在首次启动时使用）
    # ADMIN_PASSWORD 没有可用默认值：首次创建管理员时必须显式配置（见 validate_first_admin_password）
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = ""

    # 模型配置按调用角色命名（LLM / EMBEDDING / RERANK），换厂商不用改变量名。
    # 真实 Key 只在 backend/.env 里配置，代码里不放（仓库是公开的）

    # LLM 对话：OpenAI 兼容接口
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    LLM_MODEL: str = ""

    # Embedding：OpenAI 兼容 /embeddings 接口
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
    EMBEDDING_MODEL: str = "qwen3.7-text-embedding-flash"

    # Rerank：百炼 text-rerank 原生接口
    RERANK_API_KEY: str = ""
    RERANK_BASE_URL: str = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
    RERANK_MODEL: str = "qwen3.7-text-rerank"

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


def validate_jwt_secret_key(value: Optional[str]) -> str:
    """
    校验 JWT 签名密钥是否可用：缺失、只有空白，或仍是旧固定默认值，都算不可用。

    这是"启动即失败"的把关点：宁可服务起不来，也不要带着谁都知道的密钥对外提供登录。

    Args:
        value: 配置里的 JWT_SECRET_KEY

    Returns:
        原样返回密钥，方便调用方直接使用

    Raises:
        InsecureConfigError: 密钥不可用。异常信息里不含密钥内容。
    """
    key = "" if value is None else value
    if not key.strip():
        raise InsecureConfigError(
            "启动失败：未配置 JWT_SECRET_KEY。现在必须显式配置 JWT_SECRET_KEY"
            "（在 backend/.env 里写一行随机字符串，例如 `openssl rand -hex 32` 的输出），"
            "代码不再提供默认密钥。"
        )
    if key == LEGACY_JWT_SECRET_KEY:
        raise InsecureConfigError(
            "启动失败：JWT_SECRET_KEY 仍是旧版本写死在代码里的固定默认值，"
            "必须显式配置 JWT_SECRET_KEY 为一段随机字符串"
            "（例如 `openssl rand -hex 32` 的输出）。"
        )
    return key


def validate_first_admin_password(value: Optional[str]) -> str:
    """
    校验"首次创建管理员账号"时使用的初始密码。

    只在库里还没有管理员账号时才调用；管理员已存在的老部署不需要配置这个密码。

    Args:
        value: 配置里的 ADMIN_PASSWORD

    Returns:
        原样返回密码，方便调用方直接使用

    Raises:
        InsecureConfigError: 密码缺失、只有空白，或仍是旧版本的弱默认值。异常信息里不含密码内容。
    """
    password = "" if value is None else value
    if not password.strip():
        raise InsecureConfigError(
            "启动失败：首次创建管理员账号需要显式配置 ADMIN_PASSWORD（当前为空）。"
            "请在 backend/.env 里设置一个强密码后再启动；管理员账号已存在时可以不配置。"
        )
    if password == LEGACY_ADMIN_PASSWORD:
        raise InsecureConfigError(
            "启动失败：ADMIN_PASSWORD 仍是旧版本的弱默认值，"
            "首次创建管理员账号必须显式配置 ADMIN_PASSWORD 为强密码；"
            "管理员账号已存在时可以不配置。"
        )
    return password


@lru_cache()
def get_settings() -> Settings:
    """
    获取应用配置（带缓存）
    使用 lru_cache 确保全局只创建一个 Settings 实例

    安全相关配置在这里统一把关：密钥不可用就抛 InsecureConfigError，
    服务（uvicorn app.main:app）会在导入/启动阶段直接失败，而不是带着不安全的默认值跑起来。
    """
    settings = Settings()

    # JWT 签名密钥缺失或仍是旧默认值 → 启动失败（报错信息不含密钥内容）
    validate_jwt_secret_key(settings.JWT_SECRET_KEY)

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
