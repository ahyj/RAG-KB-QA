"""
LLM 对话服务：调用 DeepSeek 大模型生成回答

使用 OpenAI 兼容接口，支持流式（SSE）和非流式两种模式。
流式模式用于实时逐字展示回答，非流式模式用于内部调用。
"""
import logging
from typing import AsyncIterator, List, Optional

import httpx
from openai import AsyncOpenAI

from app.core.config import get_settings
from app.core.errors import ExternalServiceError, describe_exception

logger = logging.getLogger(__name__)
settings = get_settings()

# DeepSeek 模型名称
DEEPSEEK_MODEL = settings.DEEPSEEK_MODEL

# 系统提示词（告诉 AI 它的角色和规则）
SYSTEM_PROMPT = """你是一个企业知识库问答助手。请根据提供的参考资料回答用户问题。

回答规则：
1. 只根据参考资料中的内容回答，不要编造信息
2. 如果参考资料中没有相关信息，诚实地说"未找到相关信息，建议补充相关知识库内容"
3. 回答时要引用来源，使用 [N] 标记，例如 "根据[1]，年假为5天"
4. 回答结构清晰，使用适当的标题、列表和分段
5. 如果多个来源有不同说法，列出所有说法并标注各自的来源
6. 回答末尾列出所有参考资料的标题（如 [1] 员工手册.pdf）"""

# 组装提示词的模板
PROMPT_TEMPLATE = """## 参考资料

{context}

## 用户问题

{question}

请根据以上参考资料回答问题："""

# 查询重写系统提示词（将口语化问题转为精准检索关键词）
REWRITE_SYSTEM_PROMPT = """你是一个搜索查询优化助手。用户会用口语化的方式提问，你的任务是把这些问题改写成更适合知识库检索的关键词。

改写规则：
1. 去掉口语化的铺垫（如"我想问一下"、"上次那个"、"帮我查查"等）
2. 保留核心概念和关键实体，补充可能的同义词
3. 如果问题涉及多个方面，拆成几个关键词用空格分隔
4. 输出只包含改写后的查询文本，不要加任何解释、标点或换行
5. 用中文输出，长度控制在30字以内

示例：
- 输入："那个关于年假的规定是怎么说的来着？" → 输出："年假 规定 政策 带薪休假"
- 输入："员工请假需要什么流程" → 输出："员工请假 流程 审批 申请"
- 输入："公司对加班有什么补贴政策" → 输出："加班 补贴 政策 加班费 加班工资"
"""


async def rewrite_query(question: str) -> str:
    """
    将用户口语化问题改写为更适合检索的查询关键词

    每次问答前调用，用 DeepSeek 将口语化问题转为精准搜索词，
    提升向量检索和 BM25 关键词检索的命中率。

    Args:
        question: 用户原始问题（可能包含口语化表达）

    Returns:
        改写后的查询文本（纯关键词，长度控制在30字以内）
    """
    client = get_client()

    try:
        response = await client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": REWRITE_SYSTEM_PROMPT},
                {"role": "user", "content": question},
            ],
            temperature=0.3,   # 低温度，确保输出稳定
            max_tokens=50,     # 查询词很短，不需要太多token
        )
        rewritten = response.choices[0].message.content.strip()
        logger.info(f"查询重写: '{question[:50]}...' → '{rewritten}'")
        return rewritten if rewritten else question

    except Exception as e:
        # 重写失败时降级：直接用原始问题检索（记录完整异常链，方便排查）
        logger.warning("查询重写失败，使用原始问题检索：%s", describe_exception(e))
        return question


def build_context(chunks: List[dict]) -> str:
    """
    将检索到的文档片段组装成给 AI 的上下文

    每段标注序号，方便 AI 在回答中引用
    """
    parts = []
    for i, chunk in enumerate(chunks, 1):
        source = chunk.get("filename", "未知文档")
        content = chunk.get("content", "")
        parts.append(f"[{i}] 来源：{source}\n{content}\n")
    return "\n".join(parts)


def build_messages(question: str, chunks: List[dict]) -> list:
    """构建发送给 DeepSeek 的消息列表"""
    context = build_context(chunks)
    user_message = PROMPT_TEMPLATE.format(context=context, question=question)

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]


def get_client() -> AsyncOpenAI:
    """获取 LLM 客户端（OpenAI 兼容接口，可指向百炼 / DeepSeek 等平台）"""
    missing = [
        name
        for name, value in (
            ("DEEPSEEK_API_KEY", settings.DEEPSEEK_API_KEY),
            ("DEEPSEEK_BASE_URL", settings.DEEPSEEK_BASE_URL),
            ("DEEPSEEK_MODEL", settings.DEEPSEEK_MODEL),
        )
        if not value
    ]
    if missing:
        raise ExternalServiceError(
            f"LLM 配置缺失：请在 backend/.env 中配置 {', '.join(missing)}"
        )

    # 直连、不走系统代理（原因见 embedding_service.py 顶部注释）
    return AsyncOpenAI(
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
        http_client=httpx.AsyncClient(timeout=60.0, trust_env=False),
    )


async def generate_answer(
    question: str,
    chunks: List[dict],
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> str:
    """
    非流式生成回答（用于测试和内部调用）

    Args:
        question: 用户问题
        chunks: 检索到的相关文档片段
        temperature: 生成随机性（0=确定，1=创意）
        max_tokens: 最大输出长度

    Returns:
        AI 生成的回答文本
    """
    client = get_client()
    messages = build_messages(question, chunks)

    try:
        response = await client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    except Exception as e:
        logger.error("调用 DeepSeek 生成回答失败：%s", describe_exception(e), exc_info=True)
        raise ExternalServiceError(
            f"调用 DeepSeek 生成回答失败：{describe_exception(e)}"
        ) from e

    answer = response.choices[0].message.content or ""
    logger.info(f"回答生成完成: {len(answer)} 字符")
    return answer


async def generate_answer_stream(
    question: str,
    chunks: List[dict],
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> AsyncIterator[str]:
    """
    流式生成回答（用于 SSE 推送）

    每次 yield 一小段文本，前端收到后立即显示，
    实现类似 ChatGPT 的逐字输出效果

    Args:
        question: 用户问题
        chunks: 检索到的相关文档片段
        temperature: 生成随机性
        max_tokens: 最大输出长度

    Yields:
        每次一小段文本（可能是一个词或几个字）
    """
    client = get_client()
    messages = build_messages(question, chunks)

    try:
        stream = await client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
    except Exception as e:
        logger.error("调用 DeepSeek 流式回答失败：%s", describe_exception(e), exc_info=True)
        raise ExternalServiceError(
            f"调用 DeepSeek 流式回答失败：{describe_exception(e)}"
        ) from e

    try:
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
    except Exception as e:
        logger.error("读取 DeepSeek 流式回答失败：%s", describe_exception(e), exc_info=True)
        raise ExternalServiceError(
            f"读取 DeepSeek 流式回答失败：{describe_exception(e)}"
        ) from e


def extract_citations(chunks: List[dict]) -> List[dict]:
    """
    从文档片段中提取引用信息（返回给前端用于展示参考来源）

    Returns:
        [{index, filename, document_id, chunk_id, content_summary}, ...]
    """
    citations = []
    for i, chunk in enumerate(chunks, 1):
        content = chunk.get("content", "")
        # 取前 100 字作为摘要
        summary = content[:100] + "..." if len(content) > 100 else content
        citations.append({
            "index": i,
            "filename": chunk.get("filename", "未知文档"),
            "document_id": chunk.get("document_id"),
            "chunk_id": chunk.get("chunk_id"),
            "content_summary": summary,
        })
    return citations
