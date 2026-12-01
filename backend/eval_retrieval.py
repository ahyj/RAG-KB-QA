#!/usr/bin/env python
"""
最小检索评测脚本（任务 B）

用途
----
用固定的 5–10 条样例，一条命令核对检索链路的两件事：
1. 是否命中：期望的文档/关键词是否出现在 rerank 后的检索结果里；
2. 引用是否正确：引用来源里是否包含期望的文件名。

不输出 Hit@K、支持率、p95 之类的额外指标，也不改任何业务逻辑。

跑法（前置条件见下）
--------------------
    cd backend
    python eval_retrieval.py

前置条件
--------
1. PostgreSQL（pgvector）与 Redis 已启动，backend/.env 配置有效：
       cd .. && docker.exe compose -f docker/docker-compose.yml up -d
2. backend 依赖已安装（pydantic_settings、redis、jieba、asyncpg 等）。
3. 样例涉及的文档已入库（status=completed）。默认使用仓库自带的
   docs/sample-documents 文档名；如果这些文档还没上传过，脚本会**跳过**
   它们，并在“跳过”行写明原因，不伪造结果。
4. 需要调用 DeepSeek（查询重写）和百炼（embedding / rerank），
   因此需要外网和有效的 API Key。

退出码：全部样例命中且引用正确为 0，否则为 1。
"""
from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

# 允许在 backend/ 目录下直接 python eval_retrieval.py
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session_factory, engine  # noqa: E402
from app.models.document import Document, DocumentStatus  # noqa: E402
from app.services.rag_pipeline import RAGPipeline  # noqa: E402


# ---------------------------------------------------------------------------
# 固定样例集（顺序固定，结果逐条输出）
#
# expect_filename   : 期望出现在引用来源里的文件名
# expect_any_keyword: 期望出现在 rerank 后检索片段里的关键词（任一命中即可）
# 无法判断命中时（例如知识库里没有这份文档），脚本输出「跳过」而不是「未命中」。
# ---------------------------------------------------------------------------
@dataclass
class EvalCase:
    question: str
    expect_filename: str
    expect_any_keyword: List[str] = field(default_factory=list)


CASES: List[EvalCase] = [
    EvalCase("员工每年有多少天带薪年假？", "员工手册.txt", ["年假", "带薪"]),
    EvalCase("费用报销需要提交哪些材料？", "费用报销管理办法.txt", ["报销", "发票", "材料"]),
    EvalCase("信息安全管理制度对密码有什么要求？", "信息安全管理制度.txt", ["密码", "口令"]),
    EvalCase("项目立项需要经过哪些审批流程？", "项目管理制度.md", ["立项", "审批"]),
    EvalCase("2026 年度培训计划包含哪些课程？", "2026年度培训计划报告.pdf", ["培训", "课程"]),
    EvalCase("智能客服系统 V3 的核心功能是什么？", "智能客服系统V3_产品需求文档.docx", ["客服", "功能"]),
    EvalCase("产品目录里某类产品的定价规则是什么？", "产品目录与价格表.xlsx", ["价格", "定价"]),
    EvalCase("公司对出差住宿标准是怎么规定的？", "员工手册.txt", ["差旅", "住宿", "出差"]),
]


def _snippet(text: str, limit: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


def judge(case: EvalCase, reranked: List[dict]) -> tuple[str, str, str]:
    """返回 (命中结论, 引用结论, 证据说明)"""
    if not reranked:
        return "未命中", "引用不正确", "检索结果为空"

    # 命中：关键词出现在 rerank 后的片段里
    joined = "\n".join(r.get("content", "") for r in reranked)
    hit_kw = next((kw for kw in case.expect_any_keyword if kw in joined), None)
    hit = "命中" if hit_kw else "未命中"

    # 引用：引用来源里是否含期望文件名
    filenames = [r.get("filename", "") for r in reranked]
    cite_ok = case.expect_filename in filenames
    cite = "引用正确" if cite_ok else "引用不正确"

    parts = [
        f"检索片段 {len(reranked)} 条",
        f"命中关键词={hit_kw or '无'}",
        f"引用文件={_snippet(' / '.join(dict.fromkeys(filenames)))}",
    ]
    if not cite_ok:
        parts.append(f"缺少 {case.expect_filename}")
    return hit, cite, "；".join(parts)


async def _completed_filenames(db) -> set[str]:
    rows = await db.execute(
        select(Document.filename).where(Document.status == DocumentStatus.COMPLETED)
    )
    return {r[0] for r in rows}


async def main() -> int:
    print("RAG 检索评测（固定样例，逐条输出命中与引用）")
    print("-" * 78)

    failures = 0
    async with async_session_factory() as db:
        try:
            ready = await _completed_filenames(db)
        except Exception as exc:
            print(f"无法连接数据库或查询失败：{type(exc).__name__}: {exc}")
            print("请先启动 PostgreSQL 与 Redis（见文件头部前置条件）后重跑。")
            return 1
        if not ready:
            print("知识库中没有任何 completed 状态的文档，无法评测。")
            print("请先上传 docs/sample-documents 下的文档后重跑。")
            return 1

        for idx, case in enumerate(CASES, 1):
            if case.expect_filename not in ready:
                print(
                    f"[{idx}] {case.question}\n"
                    f"    跳过：知识库中没有「{case.expect_filename}」（未入库或未处理完成）"
                )
                continue

            pipeline = RAGPipeline(db)
            try:
                reranked = await pipeline.search(case.question)
                hit, cite, evidence = judge(case, reranked)
            except Exception as exc:  # 外部服务不可用等，按未完成处理
                print(
                    f"[{idx}] {case.question}\n"
                    f"    执行失败：{type(exc).__name__}: {exc}"
                )
                failures += 1
                continue

            ok = hit == "命中" and cite == "引用正确"
            failures += 0 if ok else 1
            print(f"[{idx}] {case.question}")
            print(f"    {hit} / {cite}")
            print(f"    依据：{evidence}")

    print("-" * 78)
    print(f"样例共 {len(CASES)} 条，未通过 {failures} 条。")
    return 0 if failures == 0 else 1


async def _run() -> int:
    try:
        return await main()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(_run()))
