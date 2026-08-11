"""
问答模块测试

测试 RAG 检索、LLM 生成、流式响应等功能
"""
import json
import pytest
from app.services.rag_pipeline import RAGPipeline


class TestQAAuth:
    """问答权限测试（不需要知识库数据）"""

    @pytest.mark.asyncio
    async def test_ask_without_auth(self, shared_client):
        """未登录访问问答接口应被拒绝"""
        response = await shared_client.post(
            "/api/qa/ask",
            json={"question": "测试问题"},
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_stream_without_auth(self, shared_client):
        """未登录访问流式问答接口应被拒绝"""
        response = await shared_client.post(
            "/api/qa/stream",
            json={"question": "测试问题"},
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_ask_empty_question(self, shared_client):
        """空问题应返回错误"""
        # 先登录
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = await shared_client.post(
            "/api/qa/ask",
            json={"question": ""},
            headers=headers,
        )
        # Pydantic 验证失败返回 422
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_ask_basic_structure(self, shared_client):
        """问答接口返回正确的数据结构"""
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = await shared_client.post(
            "/api/qa/ask",
            json={"question": "火星上有没有外星人？"},
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()
        # 验证返回结构完整
        assert "answer" in data
        assert "citations" in data
        assert "search_results" in data
        assert isinstance(data["answer"], str)
        assert len(data["answer"]) > 0


class TestRAGPipeline:
    """RAG Pipeline 单元测试（不需要完整知识库）"""

    def test_pipeline_creation(self):
        """Pipeline 对象可以创建"""
        pipeline = RAGPipeline(db=None)
        assert pipeline is not None
        assert pipeline.citations == []
        assert pipeline.search_results_detail == []

    @pytest.mark.asyncio
    async def test_empty_question_validation(self, shared_client):
        """空问题应由 Pydantic 拦截，返回 422"""
        # 先登录
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = await shared_client.post(
            "/api/qa/ask",
            json={"question": ""},
            headers=headers,
        )
        assert response.status_code == 422


class TestQAWithKnowledge:
    """完整的问答流程测试（需要知识库中有文档）"""

    @pytest.mark.asyncio
    async def test_ask_with_knowledge(self, shared_client):
        """上传文档后，问答能检索到相关内容并生成回答"""
        # 1. 管理员登录
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. 上传知识库文档（包含可检索的信息）
        test_content = (
            "公司年假政策：\n"
            "第一条：入职满1年的员工享有5天带薪年假。\n"
            "第二条：入职满3年的员工享有10天带薪年假。\n"
            "第三条：入职满5年的员工享有15天带薪年假。\n"
            "第四条：年假需提前一周申请，经部门主管批准后方可休假。\n"
        ) * 10
        files = {
            "file": ("公司年假政策.txt", test_content.encode("utf-8"), "text/plain")
        }
        upload_resp = await shared_client.post(
            "/api/knowledge/upload", files=files, headers=headers
        )
        assert upload_resp.status_code == 200

        # 3. 提问（非流式）
        ask_resp = await shared_client.post(
            "/api/qa/ask",
            json={"question": "入职3年的员工有多少天年假？"},
            headers=headers,
        )
        assert ask_resp.status_code == 200
        data = ask_resp.json()

        # 验证返回结构
        assert "answer" in data
        assert "citations" in data
        assert "search_results" in data

        # 验证回答中包含知识库中的信息
        answer = data["answer"]
        assert "10天" in answer or "10 天" in answer or "十天" in answer

        # 验证有引用来源
        assert len(data["citations"]) > 0
        citation = data["citations"][0]
        assert "filename" in citation
        assert citation["filename"] == "公司年假政策.txt"

        # 验证检索结果（缓存命中时无检索结果，跳过此检查）
        if not data.get("from_cache", False):
            assert len(data["search_results"]) > 0

    @pytest.mark.asyncio
    async def test_stream_ask(self, shared_client):
        """流式问答能正常推送数据"""
        # 管理员登录
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "123456"},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 流式请求
        response = await shared_client.post(
            "/api/qa/stream",
            json={"question": "年假怎么申请？"},
            headers=headers,
        )
        assert response.status_code == 200

        # 读取 SSE 事件流
        content = response.text
        assert "data:" in content
        assert "[DONE]" in content

        # 应该有引用事件
        assert "citations" in content
