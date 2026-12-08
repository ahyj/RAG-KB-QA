#!/usr/bin/env python
"""
用 RAGAS 从样例文档自动生成「候选题」

这个脚本只负责出题，不打分、不写入知识库。生成的候选题需要人工挑选、
补充成正式评测集 testset.json 之后，再用 run_ragas.py 打分。

跑法（必须在 backend/ 目录下）
------------------------------
    python -m eval.generate_testset                 # 默认生成 30 题
    python -m eval.generate_testset --size 10       # 生成 10 题
    python -m eval.generate_testset --force         # 覆盖已有的 candidates.json
    python -m eval.generate_testset --docs-dir "E:/.../docs/sample-documents"

前置条件
--------
1. backend/.env 里 LLM_* 与 EMBEDDING_* 配置有效（本地部署或线上服务都行）；
2. 需要外网/本地模型可用，出题要调用模型，会产生调用费用；
3. 样例文档放在 docs/sample-documents（或用 --docs-dir 指定）。

文档解析复用系统自己的 document_parser.py，保证"出题看到的文字"和
"入库时看到的文字"完全一致。

注意：xlsx 和 generate_docs.py 会被自动跳过并打印原因（系统本来也不支持这两种）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

# 允许在 backend/ 目录下用 `python -m eval.generate_testset` 运行
BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_DOCS_DIR = REPO_ROOT / "docs" / "sample-documents"
DEFAULT_OUTPUT = EVAL_DIR / "data" / "candidates.json"

# 默认生成多少道候选题（PRD 8.5.3 要求 30 题，可用 --size 调整）
DEFAULT_TEST_SIZE = 30

# 判断"这段文字是不是中文"：中文字符占比
CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")
CHINESE_RATIO_THRESHOLD = 0.10

# RAGAS 给多段题的原文加的标记，例如 "<1-hop>"、"<2-hop>"
HOP_MARKER = re.compile(r"<\d+-hop>")

# 出题时并发数。本地部署的模型承受不了太高并发，保守一点。
GENERATION_MAX_WORKERS = 4
GENERATION_TIMEOUT = 300

# 默认参与出题的题型（与 RAGAS 的 default_query_distribution 一致）
CANDIDATE_SYNTHESIZERS = (
    "SingleHopSpecificQuerySynthesizer",   # 单段查找 -> single_hop
    "MultiHopAbstractQuerySynthesizer",    # 跨段归纳（抽象） -> multi_hop
    "MultiHopSpecificQuerySynthesizer",    # 跨段归纳（具体） -> multi_hop
)

# RAGAS 的切分器用「按空格切出来的词数」判断文档长短：少于 500 就整篇不切。
# 中文文档几乎没有空格（样例文档只有 50–258 个空格分词），会被一律判成"太短"，
# 于是切不出段落 -> 抽不到实体/主题 -> 最后一道题都生成不出来。
# 这里把阈值调小，让中文文档按自己的标题正常切成段落。
CHUNK_MIN_TOKENS = 1
CHUNK_MAX_TOKENS = 10000


def collect_documents(docs_dir: Path) -> list[tuple[str, str]]:
    """
    遍历目录，用系统自己的解析器把每个文档转成纯文本。

    不支持的文件（如 xlsx、.py）会跳过并打印原因，不伪造内容。

    Args:
        docs_dir: 文档目录

    Returns:
        [(文件名, 纯文本), ...]，按文件名排序
    """
    from app.core.errors import describe_exception
    from app.services.document_parser import get_file_type, parse_document

    if not docs_dir.is_dir():
        raise FileNotFoundError(f"文档目录不存在：{docs_dir}")

    documents: list[tuple[str, str]] = []
    for path in sorted(docs_dir.iterdir()):
        if not path.is_file():
            continue

        file_type = get_file_type(path.name)
        if file_type is None:
            print(f"跳过 {path.name}：系统不支持这种文件类型（页面解析器没有对应实现）")
            continue

        try:
            text = parse_document(str(path), file_type)
        except Exception as exc:  # 单个文件解析失败不影响其他文件
            print(f"跳过 {path.name}：解析失败（{describe_exception(exc)}）")
            continue

        if not text.strip():
            print(f"跳过 {path.name}：没有提取到文字内容")
            continue

        documents.append((path.name, text))
        print(f"已读取 {path.name}：{len(text)} 字符")

    return documents


def is_chinese(text: str) -> bool:
    """
    粗略判断一段文字是不是中文（中文字符占比达到阈值即算）

    Args:
        text: 待判断的文字

    Returns:
        True 表示基本是中文
    """
    if not text.strip():
        return False
    ratio = len(CJK_PATTERN.findall(text)) / len(text)
    return ratio >= CHINESE_RATIO_THRESHOLD


def map_query_type(synthesizer_name: str) -> str:
    """
    把 RAGAS 的合成器名字映射成评测集里的题型。

    对应关系（PRD 8.5.3）：
        single_hop_specifc_query_synthesizer  -> single_hop  （单段查找）
        multi_hop_abstract_query_synthesizer  -> multi_hop   （跨段归纳）
        multi_hop_specific_query_synthesizer  -> multi_hop   （跨段归纳）

    注意：RAGAS 的名字里是下划线（multi_hop_...），不是 multihop，
    所以这里按 "multi" 判断，避免多段题被误标成单段题。

    Args:
        synthesizer_name: RAGAS 生成的 synthesizer_name 字段

    Returns:
        "single_hop" 或 "multi_hop"
    """
    return "multi_hop" if "multi" in (synthesizer_name or "").lower() else "single_hop"


def _squash(text: str) -> str:
    """
    去掉所有空白字符，只保留文字内容。

    用于"原文是否出自某个文件"的匹配：文档解析出来常带表格对齐空格、
    换行和页眉页脚，直接比较会大量误判成"未匹配"。

    Args:
        text: 原始文字

    Returns:
        去掉空白后的文字
    """
    return "".join(text.split())


def find_source_files(contexts: list[str], documents: list[tuple[str, str]]) -> list[str]:
    """
    根据"答案依据的原文"反查它来自哪个文件。

    做法：去掉空白后，用原文开头的一小段去文件全文里查找；
    先用长片段（60 字），不中再逐步用更短的片段，兼顾准确与宽松。
    找不到就写"未匹配"，不猜、不编。

    注意：多段题（multi_hop）的原文前面会带 RAGAS 自己的标记
    （形如 `<1-hop>`、`<2-hop>`），而且可能多段拼接，
    所以要先按标记拆开、逐段匹配，否则会全部误判成"未匹配"。

    Args:
        contexts: 该题的 reference_contexts
        documents: [(文件名, 全文), ...]

    Returns:
        来源文件名列表（去重、保持顺序）
    """
    squashed_docs = {name: _squash(text) for name, text in documents}
    found: list[str] = []
    for context in contexts:
        for segment in HOP_MARKER.split(context):
            squashed = _squash(segment)
            for length in (60, 40, 20):
                needle = squashed[:length]
                if len(needle) < 8:
                    continue
                matched = next(
                    (name for name, text in squashed_docs.items() if needle in text),
                    None,
                )
                if matched:
                    if matched not in found:
                        found.append(matched)
                    break
    return found or ["未匹配"]


def build_candidates(samples, documents: list[tuple[str, str]]) -> list[dict]:
    """
    把 RAGAS 生成的样本转换成 candidates.json 的记录格式。

    Args:
        samples: Testset 里的样本（TestsetSample）
        documents: 用于反查来源文件的原文

    Returns:
        PRD 8.5.3 规定的候选题目列表
    """
    candidates: list[dict] = []
    for index, sample in enumerate(samples, 1):
        turn = sample.eval_sample
        contexts = list(getattr(turn, "reference_contexts", None) or [])
        candidates.append(
            {
                "id": f"c{index:03d}",
                "type": map_query_type(getattr(sample, "synthesizer_name", "") or ""),
                "question": (getattr(turn, "user_input", "") or "").strip(),
                "reference": (getattr(turn, "reference", "") or "").strip(),
                "reference_contexts": contexts,
                "source_files": find_source_files(contexts, documents),
            }
        )
    return candidates


async def adapt_prompts_to_chinese(query_distribution, llm) -> list[str]:
    """
    让 RAGAS 用中文提示词出题。

    RAGAS 默认用英文提示词，直接生成会得到英文题目。它的 PromptMixin 提供了
    adapt_prompts(language, llm) 方法，会调用 LLM 把提示词翻译成目标语言，
    这里对每个出题器都适配一遍。

    Args:
        query_distribution: default_query_distribution() 的结果
        llm: 裁判 LLM

    Returns:
        适配结果说明（写进控制台输出，失败也会如实记录）
    """
    notes: list[str] = []
    for synthesizer, _weight in query_distribution:
        label = type(synthesizer).__name__
        try:
            adapted = await synthesizer.adapt_prompts("chinese", llm)
            synthesizer.set_prompts(**adapted)
            notes.append(f"{label}：提示词已适配中文")
        except Exception as exc:  # 适配失败不算致命错误，但要如实说明
            from app.core.errors import describe_exception

            notes.append(
                f"{label}：中文适配失败（{describe_exception(exc)}），该题型的题目可能是英文"
            )
    return notes


def _chinese_note(candidates: list[dict]) -> str:
    """统计生成结果的语言情况，供报告/控制台说明"""
    if not candidates:
        return "没有生成任何题目"
    chinese = sum(1 for c in candidates if is_chinese(c["question"]))
    return f"{chinese}/{len(candidates)} 道题的问题是中文"


def _positive_int(value: str) -> int:
    """
    校验命令行里的数量参数必须是正整数。

    Args:
        value: 命令行原始文本

    Returns:
        正整数

    Raises:
        argparse.ArgumentTypeError: 不是正整数
    """
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是整数，收到 {value!r}") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError(f"必须大于 0，收到 {number}")
    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="用 RAGAS 从样例文档自动生成候选题（不覆盖已有文件，除非加 --force）"
    )
    parser.add_argument(
        "--size",
        type=_positive_int,
        default=DEFAULT_TEST_SIZE,
        help=f"生成多少道候选题（默认 {DEFAULT_TEST_SIZE}，必须是正整数）",
    )
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=DEFAULT_DOCS_DIR,
        help=f"文档目录（默认 {DEFAULT_DOCS_DIR}）",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"输出文件（默认 {DEFAULT_OUTPUT}）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="允许覆盖已存在的 candidates.json（默认不覆盖，避免误删人工整理过的结果）",
    )
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    """
    主流程：读文档 -> 构建知识图谱 -> 出题 -> 写 candidates.json

    Returns:
        进程退出码：成功 0，失败 1
    """
    from langchain_core.documents import Document as LCDocument
    from ragas.run_config import RunConfig
    from ragas.testset import TestsetGenerator
    from ragas.testset.graph import KnowledgeGraph, Node, NodeType
    from ragas.testset.synthesizers import (
        MultiHopAbstractQuerySynthesizer,
        MultiHopSpecificQuerySynthesizer,
        SingleHopSpecificQuerySynthesizer,
        default_query_distribution,
    )
    from ragas.testset.transforms import (
        HeadlineSplitter,
        apply_transforms,
        default_transforms,
    )

    from app.core.errors import describe_exception
    from eval.judge import build_embeddings, build_llm

    output: Path = args.output
    if output.exists() and not args.force:
        print(f"文件已存在：{output}")
        print("为避免误删人工整理过的结果，本次不覆盖。确实要重新生成请加 --force。")
        return 0

    print(f"读取文档目录：{args.docs_dir}")
    try:
        documents = collect_documents(args.docs_dir)
    except FileNotFoundError as exc:
        print(exc)
        return 1

    if not documents:
        print("目录里没有任何可解析的文档，无法出题。")
        return 1

    print(f"共读取 {len(documents)} 个文档，开始准备出题模型……")
    try:
        llm = build_llm()
        embeddings = build_embeddings()
    except Exception as exc:
        print(f"无法构造出题模型：{describe_exception(exc)}")
        return 1

    lc_documents = [
        LCDocument(page_content=text, metadata={"filename": name})
        for name, text in documents
    ]

    # 第一步：构建知识图谱。
    # 这里没有直接用 generate_with_langchain_docs()，因为它会把图谱藏起来，
    # 而我们需要先用图谱判断"这套文档能出哪几种题"，避免某个题型条件不满足时
    # 整个流程直接报错（原始报错是关系缺失导致的 TypeError）。
    print("正在构建知识图谱（抽取标题、摘要、实体、向量，需调用模型）……")
    nodes = [
        Node(
            type=NodeType.DOCUMENT,
            properties={
                "page_content": doc.page_content,
                "document_metadata": doc.metadata,
            },
        )
        for doc in lc_documents
    ]
    knowledge_graph = KnowledgeGraph(nodes=nodes)
    try:
        transforms = default_transforms(
            documents=lc_documents, llm=llm, embedding_model=embeddings
        )
        # 换成适合中文的切分阈值（原因见文件顶部 CHUNK_MIN_TOKENS 的注释）
        transforms = [
            HeadlineSplitter(min_tokens=CHUNK_MIN_TOKENS, max_tokens=CHUNK_MAX_TOKENS)
            if isinstance(transform, HeadlineSplitter)
            else transform
            for transform in transforms
        ]
        # 这里是最耗模型的一步（抽取标题/摘要/实体/向量），同样要限制并发和超时，
        # 否则 ragas 会用默认的 16 并发打满本地模型
        apply_transforms(
            knowledge_graph,
            transforms,
            run_config=RunConfig(
                timeout=GENERATION_TIMEOUT, max_workers=GENERATION_MAX_WORKERS
            ),
        )
    except Exception as exc:
        print(f"构建知识图谱失败：{describe_exception(exc)}")
        return 1
    chunk_count = sum(
        1 for node in knowledge_graph.nodes if node.type.name == "CHUNK"
    )
    print(
        f"知识图谱就绪：{len(knowledge_graph.nodes)} 个节点"
        f"（其中段落 {chunk_count} 个）、{len(knowledge_graph.relationships)} 条关系"
    )

    # 第二步：按图谱实际情况筛选题型（不满足条件的题型跳过并说明，不硬跑）
    print("检查这套文档能出哪些题型：")
    synthesizer_classes = {
        "SingleHopSpecificQuerySynthesizer": SingleHopSpecificQuerySynthesizer,
        "MultiHopAbstractQuerySynthesizer": MultiHopAbstractQuerySynthesizer,
        "MultiHopSpecificQuerySynthesizer": MultiHopSpecificQuerySynthesizer,
    }
    for label in CANDIDATE_SYNTHESIZERS:
        synthesizer = synthesizer_classes[label](llm=llm)
        try:
            available = len(synthesizer.get_node_clusters(knowledge_graph))
        except Exception:
            available = 0
        if available:
            print(f"  可用 {label}：{available} 个可用节点/簇")
        else:
            print(f"  跳过 {label}：这套文档切不出该题型需要的节点组合")

    distribution = default_query_distribution(llm, knowledge_graph)
    if not distribution:
        print("没有任何可用题型，无法出题。请换更大的文档或调整解析方式后重试。")
        return 1

    print("正在把出题提示词适配成中文（需要调用模型，请稍候）……")
    for note in await adapt_prompts_to_chinese(distribution, llm):
        print(f"  {note}")

    # 第三步：生成候选题
    # 为什么不一次性生成全部题型：
    # RAGAS 在 raise_exceptions=False 时，某个题型出题失败会返回 np.nan，
    # 内部循环遍历它就会抛 "TypeError: 'float' object is not iterable"，
    # 而且**整批结果全丢**。所以这里按题型分开生成：某个题型失败只影响它自己，
    # 其他题型照常产出，失败原因如实打印。
    print(f"开始生成 {args.size} 道候选题（会调用模型，可能需要几分钟）……")
    synthesizers = [synthesizer for synthesizer, _weight in distribution]
    # 把总数按题型平均分配，余数补给前面几个题型，保证各题型加起来正好等于 --size
    base_size, remainder = divmod(args.size, len(synthesizers))
    targets = [
        base_size + (1 if index < remainder else 0)
        for index in range(len(synthesizers))
    ]

    generator = TestsetGenerator(
        llm=llm, embedding_model=embeddings, knowledge_graph=knowledge_graph
    )
    run_config = RunConfig(
        timeout=GENERATION_TIMEOUT,
        max_workers=GENERATION_MAX_WORKERS,
    )

    samples = []
    failures: list[str] = []
    for synthesizer, target_size in zip(synthesizers, targets):
        label = type(synthesizer).__name__
        print(f"  正在生成 {label}（目标 {target_size} 道）……")
        try:
            part = generator.generate(
                testset_size=target_size,
                query_distribution=[(synthesizer, 1.0)],
                run_config=run_config,
                raise_exceptions=False,
            )
        except Exception as exc:
            reason = describe_exception(exc)
            failures.append(f"{label}：{reason}")
            print(f"    失败，跳过该题型：{reason[:200]}")
            continue

        print(f"    得到 {len(part.samples)} 道")
        samples.extend(part.samples)

    if not samples:
        print("所有题型都没有生成出题目，出题失败。")
        for failure in failures:
            print(f"  {failure}")
        return 1

    candidates = build_candidates(samples, documents)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(candidates, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("-" * 78)
    print(f"已生成 {len(candidates)} 道候选题 -> {output}")
    print(f"语言情况：{_chinese_note(candidates)}")
    if failures:
        print("以下题型本次没有出题成功（不影响其他题型）：")
        for failure in failures:
            print(f"  {failure}")
    print("下一步：人工挑选、补充 follow_up / no_answer 题组，整理成 eval/data/testset.json")
    return 0


def main(argv: list[str] | None = None) -> int:
    """命令行入口"""
    # Windows 默认的 ProactorEventLoop 和异步数据库/部分网络库不兼容（见 HANDOFF 坑3），
    # 评测脚本统一改用 SelectorEventLoop
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    args = parse_args(argv)
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
