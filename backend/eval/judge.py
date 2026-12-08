"""
评测专用：构造 RAGAS 需要的「裁判模型」和「向量模型」

谁用这个文件
------------
只有两个评测脚本会 import 它：
    python -m eval.generate_testset    （出题）
    python -m eval.run_ragas           （打分）

问答系统本身（app/）不会调用这里的代码，所以评测不会改变线上行为。

配置从哪来
----------
统一读取 backend/.env 里**已有**的配置项，不新增任何环境变量：
- 裁判模型（打分、出题）：LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
- 向量模型（"相关性"指标、出题时的文本聚类）：EMBEDDING_API_KEY /
  EMBEDDING_BASE_URL / EMBEDDING_MODEL

缺任何一项就直接报错退出，并说明缺的是哪一项（错误信息里不含密钥内容）。

两个容易踩的坑（这里都处理了，改动前请先看）
--------------------------------------------
1. EMBEDDING_BASE_URL 填的是**完整的 /embeddings 地址**
   （例如 http://127.0.0.1:1234/v1/embeddings），
   而 langchain 的 OpenAIEmbeddings 要的是**去掉 /embeddings 的 base_url**，
   所以这里用 `_embeddings_base_url()` 统一裁掉结尾，两种写法都能用。
2. 向量化默认会把文本先切成 token 再发送（check_embedding_ctx_length=True），
   这是 OpenAI 官方模型的行为；本地部署的模型（bge-m3 等）不认识 token 数组，
   会直接报错。所以这里显式关掉，按原文发送。

另外所有请求都带 trust_env=False：Windows 开了 Clash 等系统代理时，
httpx 会把 127.0.0.1 的本地服务也当代理走，导致连不上（见 HANDOFF 坑19）。
"""
from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.core.errors import ExternalServiceError

# 裁判打分用 0 温度：同一份输入尽量得到稳定的分数（PRD 8.5.2）
TEMPERATURE = 0.0

# 单次模型调用超时（秒）与重试次数。
# 注意：ragas 的 RunConfig 有自己的 timeout 默认值（180s），
# 实际生效的超时以传入的 RunConfig 为准，这里主要用于构造 HTTP 客户端。
REQUEST_TIMEOUT = 120.0
MAX_RETRIES = 2

# 构造模型时必须存在的配置项（按角色分组，报错时好定位）
_LLM_KEYS = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")
_EMBEDDING_KEYS = ("EMBEDDING_API_KEY", "EMBEDDING_BASE_URL", "EMBEDDING_MODEL")


def _missing(settings, names: tuple[str, ...]) -> list[str]:
    """找出值为空的配置项名字（只返回名字，不返回值）"""
    return [name for name in names if not getattr(settings, name, "")]


def _require_all(settings, names: tuple[str, ...], purpose: str) -> None:
    """
    检查一组配置是否齐全，缺了就抛出可读错误。

    Args:
        settings: 应用配置对象
        names: 需要检查的配置项名字
        purpose: 用途说明（写进报错里，告诉用户这项配置是干什么用的）

    Raises:
        ExternalServiceError: 有配置缺失。错误信息只包含配置项名字。
    """
    missing = _missing(settings, names)
    if missing:
        raise ExternalServiceError(
            f"评测需要的 {purpose} 配置缺失：{', '.join(missing)}。"
            "请在 backend/.env 里补齐后重试（评测不新增环境变量，沿用问答系统的配置）。"
        )


def _embeddings_base_url(url: str) -> str:
    """
    把「完整 embeddings 地址」转成 langchain 需要的 base_url。

    .env 里两种写法都支持，结果一致：
        http://127.0.0.1:1234/v1/embeddings  ->  http://127.0.0.1:1234/v1
        https://dashscope.aliyuncs.com/compatible-mode/v1  ->  原样返回

    Args:
        url: .env 中 EMBEDDING_BASE_URL 的值

    Returns:
        去掉结尾 /embeddings（以及结尾 /）后的地址
    """
    cleaned = url.strip().rstrip("/")
    if cleaned.endswith("/embeddings"):
        cleaned = cleaned[: -len("/embeddings")]
    return cleaned.rstrip("/")


def _http_clients() -> tuple[httpx.Client, httpx.AsyncClient]:
    """
    构造直连的 HTTP 客户端（不走系统代理）

    RAGAS 内部既有同步调用也有异步调用，所以两个都要提供。
    """
    options = {"timeout": REQUEST_TIMEOUT, "trust_env": False}
    return httpx.Client(**options), httpx.AsyncClient(**options)


def build_llm():
    """
    构造裁判用的 LLM（RAGAS 的 BaseRagasLLM）

    Returns:
        包装后的 ChatOpenAI，temperature=0

    Raises:
        ExternalServiceError: LLM_* 配置缺失
    """
    # 延迟 import：只有真正跑评测时才加载 langchain / ragas，
    # 避免 `python -c "import eval.judge"` 这类轻量检查也付出加载大包的代价
    from langchain_openai import ChatOpenAI
    from ragas.llms import LangchainLLMWrapper

    settings = get_settings()
    _require_all(settings, _LLM_KEYS, "裁判模型（LLM）")

    # RAGAS 默认给"单次生成"传温度 1e-8，但有些模型不接受这么小的值
    # （实测 kimi-k3 只接受 0.0、0.6、1.0 三个离散值，传 1e-8 或 0.7 都会 400）。
    # 这里固定成 0.0：既满足 PRD "裁判用 0 温度"的要求，也兼容这类模型。
    class ZeroTemperatureLangchainLLMWrapper(LangchainLLMWrapper):
        def get_temperature(self, n: int) -> float:
            return TEMPERATURE

    sync_client, async_client = _http_clients()
    chat = ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,
        temperature=TEMPERATURE,
        request_timeout=REQUEST_TIMEOUT,
        max_retries=MAX_RETRIES,
        http_client=sync_client,
        http_async_client=async_client,
    )
    return ZeroTemperatureLangchainLLMWrapper(chat)


def build_embeddings():
    """
    构造向量模型（RAGAS 的 BaseRagasEmbeddings）

    "相关性"指标和出题时的文本聚类都需要它。

    Returns:
        LangchainEmbeddingsWrapper 包装后的 OpenAIEmbeddings

    Raises:
        ExternalServiceError: EMBEDDING_* 配置缺失
    """
    from langchain_openai import OpenAIEmbeddings
    from ragas.embeddings import LangchainEmbeddingsWrapper

    settings = get_settings()
    _require_all(settings, _EMBEDDING_KEYS, "向量模型（Embedding）")

    sync_client, async_client = _http_clients()
    embeddings = OpenAIEmbeddings(
        model=settings.EMBEDDING_MODEL,
        api_key=settings.EMBEDDING_API_KEY,
        base_url=_embeddings_base_url(settings.EMBEDDING_BASE_URL),
        request_timeout=REQUEST_TIMEOUT,
        max_retries=MAX_RETRIES,
        # 本地部署的向量模型不认识 OpenAI 的 token 数组，必须按原文发送
        check_embedding_ctx_length=False,
        http_client=sync_client,
        http_async_client=async_client,
    )
    return LangchainEmbeddingsWrapper(embeddings)


def describe_models() -> dict[str, str]:
    """
    返回报告开头要写的模型信息（只有模型名，绝不包含密钥）

    Returns:
        {"judge_model": "deepseek-xxx", "embedding_model": "bge-m3"}
    """
    settings = get_settings()
    return {
        "judge_model": settings.LLM_MODEL or "（未配置）",
        "embedding_model": settings.EMBEDDING_MODEL or "（未配置）",
    }
