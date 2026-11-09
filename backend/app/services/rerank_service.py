"""
重排序服务：调用百炼 qwen3.7-text-rerank 模型对检索结果精排

检索阶段追求"快"（从几千条中快速找到候选），
重排序阶段追求"准"（对候选结果精细评分，挑出最相关的）
"""
import asyncio
import logging
from typing import List

import httpx

from app.core.config import get_settings
from app.core.errors import ExternalServiceError, describe_exception

logger = logging.getLogger(__name__)
settings = get_settings()

# 百炼 Rerank API 地址
DASHSCOPE_RERANK_URL = (
    "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
)

MAX_RETRIES = 3

# 直连、不走系统代理（原因见 embedding_service.py 顶部注释）
HTTP_CLIENT_OPTIONS = {"timeout": 60.0, "trust_env": False}


async def rerank(
    query: str,
    documents: List[dict],
    top_k: int = 5,
    return_documents: bool = True,
) -> List[dict]:
    """
    对检索到的文档片段进行重排序

    Args:
        query: 用户原始提问
        documents: 检索到的文档列表，每个文档需包含 content 字段
        top_k: 返回最相关的前 N 条
        return_documents: 是否在结果中返回文档内容

    Returns:
        按相关性降序排列的文档列表，每项包含 index/relevance_score/document

    Raises:
        ExternalServiceError: API Key 未配置或接口调用失败
    """
    if not settings.DASHSCOPE_API_KEY:
        raise ExternalServiceError("百炼 API Key 未配置，请在 .env 中设置 DASHSCOPE_API_KEY")

    if not documents:
        return []

    # 提取文档内容
    doc_texts = [doc["content"] for doc in documents]

    headers = {
        "Authorization": f"Bearer {settings.DASHSCOPE_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": settings.DASHSCOPE_RERANK_MODEL,
        "input": {
            "query": query,
            "documents": doc_texts,
        },
        "parameters": {
            "top_n": min(top_k, len(doc_texts)),
            "return_documents": return_documents,
        },
    }

    last_error: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(**HTTP_CLIENT_OPTIONS) as client:
                response = await client.post(
                    DASHSCOPE_RERANK_URL,
                    json=payload,
                    headers=headers,
                )

            if response.status_code == 200:
                data = response.json()
                results = data.get("output", {}).get("results", [])

                # 将结果映射回原始文档
                reranked = []
                for item in results:
                    idx = item.get("index", 0)
                    if idx < len(documents):
                        doc = documents[idx].copy()
                        doc["rerank_score"] = item.get("relevance_score", 0)
                        reranked.append(doc)

                logger.info("重排序完成: %d 条 → %d 条", len(documents), len(reranked))
                return reranked

            # 4xx（限流除外）是参数/权限问题，重试没有意义
            if 400 <= response.status_code < 500 and response.status_code != 429:
                raise ExternalServiceError(
                    f"百炼 rerank 接口返回 HTTP {response.status_code}"
                    f"（模型 {settings.DASHSCOPE_RERANK_MODEL}）：{response.text[:500]}"
                )

            last_error = ExternalServiceError(
                f"百炼 rerank 接口返回 HTTP {response.status_code}"
                f"（第 {attempt}/{MAX_RETRIES} 次）：{response.text[:300]}"
            )
            logger.warning("%s", last_error)

        except ExternalServiceError:
            raise
        except httpx.TimeoutException as e:
            last_error = e
            logger.warning(
                "调用百炼 rerank 接口超时（第 %d/%d 次）：%s",
                attempt, MAX_RETRIES, describe_exception(e),
            )
        except Exception as e:
            last_error = e
            logger.error(
                "调用百炼 rerank 接口异常（第 %d/%d 次）：%s",
                attempt, MAX_RETRIES, describe_exception(e), exc_info=True,
            )

        if attempt < MAX_RETRIES:
            await asyncio.sleep(attempt * 2)

    raise ExternalServiceError(
        f"调用百炼 rerank 接口失败（模型 {settings.DASHSCOPE_RERANK_MODEL}，"
        f"已重试 {MAX_RETRIES} 次）：{describe_exception(last_error)}"
    ) from last_error
