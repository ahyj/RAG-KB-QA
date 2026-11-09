"""
统一异常定义与错误描述工具

【异常处理约定】（后续新增代码也按这个来）
1. 对外抛出的业务异常使用 ExternalServiceError / DocumentProcessingError，
   message 必须是能直接给用户看的中文，写清楚"谁、做了什么、失败原因"。
2. 日志里不要只写 f"...{e}"：很多网络/SSL 异常的 str(e) 是空字符串，
   日志会出现"异常: "这种空信息。统一用 describe_exception(e) 拼出
   "异常类型 + 消息 + 最底层原因"，排查时一眼能看出是哪一层出的问题。
3. 重新抛异常时用 raise ... from e 保留原始异常链，方便定位。
"""
from __future__ import annotations


class RagServiceError(RuntimeError):
    """RAG 业务异常基类（message 面向用户可读）"""


class ExternalServiceError(RagServiceError):
    """调用外部服务（百炼 / DeepSeek 等）失败"""


class DocumentProcessingError(RagServiceError):
    """文档解析 / 分段 / 向量化 / 入库失败"""


def describe_exception(exc: BaseException | None) -> str:
    """
    把异常转成可读文本：异常类型 + 消息 + 最底层原因

    示例：httpx.ConnectError 的 str() 是空字符串，直接写 {e} 日志会变成空白；
    这里会输出 "ConnectError（无错误信息） <- BrokenResourceError（无错误信息） <- SSSyscallError: ..."

    Args:
        exc: 捕获到的异常（可以是 None）

    Returns:
        可读的异常描述
    """
    if exc is None:
        return "未知错误"

    parts: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen and len(parts) < 6:
        seen.add(id(current))
        name = type(current).__name__
        message = str(current).strip()
        parts.append(f"{name}: {message}" if message else f"{name}（无错误信息）")
        current = current.__cause__ or current.__context__
    return " <- ".join(parts)
