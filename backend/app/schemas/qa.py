"""
问答模块 - 请求/响应数据模型
"""
from typing import List, Optional
from pydantic import BaseModel, field_validator


class AskRequest(BaseModel):
    """问答请求"""
    question: str  # 用户问题

    @field_validator("question")
    @classmethod
    def question_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("问题不能为空")
        return v.strip()


class CitationResponse(BaseModel):
    """引用来源信息"""
    index: int                    # 引用序号（对应回答中的 [N]）
    filename: str                 # 来源文档名
    document_id: Optional[int] = None   # 文档ID
    chunk_id: Optional[int] = None      # 片段ID
    content_summary: str          # 原文摘要（前100字）


class SearchResultResponse(BaseModel):
    """检索结果详情"""
    chunk_id: int
    content: str
    filename: str
    score: float


class AskResponse(BaseModel):
    """非流式问答响应"""
    answer: str                              # AI 生成的回答
    citations: List[CitationResponse]        # 引用来源列表
    search_results: List[SearchResultResponse]  # 检索结果
    from_cache: bool = False                 # 是否来自语义缓存


class AskStreamCitation(BaseModel):
    """流式问答完成后返回的引用信息（通过 done 事件）"""
    citations: List[CitationResponse]
