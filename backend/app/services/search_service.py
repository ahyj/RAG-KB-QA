"""
混合检索服务：向量语义检索 + BM25 关键词检索 → RRF 融合

两种检索方式互补：
- 向量检索：找到"意思相近"的内容（如"年假"能匹配到"带薪休假"）
- BM25 关键词检索：找到"精确匹配"的内容（如搜索"工资"不会漏掉）
- RRF 融合：公平地合并两个排序列表，两边都排前面的结果优先
"""
import logging
from typing import List, Tuple
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
import jieba
import numpy as np
from app.services.embedding_service import embed_texts

logger = logging.getLogger(__name__)

# RRF 融合参数（k=60 是业界常用的标准值）
RRF_K = 60


async def hybrid_search(
    query: str,
    db: AsyncSession,
    vector_top_k: int = 20,
    bm25_top_k: int = 20,
    fusion_top_k: int = 10,
) -> List[dict]:
    """
    混合检索主入口：同时执行向量检索和关键词检索，用 RRF 融合结果

    Args:
        query: 用户原始提问
        db: 数据库会话
        vector_top_k: 向量检索返回数量
        bm25_top_k: 关键词检索返回数量
        fusion_top_k: 融合后最终返回数量

    Returns:
        [{chunk_id, content, document_id, filename, score}, ...]
    """
    # 并行执行两种检索
    vector_results = await _vector_search(query, db, vector_top_k)
    bm25_results = await _bm25_search(query, db, bm25_top_k)

    # RRF 融合
    fused_ids = _rrf_fusion(vector_results, bm25_results, fusion_top_k)

    # 根据融合后的 chunk_id 获取完整内容
    if not fused_ids:
        return []

    results = await _get_chunk_details(fused_ids, db)
    return results


async def _vector_search(
    query: str, db: AsyncSession, top_k: int = 20
) -> List[Tuple[int, float]]:
    """
    向量语义检索：将问题转为向量，用余弦相似度在 pgvector 中搜索

    pgvector 的 <=> 运算符返回余弦距离（越小越相似），
    我们转换为相似度分数（1 - 距离）

    Returns:
        [(chunk_id, similarity_score), ...] 按相似度降序
    """
    embeddings = await embed_texts([query])
    query_vector = embeddings[0]
    # pgvector 需要向量以字符串格式传入：[0.1, 0.2, ...]
    vector_str = "[" + ",".join(str(v) for v in query_vector) + "]"

    sql = text("""
        SELECT dc.id, 1 - (dc.embedding <=> :query_vector) AS similarity
        FROM document_chunks dc
        WHERE dc.embedding IS NOT NULL
        ORDER BY dc.embedding <=> :query_vector
        LIMIT :top_k
    """)
    result = await db.execute(
        sql, {"query_vector": vector_str, "top_k": top_k}
    )
    return [(row[0], row[1]) for row in result.fetchall()]


async def _bm25_search(
    query: str, db: AsyncSession, top_k: int = 20
) -> List[Tuple[int, float]]:
    """
    BM25 关键词检索：分词后统计词频，计算 BM25 相关性分数

    BM25 公式考虑三个因素：
    - TF（词频）：关键词在文档中出现几次
    - IDF（逆文档频率）：关键词是否稀有（越稀有越重要）
    - 文档长度归一化：长文档不会因为字多就天然占优

    Returns:
        [(chunk_id, bm25_score), ...] 按分数降序
    """
    # 中文分词，只保留 2 字以上的词
    query_terms = list(jieba.cut(query))
    query_terms = [t.strip() for t in query_terms if len(t.strip()) > 1]

    if not query_terms:
        return []

    # 获取所有已向量化的文档片段
    sql = text("""
        SELECT dc.id, dc.content
        FROM document_chunks dc
        WHERE dc.embedding IS NOT NULL
    """)
    result = await db.execute(sql)
    chunks = [(row[0], row[1]) for row in result.fetchall()]

    if not chunks:
        return []

    N = len(chunks)
    # 平均文档长度
    avgdl = sum(len(c) for _, c in chunks) / N
    # BM25 超参数
    k1, b = 1.5, 0.75

    # 计算每个查询词的文档频率（DF）
    dfs = {}
    for term in query_terms:
        df = sum(1 for _, content in chunks if term in content)
        dfs[term] = max(df, 1)  # 避免除零

    # 计算每个文档的 BM25 分数
    scores = []
    for chunk_id, content in chunks:
        score = 0.0
        dl = len(content)
        for term in query_terms:
            if term in content:
                tf = content.count(term)
                df = dfs[term]
                # IDF 分量
                idf = np.log((N - df + 0.5) / (df + 0.5) + 1)
                # TF 分量（带长度归一化）
                numerator = tf * (k1 + 1)
                denominator = tf + k1 * (1 - b + b * dl / avgdl)
                score += idf * numerator / denominator
        if score > 0:
            scores.append((chunk_id, score))

    scores.sort(key=lambda x: x[1], reverse=True)
    return scores[:top_k]


def _rrf_fusion(
    vector_results: List[Tuple[int, float]],
    bm25_results: List[Tuple[int, float]],
    top_k: int = 10,
    k: int = RRF_K,
) -> List[Tuple[int, float]]:
    """
    RRF（倒数排名融合）：合并两个排序列表

    原理：给每个结果按排名打分（1/(k+排名)），两个列表的分数相加
    - 两边都排前面的 → 总分最高（双赢）
    - 只有一边排前面的 → 总分中等（互补）
    - 两边都排后面的 → 总分最低（淘汰）

    这种方式比简单合并更公平，不偏向某一种检索方式
    """
    scores = {}
    for rank, (chunk_id, _) in enumerate(vector_results):
        scores[chunk_id] = scores.get(chunk_id, 0) + 1.0 / (k + rank + 1)
    for rank, (chunk_id, _) in enumerate(bm25_results):
        scores[chunk_id] = scores.get(chunk_id, 0) + 1.0 / (k + rank + 1)

    sorted_items = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    return sorted_items[:top_k]


async def _get_chunk_details(
    chunk_scores: List[Tuple[int, float]], db: AsyncSession
) -> List[dict]:
    """
    根据 chunk_id 列表获取完整内容（含文档文件名）

    Returns:
        [{chunk_id, content, document_id, filename, score}, ...]
    """
    chunk_ids = [cid for cid, _ in chunk_scores]
    score_map = {cid: score for cid, score in chunk_scores}

    sql = text("""
        SELECT dc.id, dc.content, dc.document_id, d.filename
        FROM document_chunks dc
        JOIN documents d ON dc.document_id = d.id
        WHERE dc.id = ANY(:chunk_ids)
    """)
    result = await db.execute(sql, {"chunk_ids": chunk_ids})
    rows = result.fetchall()

    # 保持 RRF 融合后的顺序
    results = []
    for row in rows:
        results.append({
            "chunk_id": row[0],
            "content": row[1],
            "document_id": row[2],
            "filename": row[3],
            "score": score_map.get(row[0], 0),
        })

    # 按 RRF 分数降序排列
    results.sort(key=lambda x: x["score"], reverse=True)
    return results
