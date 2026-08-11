"""
知识库管理模块测试

测试文档解析、分段、上传、列表、删除等功能
"""
import os
import tempfile
import pytest
from app.services.document_parser import (
    parse_document,
    get_file_type,
    is_supported,
    compute_content_hash,
)
from app.services.knowledge_service import split_text_semantic


class TestDocumentParser:
    """文档解析测试"""

    def test_get_file_type_pdf(self):
        """识别 PDF 文件类型"""
        assert get_file_type("test.pdf") == "pdf"

    def test_get_file_type_docx(self):
        """识别 Word 文件类型"""
        assert get_file_type("test.docx") == "docx"

    def test_get_file_type_txt(self):
        """识别 TXT 文件类型"""
        assert get_file_type("test.txt") == "txt"

    def test_get_file_type_md(self):
        """识别 Markdown 文件类型"""
        assert get_file_type("test.md") == "md"

    def test_get_file_type_html(self):
        """识别 HTML 文件类型"""
        assert get_file_type("test.html") == "html"

    def test_get_file_type_unknown(self):
        """不支持的格式返回 None"""
        assert get_file_type("test.exe") is None

    def test_is_supported(self):
        """检查支持的文件类型"""
        assert is_supported("doc.pdf") is True
        assert is_supported("doc.docx") is True
        assert is_supported("virus.exe") is False

    def test_parse_txt(self):
        """解析 TXT 文件"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write("这是一段测试文本。\n用于测试文档解析功能。")
            tmp_path = f.name

        try:
            text = parse_document(tmp_path, "txt")
            assert "测试文本" in text
            assert "文档解析" in text
        finally:
            os.unlink(tmp_path)

    def test_compute_content_hash(self):
        """内容哈希计算"""
        h1 = compute_content_hash("hello")
        h2 = compute_content_hash("hello")
        h3 = compute_content_hash("world")
        assert h1 == h2  # 相同内容、相同哈希
        assert h1 != h3  # 不同内容、不同哈希


class TestTextSplitter:
    """文本分段测试"""

    def test_split_simple_text(self):
        """简单文本分段"""
        text = "第一段内容。" * 100 + "\n\n" + "第二段内容。" * 100
        chunks = split_text_semantic(text, chunk_size=200, overlap=30)
        assert len(chunks) >= 2

    def test_split_short_text(self):
        """短文不分段"""
        text = "这是一段很短的文本。"
        chunks = split_text_semantic(text)
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_split_empty_text(self):
        """空文本返回空列表"""
        chunks = split_text_semantic("")
        assert chunks == []

    def test_chunks_not_too_large(self):
        """每段不超过目标大小的1.5倍"""
        text = "这是一段测试文本。" * 200
        chunks = split_text_semantic(text, chunk_size=500, overlap=50)
        for chunk in chunks:
            assert len(chunk) <= 500 * 1.5 + 100  # 加一些余量


class TestKnowledgeAPI:
    """知识库 API 测试（需要认证）"""

    @pytest.mark.asyncio
    async def test_upload_without_auth(self, shared_client):
        """未登录上传文档应被拒绝"""
        # 创建一个测试文件
        files = {"file": ("test.txt", b"test content", "text/plain")}
        response = await shared_client.post("/api/knowledge/upload", files=files)
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_list_without_auth(self, shared_client):
        """未登录获取文档列表应被拒绝"""
        response = await shared_client.get("/api/knowledge/list")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_delete_without_auth(self, shared_client):
        """未登录删除文档应被拒绝"""
        response = await shared_client.delete("/api/knowledge/1")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_admin_access_knowledge(self, shared_client):
        """管理员可以访问知识库管理"""
        # 管理员登录
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 获取文档列表
        response = await shared_client.get("/api/knowledge/list", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert "total" in data
        assert "documents" in data

    @pytest.mark.asyncio
    async def test_upload_then_list(self, shared_client):
        """上传文档后能在列表中找到"""
        # 管理员登录
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 上传测试文档
        test_content = "这是一个测试文档。\n用于验证知识库上传功能。\n" * 20
        files = {
            "file": ("knowledge_test.txt", test_content.encode("utf-8"), "text/plain")
        }
        upload_resp = await shared_client.post(
            "/api/knowledge/upload", files=files, headers=headers
        )
        assert upload_resp.status_code == 200
        assert upload_resp.json()["filename"] == "knowledge_test.txt"

        # 在列表中找到
        list_resp = await shared_client.get("/api/knowledge/list", headers=headers)
        assert list_resp.status_code == 200
        documents = list_resp.json()["documents"]
        filenames = [d["filename"] for d in documents]
        assert "knowledge_test.txt" in filenames
