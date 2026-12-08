#!/usr/bin/env python
"""
RAG 回答质量评测：逐题作答 -> RAGAS 打分 -> 生成报告

跑法（必须在 backend/ 目录下）
------------------------------
    python -m eval.run_ragas
    python -m eval.run_ragas --testset eval/data/testset.json
    python -m eval.run_ragas --reports-dir eval/reports

前置条件
--------
1. 样例文档已上传入库（status=completed）；
2. PostgreSQL、Redis 可用；
3. backend/.env 里 LLM_* 与 EMBEDDING_* 配置有效；
4. 评测集 testset.json 已经按格式整理好（每轮 10 组）。

作答方式为什么这么写（改动前务必看 PRD 8.5.5）
-----------------------------------------------
1. **不用 RAGPipeline.ask()**：它先查 Redis 语义缓存，命中就直接返回旧答案，
   而且 search_results 是空的，打分必然失真。这里改成
   `pipeline.search()` 自己检索 + 调生成函数。
2. **连续追问必须带历史**：真实对话走 app/api/conversations.py 里的
   `_generate_with_history(question, chunks, history)`。注意它会**丢掉 history
   的最后一条**（因为网页端把"当前问题"也存进历史了），所以这里也要把当前问题
   放在 history 末位，才能和网页端的行为完全一致。
3. **送给裁判的原文用完整片段**：取 `pipeline.search_results_detail` 里的
   `content`，不要用 citations.content_summary（那只有前 100 字）。

判定规则
--------
- 普通题：faithfulness >= 0.8 且 context_recall >= 0.8 算通过；
- no_answer 题：不计算 RAGAS 分数，回答里出现"未找到/依据不足"等词算通过；
- 题组内每一问都通过，题组才算通过；
- 某一问调用失败（超时/接口报错/分数缺失）记为"出错"，不算"不通过"，并继续跑后面的题。

退出码
------
0：达到 9/10；1：未达到；2：评测集格式有误（或前置条件不满足）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_TESTSET = EVAL_DIR / "data" / "testset.json"
DEFAULT_REPORTS_DIR = EVAL_DIR / "reports"

# ---------------------------------------------------------------------------
# 判定规则常量（改这里等于改验收口径，请先和用户确认）
# ---------------------------------------------------------------------------

# 单问通过线：忠实度与检索召回都要达到这个分数（PRD 第 6 节）
PASS_FAITHFULNESS = 0.8
PASS_CONTEXT_RECALL = 0.8

# 每轮目标：10 组里至少通过 9 组（写成比例，10 题时正好是 9）
TARGET_PASS_RATIO = 0.9

# no_answer 题的通过关键词：回答里出现任意一个，就算"明确说明依据不足"
NO_ANSWER_KEYWORDS = (
    "未找到",
    "没有找到",
    "没有相关",
    "无相关",
    "依据不足",
    "无法回答",
    "未提及",
    "没有提及",
    "无法确定",
    "信息不足",
)

# 允许的题型（PRD 8.5.4）
ALLOWED_TYPES = ("single_hop", "multi_hop", "follow_up", "no_answer")

# 打分时的并发与超时。本地向量服务承受不了太高的并发，保守一些。
SCORING_MAX_WORKERS = 4
SCORING_TIMEOUT = 180

# 打分失败（判定必需的分数缺失）时再试一次。
# 实测裁判模型偶发解析失败会把分数变成空值（基础套 g06、加强题 h03 都出现过），
# 重试一次基本都能拿到真实分数，避免整组被随机记成"出错"。
SCORING_ATTEMPTS = 2
SCORING_RETRY_MAX_WORKERS = 1

# follow_up 题组的问数范围
FOLLOW_UP_TURN_RANGE = (2, 3)

# 四个指标的名字（与 RAGAS 输出的列名一致）
METRIC_NAMES = (
    "faithfulness",
    "answer_relevancy",
    "context_precision",
    "context_recall",
)

# 判定"通过"必须拿到的两项分数
REQUIRED_SCORES = ("faithfulness", "context_recall")

# 报告中指标的中文名
METRIC_LABELS = {
    "faithfulness": "忠实度",
    "answer_relevancy": "相关性",
    "context_precision": "检索精度",
    "context_recall": "检索召回",
}

# RAGAS 指标对象内部的 name 和报告里用的名字不一定一致：
# 例如 LLMContextPrecisionWithReference 的 name 是
# "llm_context_precision_with_reference"，而报告里叫 context_precision。
# 不统一映射的话，报告会显示"检索精度：无数据"。
RAGAS_METRIC_ALIASES = {
    "faithfulness": "faithfulness",
    "answer_relevancy": "answer_relevancy",
    "llm_context_precision_with_reference": "context_precision",
    "context_precision": "context_precision",
    "context_recall": "context_recall",
}

# 报告里的时间格式（Windows 文件名不能带冒号，所以日期时间之间用 -）
TIMESTAMP_FORMAT = "%Y%m%d-%H%M"
HUMAN_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# 报告要提交到仓库，写入前要把这些东西抹掉：
# 接口地址（可能含内部网关域名）、疑似密钥、本机绝对路径
_URL_PATTERN = re.compile(r"https?://[^\s'\"）)]+")
_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_\-]{6,}|api[_-]?key\s*[=:]\s*\S+)", re.IGNORECASE
)


class TestsetFormatError(ValueError):
    """评测集格式不合法（错误信息会指出是哪一条、哪一问）"""

    # 名字以 Test 开头但不是测试类，告诉 pytest 不要尝试收集它
    __test__ = False


class ScoringError(RuntimeError):
    """重试后仍然没拿到判定必需的分数"""

    # 名字以 Test 开头但不是测试类
    __test__ = False


def sanitize_message(message: str, limit: int = 300) -> str:
    """
    把要写进报告的报错信息脱敏、截短。

    报告会提交到仓库，而接口报错里常带完整请求地址（可能是内部网关域名）、
    有时还会回显请求头。这里统一隐藏接口地址和疑似密钥，并把本机绝对路径
    换成占位符，避免把环境信息带进公开仓库。

    Args:
        message: 原始报错文本
        limit: 最长保留多少字符

    Returns:
        脱敏后的文本
    """
    cleaned = _SECRET_PATTERN.sub("***已隐藏***", message)
    cleaned = _URL_PATTERN.sub("<接口地址已隐藏>", cleaned)
    cleaned = cleaned.replace(str(REPO_ROOT), "<仓库>")
    cleaned = " ".join(cleaned.split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit] + "…"


def repo_relative(path: Path) -> str:
    """
    把路径转成相对仓库的写法，报告里不出现本机绝对路径。

    Args:
        path: 目标路径

    Returns:
        相对仓库的路径；不在仓库内时只保留文件名
    """
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT))
    except ValueError:
        return Path(path).name


# ---------------------------------------------------------------------------
# 纯函数：格式校验与判定（不联网、不连库，方便离线单元测试）
# ---------------------------------------------------------------------------


def _is_blank(value: Any) -> bool:
    """判断是否为空字符串（或不是字符串）"""
    return not isinstance(value, str) or not value.strip()


def _is_missing_number(value: Any) -> bool:
    """判断分数是否缺失（None 或 NaN）"""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return False


def missing_required_scores(scores: dict) -> list[str]:
    """
    找出判定"通过"所必需、但缺失的指标名。

    Args:
        scores: {指标名: 分数}

    Returns:
        缺失的指标名列表（空列表表示分数齐全）
    """
    return [
        name for name in REQUIRED_SCORES if _is_missing_number((scores or {}).get(name))
    ]


def score_with_retry(scorer, attempts: int = SCORING_ATTEMPTS) -> dict:
    """
    调用打分函数；如果判定必需的分数缺失，就再试一次。

    裁判模型偶发解析失败时，RAGAS 会把分数变成空值而不报错。实测重试一次
    基本都能拿到真实分数，所以这里用"分数是否齐全"作为重试依据，
    只有在重试后仍不齐全时才整体报错。

    Args:
        scorer: 打分函数，接收尝试次数（从 1 开始），返回 {指标名: 分数}
        attempts: 最多尝试几次

    Returns:
        分数齐全的结果

    Raises:
        ScoringError: 尝试完所有次数仍有必需分数缺失，或每次都抛异常
    """
    last_reason = "未执行"
    for attempt in range(1, attempts + 1):
        try:
            scores = scorer(attempt)
        except Exception as exc:
            last_reason = f"{type(exc).__name__}: {exc}"
            continue

        missing = missing_required_scores(scores)
        if not missing:
            return scores
        last_reason = f"缺少分数：{'、'.join(missing)}"

    raise ScoringError(f"已尝试 {attempts} 次仍失败（{last_reason}）")


def validate_testset(data: Any) -> list[dict]:
    """
    校验并规范化评测集。

    检查项：题型是否合法、turns 是否为空、字段是否齐全、
    follow_up 的问数、no_answer 的 reference_contexts 是否为空、id 是否重复。

    Args:
        data: 从 testset.json 读出来的数据结构

    Returns:
        规范化后的题组列表：[{id, type, turns: [{question, reference, reference_contexts}]}]

    Raises:
        TestsetFormatError: 格式不合法，错误信息指出具体位置
    """
    if not isinstance(data, list) or not data:
        raise TestsetFormatError("评测集必须是一个非空数组（每项是一个题组）")

    groups: list[dict] = []
    seen_ids: set[str] = set()

    for group_index, item in enumerate(data, 1):
        where = f"第 {group_index} 条"

        if not isinstance(item, dict):
            raise TestsetFormatError(f"{where}：必须是一个对象")

        group_id = item.get("id")
        if _is_blank(group_id):
            raise TestsetFormatError(f"{where}：缺少非空的 id")
        group_id = group_id.strip()
        if group_id in seen_ids:
            raise TestsetFormatError(f"{where}（{group_id}）：id 重复")
        seen_ids.add(group_id)
        where = f"第 {group_index} 条（{group_id}）"

        group_type = item.get("type")
        if group_type not in ALLOWED_TYPES:
            raise TestsetFormatError(
                f"{where}：type 不合法（现在是 {group_type!r}，"
                f"允许：{'、'.join(ALLOWED_TYPES)}）"
            )

        turns = item.get("turns")
        if not isinstance(turns, list) or not turns:
            raise TestsetFormatError(f"{where}：turns 不能为空")

        if group_type == "follow_up":
            low, high = FOLLOW_UP_TURN_RANGE
            if not low <= len(turns) <= high:
                raise TestsetFormatError(
                    f"{where}：follow_up 必须有 {low}–{high} 问，现在有 {len(turns)} 问"
                )
        elif len(turns) != 1:
            raise TestsetFormatError(
                f"{where}：{group_type} 只能有 1 问，现在有 {len(turns)} 问"
            )

        normalized_turns: list[dict] = []
        for turn_index, turn in enumerate(turns, 1):
            turn_where = f"{where} 第 {turn_index} 问"
            if not isinstance(turn, dict):
                raise TestsetFormatError(f"{turn_where}：必须是一个对象")

            question = turn.get("question")
            if _is_blank(question):
                raise TestsetFormatError(f"{turn_where}：缺少非空的 question")

            reference = turn.get("reference")
            if _is_blank(reference):
                raise TestsetFormatError(f"{turn_where}：缺少非空的 reference（标准答案）")

            contexts = turn.get("reference_contexts", [])
            if contexts is None:
                contexts = []
            if not isinstance(contexts, list) or any(not isinstance(c, str) for c in contexts):
                raise TestsetFormatError(f"{turn_where}：reference_contexts 必须是字符串数组")
            contexts = [c.strip() for c in contexts if c.strip()]

            if group_type == "no_answer":
                if contexts:
                    raise TestsetFormatError(
                        f"{turn_where}：no_answer 题的 reference_contexts 必须是空数组"
                    )
            elif not contexts:
                raise TestsetFormatError(
                    f"{turn_where}：{group_type} 题至少要有 1 条 reference_contexts"
                    "（标准答案依据的原文）"
                )

            normalized_turns.append(
                {
                    "question": question.strip(),
                    "reference": reference.strip(),
                    "reference_contexts": contexts,
                }
            )

        groups.append({"id": group_id, "type": group_type, "turns": normalized_turns})

    return groups


def has_no_answer_statement(answer: str) -> bool:
    """
    判断回答里是否明确说明"依据不足"。

    Args:
        answer: 模型回答

    Returns:
        True 表示命中 NO_ANSWER_KEYWORDS 里的任意一个词
    """
    if not isinstance(answer, str):
        return False
    return any(keyword in answer for keyword in NO_ANSWER_KEYWORDS)


def judge_turn(
    group_type: str,
    answer: str = "",
    scores: dict | None = None,
    error: str | None = None,
) -> dict:
    """
    判定单问结果。

    Args:
        group_type: 题型（single_hop / multi_hop / follow_up / no_answer）
        answer: 模型回答（no_answer 题用关键词判断）
        scores: RAGAS 四项分数（普通题用）
        error: 出错原因（调用失败时传，优先级最高）

    Returns:
        {"status": "pass"|"fail"|"error", "reason": 说明, "scores": {...}}
    """
    if error:
        return {"status": "error", "reason": error, "scores": dict(scores or {})}

    if group_type == "no_answer":
        if has_no_answer_statement(answer):
            return {"status": "pass", "reason": "回答中明确表示依据不足", "scores": {}}
        return {
            "status": "fail",
            "reason": "回答没有明确表示依据不足（no_answer 题要求说明找不到依据）",
            "scores": {},
        }

    scores = dict(scores or {})
    missing = [name for name in REQUIRED_SCORES if _is_missing_number(scores.get(name))]
    if missing:
        return {
            "status": "error",
            "reason": f"打分失败，缺少分数：{'、'.join(missing)}",
            "scores": scores,
        }

    faithful = float(scores["faithfulness"])
    recall = float(scores["context_recall"])
    passed = faithful >= PASS_FAITHFULNESS and recall >= PASS_CONTEXT_RECALL
    reason = (
        f"忠实度 {faithful:.2f}（需 ≥ {PASS_FAITHFULNESS}）、"
        f"检索召回 {recall:.2f}（需 ≥ {PASS_CONTEXT_RECALL}）"
    )
    return {"status": "pass" if passed else "fail", "reason": reason, "scores": scores}


def judge_group(turn_results: list[dict]) -> str:
    """
    判定整个题组：每一问都通过才算通过；有任何一出错记为"出错"。

    Args:
        turn_results: judge_turn() 的结果列表

    Returns:
        "pass" / "fail" / "error"
    """
    if not turn_results:
        return "error"
    if any(result.get("status") == "error" for result in turn_results):
        return "error"
    if all(result.get("status") == "pass" for result in turn_results):
        return "pass"
    return "fail"


def target_text(total: int) -> str:
    """
    生成"目标 X/Y"的文案，避免在多处硬编码 9/10。

    Args:
        total: 题组总数

    Returns:
        例如 "9/10"
    """
    return f"{math.ceil(total * TARGET_PASS_RATIO)}/{total}"


def meets_target(passed: int, total: int) -> bool:
    """
    判断是否达到"每轮至少 9/10"的目标。

    注意：出错的题组也计入分母（按"未通过"处理），
    因为一次评测如果大量出错，就不能算达标。报告里会单独列出出错组数。

    Args:
        passed: 通过的题组数
        total: 题组总数

    Returns:
        True 表示达到目标
    """
    if total <= 0:
        return False
    return passed * 10 >= total * 9


def normalize_scores(raw: dict) -> dict:
    """
    把 RAGAS 返回的分数整理成报告统一使用的四项指标名。

    RAGAS 各指标对象自带的 name 不都等于报告里的名字（见 RAGAS_METRIC_ALIASES），
    这里按别名表映射；缺失或 NaN 一律记为 None（不参与平均，也不当作 0 分）。

    Args:
        raw: {RAGAS 内部指标名: 分数}

    Returns:
        {faithfulness, answer_relevancy, context_precision, context_recall: 分数或 None}
    """
    scores: dict[str, float | None] = {name: None for name in METRIC_NAMES}
    for ragas_name, value in raw.items():
        canonical = RAGAS_METRIC_ALIASES.get(ragas_name)
        if canonical is None:
            continue
        scores[canonical] = None if _is_missing_number(value) else float(value)
    return scores


def average_scores(turn_records: list[dict]) -> dict[str, float | None]:
    """
    计算四项指标的平均分（出错或缺失的分数不参与平均）。

    Args:
        turn_records: 所有问的记录（含 scores 字段）

    Returns:
        {指标名: 平均分 或 None}
    """
    result: dict[str, float | None] = {}
    for name in METRIC_NAMES:
        values = [
            float(record["scores"][name])
            for record in turn_records
            if isinstance(record.get("scores"), dict)
            and not _is_missing_number(record["scores"].get(name))
        ]
        result[name] = round(sum(values) / len(values), 4) if values else None
    return result


# ---------------------------------------------------------------------------
# 作答与打分（需要数据库 / 模型，只在真正跑评测时执行）
# ---------------------------------------------------------------------------


async def answer_one(db, question: str, history_messages: list) -> dict:
    """
    用与网页端完全一致的方式回答一个问题。

    Args:
        db: 数据库会话
        question: 当前问题
        history_messages: 该题组之前各轮的消息（role/content 对象），第一问传空列表

    Returns:
        {"answer": 回答, "citations": 引用, "contexts": 完整原文片段, "filenames": 文件名}
    """
    from types import SimpleNamespace

    from app.api.conversations import _generate_with_history
    from app.models.conversation import MessageRole
    from app.services.rag_pipeline import RAGPipeline

    pipeline = RAGPipeline(db)
    chunks = await pipeline.search(question)

    # 网页端先把"当前问题"存进会话，再把包含它的历史传给生成函数；
    # 生成函数会丢掉最后一条，所以这里也要把当前问题放在末位。
    history = list(history_messages) + [
        SimpleNamespace(role=MessageRole.USER, content=question)
    ]

    answer, citations = await _generate_with_history(
        question=question,
        chunks=chunks,
        history=history,
    )

    # 送给裁判的原文用完整片段（citations 里的 content_summary 只有前 100 字）
    contexts = [item["content"] for item in pipeline.search_results_detail]
    filenames = list(dict.fromkeys(
        citation.get("filename", "") for citation in citations
    ))
    return {
        "answer": answer,
        "citations": citations,
        "contexts": contexts,
        "filenames": filenames,
    }


def score_one(
    llm,
    embeddings,
    question: str,
    answer: str,
    contexts: list[str],
    reference: str,
    reference_contexts: list[str],
) -> dict:
    """
    用 RAGAS 给一问打分（四项指标）。

    Args:
        llm: 裁判 LLM
        embeddings: 向量模型
        question: 问题
        answer: 模型回答
        contexts: 系统检索到的原文片段（完整内容）
        reference: 标准答案
        reference_contexts: 标准答案依据的原文

    Returns:
        {指标名: 分数 或 None}
    """
    from ragas import EvaluationDataset, evaluate
    from ragas.dataset_schema import SingleTurnSample
    from ragas.metrics import (
        Faithfulness,
        LLMContextPrecisionWithReference,
        LLMContextRecall,
        ResponseRelevancy,
    )
    from ragas.run_config import RunConfig

    metrics = [
        Faithfulness(),
        ResponseRelevancy(),
        LLMContextPrecisionWithReference(),
        LLMContextRecall(),
    ]
    sample = SingleTurnSample(
        user_input=question,
        response=answer,
        retrieved_contexts=contexts,
        reference=reference,
        reference_contexts=reference_contexts,
    )

    def _score_once(attempt: int) -> dict:
        """执行一次打分；第二次尝试让异常直接抛出，便于拿到真实原因"""
        result = evaluate(
            EvaluationDataset(samples=[sample]),
            metrics=metrics,
            llm=llm,
            embeddings=embeddings,
            raise_exceptions=attempt > 1,
            show_progress=False,
            run_config=RunConfig(
                timeout=SCORING_TIMEOUT,
                # 重试时把并发降到 1，减少本地服务/裁判模型抖动的影响
                max_workers=(
                    SCORING_MAX_WORKERS if attempt == 1 else SCORING_RETRY_MAX_WORKERS
                ),
            ),
        )
        frame = result.to_pandas()
        # RAGAS 各指标的 name 不都等于报告里的名字，统一走别名映射
        raw_scores = {
            metric.name: (
                frame[metric.name].iloc[0] if metric.name in frame.columns else None
            )
            for metric in metrics
        }
        return normalize_scores(raw_scores)

    return score_with_retry(_score_once)


# ---------------------------------------------------------------------------
# 报告输出
# ---------------------------------------------------------------------------


def render_markdown(report: dict) -> str:
    """
    把评测结果渲染成 Markdown 报告。

    Args:
        report: 报告数据结构（同时也是 .json 的内容）

    Returns:
        Markdown 文本
    """
    lines: list[str] = []
    lines.append("# RAG 评测报告")
    lines.append("")

    status = "已达到" if report["meets_target"] else "未达到"
    lines.append(f"- 时间：{report['generated_at']}")
    lines.append(f"- 评测集：{report['testset']}")
    lines.append(f"- 裁判模型：{report['models']['judge_model']}")
    lines.append(f"- 向量模型：{report['models']['embedding_model']}")
    lines.append(
        f"- 通过：{report['passed_groups']}/{report['total_groups']} 组"
        f"（目标 {report['target']}，{status}）"
    )
    lines.append(
        f"- 不通过：{report['failed_groups']} 组；出错：{report['error_groups']} 组"
        "（出错的题组按“未通过”计入分母）"
    )
    lines.append("")
    lines.append("> 分数只用于辅助判断；最终是否通过以人工核对「引用的原文是否支持回答」为准。")
    lines.append("")

    lines.append("## 四项指标平均分")
    lines.append("")
    for name in METRIC_NAMES:
        value = report["averages"].get(name)
        label = METRIC_LABELS.get(name, name)
        shown = "无数据" if value is None else f"{value:.4f}"
        lines.append(f"- {label}（{name}）：{shown}")
    lines.append("")

    error_groups = [g for g in report["groups"] if g["status"] == "error"]
    if error_groups:
        lines.append("## 出错的题组")
        lines.append("")
        for group in error_groups:
            lines.append(f"- {group['id']}（{group['type']}）：有疑问调用失败，详见下方各组说明")
        lines.append("")

    status_text = {"pass": "✅ 通过", "fail": "❌ 不通过", "error": "⚠️ 出错"}

    for group in report["groups"]:
        lines.append(
            f"## {group['id']}（{group['type']}）{status_text.get(group['status'], group['status'])}"
        )
        lines.append("")
        for turn_index, turn in enumerate(group["turns"], 1):
            lines.append(f"### 第 {turn_index} 问：{turn['question']}")
            lines.append("")
            lines.append(f"- 回答：{turn['answer'] or '（无）'}")
            files = "、".join(turn["filenames"]) if turn["filenames"] else "（无引用）"
            lines.append(f"- 引用文件：{files}")
            if group["type"] == "no_answer":
                lines.append("- 分数：no_answer 题不计算 RAGAS 分数，改用关键词判断")
            else:
                score_text = "、".join(
                    f"{METRIC_LABELS.get(name, name)} "
                    + ("无" if turn["scores"].get(name) is None else f"{turn['scores'][name]:.4f}")
                    for name in METRIC_NAMES
                )
                lines.append(f"- 分数：{score_text}")
            turn_status = status_text.get(turn["status"], turn["status"])
            lines.append(f"- 判定：{turn_status}（{turn['reason']}）")
            lines.append("")

    return "\n".join(lines) + "\n"


def write_report(report: dict, reports_dir: Path) -> tuple[Path, Path]:
    """
    把报告写入 .json 和 .md 两个文件。

    Args:
        report: 报告数据
        reports_dir: 报告目录

    Returns:
        (json 路径, md 路径)
    """
    reports_dir.mkdir(parents=True, exist_ok=True)
    # 同一分钟内跑两次时加序号，避免静默覆盖上一份报告
    stamp = report["stamp"]
    counter = 2
    while (reports_dir / f"{stamp}.json").exists() or (reports_dir / f"{stamp}.md").exists():
        stamp = f"{report['stamp']}-{counter}"
        counter += 1
    json_path = reports_dir / f"{stamp}.json"
    md_path = reports_dir / f"{stamp}.md"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="逐题作答并用 RAGAS 打分，输出 Markdown + JSON 报告"
    )
    parser.add_argument(
        "--testset",
        type=Path,
        default=DEFAULT_TESTSET,
        help=f"评测集文件（默认 {DEFAULT_TESTSET}）",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        default=DEFAULT_REPORTS_DIR,
        help=f"报告输出目录（默认 {DEFAULT_REPORTS_DIR}）",
    )
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    """
    主流程：读评测集 -> 逐题作答打分 -> 写报告

    Returns:
        进程退出码（0 达标 / 1 未达标 / 2 格式或前置条件有问题）
    """
    from app.core.database import async_session_factory, engine
    from app.core.errors import describe_exception
    from app.models.conversation import MessageRole
    from eval.judge import build_embeddings, build_llm, describe_models

    # 构造"历史消息"对象用（网页端历史是数据库消息对象，这里用同样结构的轻量对象）
    from types import SimpleNamespace

    try:
        testset_path: Path = args.testset
        if not testset_path.is_file():
            print(f"评测集不存在：{testset_path}")
            print("请先按 PRD 8.5.4 的格式整理 testset.json（每轮 10 组）。")
            return 2

        try:
            # utf-8-sig 兼容 Windows 记事本保存时可能带上的 BOM
            raw_text = testset_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            print(
                f"评测集编码不是 UTF-8：{testset_path}"
                "（请用 UTF-8 重新保存，Windows 记事本可在“另存为”里选择编码）"
            )
            return 2
        except OSError as exc:
            print(f"评测集读取失败：{testset_path}（{type(exc).__name__}: {exc}）")
            return 2

        try:
            groups = validate_testset(json.loads(raw_text))
        except json.JSONDecodeError as exc:
            print(f"评测集不是合法的 JSON：{exc}")
            return 2
        except TestsetFormatError as exc:
            print(f"评测集格式有误：{exc}")
            return 2

        print(f"评测集：{testset_path}（{len(groups)} 组）")
        try:
            llm = build_llm()
            embeddings = build_embeddings()
        except Exception as exc:
            print(f"无法构造评测模型：{describe_exception(exc)}")
            return 2

        group_reports: list[dict] = []

        async with async_session_factory() as db:
            for group in groups:
                print(f"\n[{group['id']}] {group['type']}")
                history: list = []
                turn_records: list[dict] = []

                for turn_index, turn in enumerate(group["turns"], 1):
                    question = turn["question"]
                    print(f"  第 {turn_index} 问：{question}")

                    record: dict = {
                        "question": question,
                        "reference": turn["reference"],
                        "reference_contexts": turn["reference_contexts"],
                        "answer": "",
                        "filenames": [],
                        "scores": {},
                    }

                    try:
                        answered = await answer_one(db, question, history)
                    except Exception as exc:
                        # 报告会公开，报错里的接口地址/疑似密钥/本机路径要先脱敏
                        reason = sanitize_message(describe_exception(exc))
                        record.update(judge_turn(group["type"], error=reason))
                        print(f"    出错：{reason}")
                        # 网页端是"先存问题再生成"，生成失败时问题仍留在历史里，
                        # 所以这里也把这条问题补进历史，保持下一问的上下文一致
                        history = history + [
                            SimpleNamespace(role=MessageRole.USER, content=question)
                        ]
                        turn_records.append(record)
                        continue

                    record.update(
                        {
                            "answer": answered["answer"],
                            "filenames": answered["filenames"],
                        }
                    )

                    # 历史按顺序累积，供同题组的下一问使用（不写数据库）
                    history = history + [
                        SimpleNamespace(role=MessageRole.USER, content=question),
                        SimpleNamespace(
                            role=MessageRole.ASSISTANT, content=answered["answer"]
                        ),
                    ]

                    if group["type"] == "no_answer":
                        record.update(judge_turn(group["type"], answer=answered["answer"]))
                    elif not answered["contexts"]:
                        # 一条原文都没检索到：这是系统没找到依据，属于"不通过"，
                        # 不能送进 RAGAS 后拿到 NaN 再被误记成"出错"
                        record["scores"] = {name: None for name in METRIC_NAMES}
                        record.update(
                            {
                                "status": "fail",
                                "reason": "系统没有检索到任何原文（检索召回为 0）",
                            }
                        )
                    else:
                        try:
                            # 直接调用（不放到子线程）：RAGAS 的 Executor 已用
                            # nest_asyncio 处理"事件循环已在运行"的情况；
                            # 放子线程会让模型客户端绑定到另一个事件循环而报错。
                            scores = score_one(
                                llm,
                                embeddings,
                                question,
                                answered["answer"],
                                answered["contexts"],
                                turn["reference"],
                                turn["reference_contexts"],
                            )
                            record["scores"] = scores
                            record.update(
                                judge_turn(group["type"], answer=answered["answer"], scores=scores)
                            )
                        except Exception as exc:
                            reason = f"打分失败：{sanitize_message(describe_exception(exc))}"
                            record.update(judge_turn(group["type"], error=reason))
                            print(f"    {reason}")

                    print(f"    判定：{record['status']}（{record['reason']}）")
                    turn_records.append(record)

                group_reports.append(
                    {
                        "id": group["id"],
                        "type": group["type"],
                        "status": judge_group(turn_records),
                        "turns": turn_records,
                    }
                )
                # 整轮评测可能跑几十分钟，每跑完一组回滚一次，
                # 避免长时间占着事务（idle in transaction）
                await db.rollback()

        passed = sum(1 for group in group_reports if group["status"] == "pass")
        total = len(group_reports)
        now = datetime.now()

        all_turns = [turn for group in group_reports for turn in group["turns"]]
        report = {
            "stamp": now.strftime(TIMESTAMP_FORMAT),
            "generated_at": now.strftime(HUMAN_TIME_FORMAT),
            "testset": repo_relative(testset_path),
            "models": describe_models(),
            "total_groups": total,
            "passed_groups": passed,
            "error_groups": sum(1 for group in group_reports if group["status"] == "error"),
            "failed_groups": sum(1 for group in group_reports if group["status"] == "fail"),
            "target": target_text(total),
            "meets_target": meets_target(passed, total),
            "averages": average_scores(all_turns),
            "groups": group_reports,
        }

        json_path, md_path = write_report(report, args.reports_dir)

        print("\n" + "-" * 78)
        print(
            f"通过 {passed}/{total} 组，目标 {report['target']}："
            f"{'已达到' if report['meets_target'] else '未达到'}"
        )
        print(f"报告：{md_path}")
        print(f"数据：{json_path}")
        return 0 if report["meets_target"] else 1

    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """命令行入口"""
    # Windows 默认的 ProactorEventLoop 和 asyncpg 不兼容（见 HANDOFF 坑3），
    # 评测脚本统一改用 SelectorEventLoop
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
