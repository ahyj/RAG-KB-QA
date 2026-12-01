"""
Redis 语义缓存服务

将用户问答结果缓存在 Redis 中，相似问题直接返回缓存答案：
1. 对用户问题生成向量（embedding）
2. 与 Redis 中已有问题的向量做余弦相似度比较
3. 相似度 >= 85% 时命中缓存，直接返回缓存的答案
4. 未命中则走正常 RAG 流程，结果写入缓存

使用方式：
    from app.services.cache_service import search_cache, save_to_cache

    cached = await search_cache("什么是年假？")
    if cached:
        return cached  # {"question", "answer", "citations"}

    # 正常问答流程...
    answer = "年假是..."
    await save_to_cache("什么是年假？", answer, citations)
"""
import json
import hashlib
import logging
from typing import Optional
import numpy as np
import redis.asyncio as redis
from app.core.config import get_settings
from app.core.errors import describe_exception
from app.services.embedding_service import embed_texts

logger = logging.getLogger(__name__)
settings = get_settings()

# 缓存配置
CACHE_SIMILARITY_THRESHOLD = 0.85   # 相似度阈值（85%）
# 独立问答使用独立版本空间，避免读取历史会话答案，也不被旧版 rag:cache:* 扫描。
CACHE_KEY_PREFIX = "rag:qa:cache:v2"       # Redis 键前缀
CACHE_TTL_SECONDS = 60 * 60 * 24 * 7  # 缓存有效期：7天

# Redis 连接池（模块级单例，延迟初始化）
_redis_pool: Optional[redis.ConnectionPool] = None


async def _get_redis() -> redis.Redis:
    """获取 Redis 异步连接（懒加载连接池）"""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.ConnectionPool(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=settings.REDIS_DB,
            decode_responses=True,
            max_connections=10,
        )
    return redis.Redis(connection_pool=_redis_pool)


def _cosine_similarity(a: list, b: list) -> float:
    """
    计算两个向量的余弦相似度

    余弦相似度范围 [-1, 1]，值越大表示越相似。
    使用 numpy 加速计算。
    """
    a_arr = np.array(a, dtype=np.float64)
    b_arr = np.array(b, dtype=np.float64)
    dot = np.dot(a_arr, b_arr)
    norm_a = np.linalg.norm(a_arr)
    norm_b = np.linalg.norm(b_arr)
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(dot / (norm_a * norm_b))


def _make_cache_key(question: str) -> str:
    """根据问题文本生成缓存键（用 MD5 哈希避免 Key 过长）"""
    content_hash = hashlib.md5(question.encode("utf-8")).hexdigest()
    return f"{CACHE_KEY_PREFIX}:{content_hash}"


async def search_cache(question: str) -> Optional[dict]:
    """
    在 Redis 缓存中搜索相似问题

    流程：
    1. 对输入问题生成向量
    2. 遍历 Redis 中所有缓存条目
    3. 计算相似度，找最高分
    4. 最高分 >= 85% 阈值 → 命中，返回缓存答案
    5. 否则 → 未命中，返回 None

    Args:
        question: 用户问题

    Returns:
        命中时返回 {"question", "answer", "citations"}，未命中返回 None
    """
    try:
        r = await _get_redis()

        # 获取所有缓存键
        keys = await r.keys(f"{CACHE_KEY_PREFIX}:*")
        if not keys:
            logger.info("缓存为空，未命中")
            return None

        # 对当前问题生成向量
        embeddings = await embed_texts([question])
        question_embedding = embeddings[0]

        # 遍历所有缓存，计算相似度，找最高分
        best_similarity = 0.0
        best_entry = None

        for key in keys:
            data = await r.get(key)
            if not data:
                continue
            try:
                entry = json.loads(data)
            except json.JSONDecodeError:
                continue

            cached_embedding = entry.get("embedding")
            if not cached_embedding:
                continue

            sim = _cosine_similarity(question_embedding, cached_embedding)
            if sim > best_similarity:
                best_similarity = sim
                best_entry = entry

        if best_similarity >= CACHE_SIMILARITY_THRESHOLD and best_entry:
            logger.info(
                f"缓存命中！相似度: {best_similarity:.2%}, "
                f"缓存问题: '{best_entry.get('question', '')[:50]}...'"
            )
            return {
                "question": best_entry["question"],
                "answer": best_entry["answer"],
                "citations": best_entry.get("citations", []),
            }

        logger.info(f"缓存未命中（最高相似度: {best_similarity:.2%}，阈值: {CACHE_SIMILARITY_THRESHOLD:.0%}）")
        return None

    except Exception as e:
        # Redis 不可用时降级：等同于缓存未命中，不影响正常问答
        logger.warning("Redis 缓存查询异常，降级跳过：%s", describe_exception(e))
        return None


async def save_to_cache(question: str, answer: str, citations: list) -> None:
    """
    将问答结果保存到 Redis 缓存

    同时保存问题向量，供后续相似度比较使用。

    Args:
        question: 用户问题
        answer: AI 生成的回答
        citations: 引用来源列表
    """
    try:
        r = await _get_redis()

        # 对问题生成向量
        embeddings = await embed_texts([question])
        question_embedding = embeddings[0]

        cache_key = _make_cache_key(question)
        entry = {
            "question": question,
            "answer": answer,
            "citations": citations,
            "embedding": question_embedding,
        }

        await r.setex(cache_key, CACHE_TTL_SECONDS, json.dumps(entry, ensure_ascii=False))
        logger.info(f"已缓存问答: '{question[:50]}...' (Key: {cache_key})")

    except Exception as e:
        # 缓存写入失败不应影响正常问答流程
        logger.warning("Redis 缓存写入失败，跳过：%s", describe_exception(e))


async def clear_cache() -> int:
    """
    清空所有语义缓存（管理功能）

    Returns:
        清除的条目数量
    """
    try:
        r = await _get_redis()
        keys = await r.keys(f"{CACHE_KEY_PREFIX}:*")
        if keys:
            await r.delete(*keys)
        logger.info(f"已清空 {len(keys)} 条语义缓存")
        return len(keys)
    except Exception as e:
        logger.error("清空缓存失败：%s", describe_exception(e))
        return 0
