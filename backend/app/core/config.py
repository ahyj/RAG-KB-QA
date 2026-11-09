"""
核心配置模块 - 管理所有环境变量和应用配置

通过 pydantic-settings 自动从 .env 文件和环境变量中加载配置
"""
import os
from pydantic_settings import BaseSettings
from functools import lru_cache

# 计算 .env 文件的绝对路径（确保无论从哪里运行都能找到）
# config.py 在 backend/app/core/ 下，需要向上3级到 backend/
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Settings(BaseSettings):
    """应用配置类"""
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

    # DeepSeek LLM 配置（阶段4使用）
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"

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

    class Config:
        env_file = os.path.join(_BACKEND_DIR, ".env")
        env_file_encoding = "utf-8"
        # 允许读取环境变量（.env 文件中的变量会覆盖默认值）


@lru_cache()
def get_settings() -> Settings:
    """
    获取应用配置（带缓存）
    使用 lru_cache 确保全局只创建一个 Settings 实例
    """
    return Settings()
