"""
文本向量化服务

调用阿里百炼 qwen3.7-text-embedding 模型（OpenAI 兼容接口），将文本转换为向量
"""
import logging
import hashlib
import time
from typing import List
import httpx
from app.core.config import get_settings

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


def estimate_tokens(text: str) -> int:
    """
    估算文本的 Token 数量（中文按字符数估算）
    qwen3.7-text-embedding 支持最大 128K tokens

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

    调用百炼 qwen3.7-text-embedding 模型，支持批量处理，
    自动处理重试和限流

    Args:
        texts: 待向量化的文本列表

    Returns:
        向量列表，每个向量维度由 VECTOR_DIMENSION 配置决定（当前 1024 维）

    Raises:
        ValueError: API Key 未配置
        Exception: API 调用失败
    """
    if not settings.DASHSCOPE_API_KEY:
        raise ValueError("百炼 API Key 未配置，请在 .env 中设置 DASHSCOPE_API_KEY")

    all_embeddings = []

    # 分批处理（每批最多 MAX_BATCH_SIZE 条）
    for i in range(0, len(texts), MAX_BATCH_SIZE):
        batch = texts[i : i + MAX_BATCH_SIZE]
        logger.info(f"正在向量化: {i+1}-{i+len(batch)}/{len(texts)}")

        embeddings = await _embed_batch(batch)
        all_embeddings.extend(embeddings)

    # 防御性校验：API 实际返回的维度必须与配置一致，否则写库会报错
    if all_embeddings and len(all_embeddings[0]) != settings.VECTOR_DIMENSION:
        raise ValueError(
            f"Embedding 维度不匹配：API 返回 {len(all_embeddings[0])} 维，"
            f"配置 VECTOR_DIMENSION={settings.VECTOR_DIMENSION}"
        )

    logger.info(f"向量化完成: {len(texts)} 条文本 → {len(all_embeddings)} 个向量")
    return all_embeddings


async def _embed_batch(texts: List[str]) -> List[List[float]]:
    """
    处理单批文本的向量化（含重试机制）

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

    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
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
                    return [e["embedding"] for e in embeddings]

                elif response.status_code == 429:
                    # 限流：等待后重试
                    wait_time = (attempt + 1) * 2
                    logger.warning(f"API 限流，等待 {wait_time}s 后重试...")
                    time.sleep(wait_time)

                else:
                    error_msg = f"百炼 API 返回错误: {response.status_code} {response.text}"
                    logger.error(error_msg)
                    last_error = Exception(error_msg)

        except httpx.TimeoutException:
            logger.warning(f"请求超时，第 {attempt + 1} 次重试...")
            last_error = Exception("请求超时")

        except Exception as e:
            logger.error(f"向量化异常: {e}")
            last_error = e

    raise last_error or Exception("向量化失败")
