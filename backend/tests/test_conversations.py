"""
会话管理模块测试

测试会话 CRUD 和会话内问答功能
"""
import pytest


SESSION_HEADERS = {}  # 缓存登录 token


async def _get_headers(shared_client):
    """获取管理员认证头（缓存复用）"""
    global SESSION_HEADERS
    if "Authorization" in SESSION_HEADERS:
        return SESSION_HEADERS

    login_resp = await shared_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "123456"},
    )
    token = login_resp.json()["access_token"]
    SESSION_HEADERS = {"Authorization": f"Bearer {token}"}
    return SESSION_HEADERS


async def _create_conversation(shared_client, title="测试会话"):
    """辅助：创建一个会话"""
    headers = await _get_headers(shared_client)
    resp = await shared_client.post(
        "/api/conversations",
        json={"title": title},
        headers=headers,
    )
    assert resp.status_code == 200
    return resp.json()


class TestConversationCRUD:
    """会话 CRUD 测试"""

    @pytest.mark.asyncio
    async def test_create_conversation(self, shared_client):
        """创建会话"""
        headers = await _get_headers(shared_client)
        resp = await shared_client.post(
            "/api/conversations",
            json={"title": "测试对话"},
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "测试对话"
        assert data["message_count"] == 0
        assert "id" in data

    @pytest.mark.asyncio
    async def test_create_default_title(self, shared_client):
        """创建会话时可不指定标题，默认为"新对话" """
        headers = await _get_headers(shared_client)
        resp = await shared_client.post(
            "/api/conversations",
            json={},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["title"] == "新对话"

    @pytest.mark.asyncio
    async def test_list_conversations(self, shared_client):
        """获取会话列表"""
        headers = await _get_headers(shared_client)
        resp = await shared_client.get(
            "/api/conversations",
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "total" in data
        assert "conversations" in data
        assert isinstance(data["conversations"], list)

    @pytest.mark.asyncio
    async def test_get_conversation_detail(self, shared_client):
        """获取会话详情"""
        conv = await _create_conversation(shared_client, "详情测试")
        headers = await _get_headers(shared_client)

        resp = await shared_client.get(
            f"/api/conversations/{conv['id']}",
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "详情测试"
        assert "messages" in data

    @pytest.mark.asyncio
    async def test_rename_conversation(self, shared_client):
        """重命名会话"""
        conv = await _create_conversation(shared_client, "旧名称")
        headers = await _get_headers(shared_client)

        resp = await shared_client.put(
            f"/api/conversations/{conv['id']}",
            json={"title": "新名称"},
            headers=headers,
        )
        assert resp.status_code == 200

        # 验证改名生效
        detail = await shared_client.get(
            f"/api/conversations/{conv['id']}",
            headers=headers,
        )
        assert detail.json()["title"] == "新名称"

    @pytest.mark.asyncio
    async def test_delete_conversation(self, shared_client):
        """删除会话"""
        conv = await _create_conversation(shared_client, "待删除")
        headers = await _get_headers(shared_client)

        resp = await shared_client.delete(
            f"/api/conversations/{conv['id']}",
            headers=headers,
        )
        assert resp.status_code == 200

        # 验证已删除
        detail = await shared_client.get(
            f"/api/conversations/{conv['id']}",
            headers=headers,
        )
        assert detail.status_code == 404

    @pytest.mark.asyncio
    async def test_cannot_access_others_conversation(self, shared_client):
        """不能访问其他用户的会话"""
        headers = await _get_headers(shared_client)

        # 尝试访问一个不存在的会话（因为属于别的用户）
        resp = await shared_client.get(
            "/api/conversations/99999",
            headers=headers,
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_without_auth(self, shared_client):
        """未登录访问会话接口应被拒绝"""
        resp = await shared_client.get("/api/conversations")
        assert resp.status_code == 403


class TestConversationQA:
    """会话内问答测试（需要知识库）"""

    @pytest.mark.asyncio
    async def test_ask_in_conversation(self, shared_client):
        """在会话中提问并得到回答"""
        headers = await _get_headers(shared_client)

        # 先上传知识库文档
        test_content = (
            "公司考勤管理制度：\n"
            "1. 工作时间：上午9:00-12:00，下午13:30-18:00。\n"
            "2. 迟到30分钟以内扣半天工资，30分钟以上扣全天工资。\n"
            "3. 旷工一天扣三天工资，连续旷工3天视为自动离职。\n"
        ) * 10
        files = {
            "file": ("考勤制度.txt", test_content.encode("utf-8"), "text/plain")
        }
        upload_resp = await shared_client.post(
            "/api/knowledge/upload", files=files, headers=headers
        )
        assert upload_resp.status_code == 200

        # 创建会话
        conv = await _create_conversation(shared_client, "考勤咨询")

        # 在会话中提问
        resp = await shared_client.post(
            f"/api/conversations/{conv['id']}/ask",
            json={"question": "迟到30分钟怎么处理？"},
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "answer" in data
        assert "citations" in data
        assert "message_id" in data

        # 回答应该包含考勤相关信息
        answer = data["answer"]
        assert "30分钟" in answer or "扣" in answer

    @pytest.mark.asyncio
    async def test_multi_turn_conversation(self, shared_client):
        """多轮对话：追问时AI能结合上下文回答（不需要再次说明指代对象）"""
        headers = await _get_headers(shared_client)

        # 先确保知识库有相关内容
        test_content = (
            "公司福利政策：\n"
            "入职满1年员工享有5天年假和免费体检一次。\n"
            "入职满3年员工享有10天年假、免费体检和补充医疗保险。\n"
            "入职满5年员工享有15天年假、免费体检、补充医疗保险和住房补贴。\n"
        ) * 10
        files = {
            "file": ("福利政策.txt", test_content.encode("utf-8"), "text/plain")
        }
        upload_resp = await shared_client.post(
            "/api/knowledge/upload", files=files, headers=headers
        )
        assert upload_resp.status_code == 200

        # 创建会话
        conv = await _create_conversation(shared_client, "多轮对话测试")

        # 第一轮：询问入职3年的福利
        resp1 = await shared_client.post(
            f"/api/conversations/{conv['id']}/ask",
            json={"question": "入职3年的员工有什么福利？"},
            headers=headers,
        )
        assert resp1.status_code == 200
        first_answer = resp1.json()["answer"]
        # 第一轮回答应包含3年相关内容
        assert "10天" in first_answer or "体检" in first_answer

        # 第二轮：追问"那5年呢"——AI需要通过上下文理解"5年"指"入职5年"
        resp2 = await shared_client.post(
            f"/api/conversations/{conv['id']}/ask",
            json={"question": "那入职5年的呢？"},
            headers=headers,
        )
        assert resp2.status_code == 200
        second_answer = resp2.json()["answer"]
        # AI 应理解在问入职5年的福利
        assert "15天" in second_answer or "住房补贴" in second_answer

    @pytest.mark.asyncio
    async def test_stream_in_conversation(self, shared_client):
        """会话内流式问答"""
        headers = await _get_headers(shared_client)

        conv = await _create_conversation(shared_client, "流式测试")

        resp = await shared_client.post(
            f"/api/conversations/{conv['id']}/stream",
            json={"question": "你好，请介绍一下你自己。"},
            headers=headers,
        )
        assert resp.status_code == 200
        content = resp.text
        assert "data:" in content
        assert "[DONE]" in content

    @pytest.mark.asyncio
    async def test_auto_title(self, shared_client):
        """首次提问自动用问题内容作为标题"""
        headers = await _get_headers(shared_client)

        # 创建会话（默认标题"新对话"）
        conv = await _create_conversation(shared_client, "新对话")

        # 提问
        resp = await shared_client.post(
            f"/api/conversations/{conv['id']}/ask",
            json={"question": "公司的年假政策是怎样的？"},
            headers=headers,
        )
        assert resp.status_code == 200

        # 检查标题是否自动更新
        detail = await shared_client.get(
            f"/api/conversations/{conv['id']}",
            headers=headers,
        )
        assert detail.status_code == 200
        title = detail.json()["title"]
        # 标题应该不再是"新对话"
        assert title != "新对话"
