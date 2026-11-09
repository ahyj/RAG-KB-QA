"""
文本向量化服务

调用阿里百炼 qwen3.7-text-embedding-flash 模型（OpenAI 兼容接口），将文本转换为向量
"""
import asyncio
import logging
from typing import List

import httpx

from app.core.config import get_settings
from app.core.errors import ExternalServiceError, describe_exception

logger = logging.getLogger(__name__)
settings = get_settings()

# 百炼 Embedding API 地址（OpenAI 兼容接口）
DASHSCOPE_EMBEDDING_URL = (
    "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
)

# 单次请求最大文本数
MAX_BATCH_SIZE = 25
# 失败重试次数
MAX_RETRIES = 3

# 百炼是境内服务，直连即可。
# 这里显式 trust_env=False：Windows 开了 Clash 等系统代理后，httpx 会把注册表里的
# 127.0.0.1:7897 当成 https 代理去建 TLS 连接，握手失败并抛出一个 str(e) 为空的
# ConnectError（日志里只显示"向量化异常: "），排查成本很高。
HTTP_CLIENT_OPTIONS = {"timeout": 60.0, "trust_env": False}


def estimate_tokens(text: str) -> int:
    """
    估算文本的 Token 数量（中文按字符数估算）
    qwen3.7-text-embedding-flash 支持最大 128K tokens

    Args:
        text: 文本内容

    Returns:
        估算的 Token 数量
    """
    # 中文：每个字符约1个token；英文：每4个字符约1个token
    chinese_chars = sum(1 for c in text if '一' <= c <= '鿿')
    other_chars = len(text) - chinese_chars
    return chinese_chars + other_chars // 4


async def embed_texts(texts: List[str]) -> List[List[float]]:
    """
    批量将文本转换为向量

    调用百炼 qwen3.7-text-embedding-flash 模型，支持批量处理，自动处理重试和限流。

    Args:
        texts: 待向量化的文本列表

    Returns:
        向量列表，每个向量维度由 VECTOR_DIMENSION 配置决定（当前 1024 维）

    Raises:
        ExternalServiceError: API Key 未配置、接口调用失败、返回维度与配置不一致
    """
    if not settings.DASHSCOPE_API_KEY:
        raise ExternalServiceError("百炼 API Key 未配置，请在 .env 中设置 DASHSCOPE_API_KEY")

    if not texts:
        return []

    all_embeddings: List[List[float]] = []

    # 分批处理（每批最多 MAX_BATCH_SIZE 条）
    for i in range(0, len(texts), MAX_BATCH_SIZE):
        batch = texts[i : i + MAX_BATCH_SIZE]
        logger.info("正在向量化: %d-%d/%d", i + 1, i + len(batch), len(texts))

        embeddings = await _embed_batch(batch)
        all_embeddings.extend(embeddings)

    # 防御性校验：API 实际返回的维度必须与配置一致，否则写库会报错
    actual_dim = len(all_embeddings[0]) if all_embeddings else 0
    if actual_dim != settings.VECTOR_DIMENSION:
        raise ExternalServiceError(
            f"Embedding 维度不匹配：接口返回 {actual_dim} 维，"
            f"配置 VECTOR_DIMENSION={settings.VECTOR_DIMENSION}；"
            f"请让 .env 中的 VECTOR_DIMENSION 与模型（{settings.DASHSCOPE_EMBEDDING_MODEL}）支持的维度一致"
        )

    logger.info(
        "向量化完成: %d 条文本 → %d 个向量（%d 维）",
        len(texts), len(all_embeddings), actual_dim,
    )
    return all_embeddings


async def _embed_batch(texts: List[str]) -> List[List[float]]:
    """
    处理单批文本的向量化（含重试机制）

    失败时抛出 ExternalServiceError，message 里带上模型名、HTTP 状态码、接口返回内容和
    最底层异常原因，避免出现"异常: "这种空信息。

    Args:
        texts: 一批文本（最多 MAX_BATCH_SIZE 条）

    Returns:
        向量列表
    """
    headers = {
        "Authorization": f"Bearer {settings.DASHSCOPE_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": settings.DASHSCOPE_EMBEDDING_MODEL,
        "input": texts,
        # 显式指定维度，必须与数据库 pgvector 列（VECTOR_DIMENSION）保持一致
        # 注意：qwen3.7-text-embedding-flash 最大只支持 1024 维
        "dimensions": settings.VECTOR_DIMENSION,
        "encoding_format": "float",
    }

    last_error: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(**HTTP_CLIENT_OPTIONS) as client:
                response = await client.post(
                    DASHSCOPE_EMBEDDING_URL,
                    json=payload,
                    headers=headers,
                )

            if response.status_code == 200:
                data = response.json()
                embeddings = data["data"]
                # 按 index 排序，确保顺序与输入一致
                embeddings.sort(key=lambda x: x["index"])
                vectors = [e["embedding"] for e in embeddings]

                if len(vectors) != len(texts):
                    raise ExternalServiceError(
                        f"百炼 embedding 接口返回条数不匹配：请求 {len(texts)} 条，"
                        f"返回 {len(vectors)} 条（模型 {settings.DASHSCOPE_EMBEDDING_MODEL}）"
                    )
                return vectors

            # 4xx（限流除外）是参数/权限问题，重试没有意义，直接给出可读错误
            if 400 <= response.status_code < 500 and response.status_code != 429:
                raise ExternalServiceError(
                    f"百炼 embedding 接口返回 HTTP {response.status_code}"
                    f"（模型 {settings.DASHSCOPE_EMBEDDING_MODEL}）：{response.text[:500]}"
                )

            # 429 限流 / 5xx 服务端错误：记录后可重试
            last_error = ExternalServiceError(
                f"百炼 embedding 接口返回 HTTP {response.status_code}"
                f"（第 {attempt}/{MAX_RETRIES} 次）：{response.text[:300]}"
            )
            logger.warning("%s", last_error)

        except ExternalServiceError:
            raise
        except httpx.TimeoutException as e:
            last_error = e
            logger.warning(
                "调用百炼 embedding 接口超时（第 %d/%d 次）：%s",
                attempt, MAX_RETRIES, describe_exception(e),
            )
        except Exception as e:
            last_error = e
            logger.error(
                "调用百炼 embedding 接口异常（第 %d/%d 次）：%s",
                attempt, MAX_RETRIES, describe_exception(e), exc_info=True,
            )

        if attempt < MAX_RETRIES:
            await asyncio.sleep(attempt * 2)

    raise ExternalServiceError(
        f"调用百炼 embedding 接口失败（模型 {settings.DASHSCOPE_EMBEDDING_MODEL}，"
        f"已重试 {MAX_RETRIES} 次）：{describe_exception(last_error)}"
    ) from last_error
