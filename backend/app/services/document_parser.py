"""
文档解析服务

支持 PDF、Word、TXT、Markdown、HTML 格式文档的文本提取
"""
import os
import hashlib
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# 支持的文件类型
SUPPORTED_TYPES = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "docx",
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
    ".html": "html",
    ".htm": "html",
}


def get_file_type(filename: str) -> Optional[str]:
    """根据文件扩展名判断文件类型"""
    ext = os.path.splitext(filename)[1].lower()
    return SUPPORTED_TYPES.get(ext)


def is_supported(filename: str) -> bool:
    """检查文件类型是否受支持"""
    return get_file_type(filename) is not None


def parse_document(file_path: str, file_type: str) -> str:
    """
    解析文档，提取纯文本内容

    Args:
        file_path: 文件路径
        file_type: 文件类型（pdf/docx/txt/md/html）

    Returns:
        提取的文本内容

    Raises:
        ValueError: 不支持的文件类型
        Exception: 解析失败
    """
    parsers = {
        "pdf": _parse_pdf,
        "docx": _parse_docx,
        "txt": _parse_txt,
        "md": _parse_md,
        "html": _parse_html,
    }

    parser = parsers.get(file_type)
    if not parser:
        raise ValueError(f"不支持的文件类型: {file_type}")

    logger.info(f"开始解析文档: {file_path} (类型: {file_type})")
    text = parser(file_path)
    logger.info(f"文档解析完成，提取 {len(text)} 字符")
    return text


def _parse_pdf(file_path: str) -> str:
    """解析 PDF 文件"""
    from PyPDF2 import PdfReader

    reader = PdfReader(file_path)
    texts = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            texts.append(page_text)
    return "\n\n".join(texts)


def _parse_docx(file_path: str) -> str:
    """解析 Word 文档"""
    from docx import Document as DocxDocument

    doc = DocxDocument(file_path)
    texts = []
    for para in doc.paragraphs:
        if para.text.strip():
            texts.append(para.text)
    return "\n".join(texts)


def _parse_txt(file_path: str) -> str:
    """解析纯文本文件"""
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _parse_md(file_path: str) -> str:
    """解析 Markdown 文件（保留纯文本）"""
    import markdown
    from bs4 import BeautifulSoup

    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        md_content = f.read()
    # 转为 HTML 再提取纯文本
    html = markdown.markdown(md_content)
    soup = BeautifulSoup(html, "html.parser")
    return soup.get_text(separator="\n")


def _parse_html(file_path: str) -> str:
    """解析 HTML 文件（提取纯文本）"""
    from bs4 import BeautifulSoup

    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        html_content = f.read()
    soup = BeautifulSoup(html_content, "html.parser")
    # 移除 script 和 style 标签
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(separator="\n")


def compute_content_hash(content: str) -> str:
    """计算文本内容的 SHA256 哈希值（用于去重）"""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
