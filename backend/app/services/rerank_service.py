"""
重排序服务：调用百炼 qwen3.7-text-rerank 模型对检索结果精排

检索阶段追求"快"（从几千条中快速找到候选），
重排序阶段追求"准"（对候选结果精细评分，挑出最相关的）
"""
import logging
import time
from typing import List
import httpx
from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# 百炼 Rerank API 地址
DASHSCOPE_RERANK_URL = (
    "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
)

MAX_RETRIES = 3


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
    """
    if not settings.DASHSCOPE_API_KEY:
        raise ValueError("百炼 API Key 未配置，请在 .env 中设置 DASHSCOPE_API_KEY")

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

    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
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

                    logger.info(
                        f"重排序完成: {len(documents)} 条 → {len(reranked)} 条"
                    )
                    return reranked

                elif response.status_code == 429:
                    wait_time = (attempt + 1) * 2
                    logger.warning(f"Rerank API 限流，等待 {wait_time}s 后重试...")
                    time.sleep(wait_time)

                else:
                    error_msg = (
                        f"Rerank API 返回错误: {response.status_code} {response.text}"
                    )
                    logger.error(error_msg)
                    last_error = Exception(error_msg)

        except httpx.TimeoutException:
            logger.warning(f"Rerank 请求超时，第 {attempt + 1} 次重试...")
            last_error = Exception("请求超时")

        except Exception as e:
            logger.error(f"Rerank 异常: {e}")
            last_error = e

    raise last_error or Exception("重排序失败")
