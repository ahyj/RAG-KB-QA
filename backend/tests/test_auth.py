"""
用户认证模块测试

测试注册、登录、修改密码、权限控制等功能

使用 session 级别的共享客户端（conftest.py），
所有测试共享同一个 FastAPI 应用实例和事件循环。
"""
import pytest
import random
import string


def make_test_user():
    """生成唯一测试用户名，避免测试间冲突"""
    suffix = "".join(random.choices(string.ascii_lowercase, k=6))
    return {
        "username": f"test_{suffix}",
        "password": "test123456",
    }


class TestAuthRegister:
    """用户注册测试"""

    @pytest.mark.asyncio
    async def test_register_success(self, shared_client):
        """测试注册成功"""
        user = make_test_user()
        response = await shared_client.post("/api/auth/register", json=user)
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["user"]["username"] == user["username"]
        assert data["user"]["role"] == "user"
        assert data["token_type"] == "bearer"

    @pytest.mark.asyncio
    async def test_register_duplicate_username(self, shared_client):
        """测试重复用户名注册"""
        user = make_test_user()
        # 第一次注册
        await shared_client.post("/api/auth/register", json=user)
        # 第二次注册同一用户名（应该失败）
        response = await shared_client.post("/api/auth/register", json=user)
        assert response.status_code == 409
        assert "已被注册" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_register_short_username(self, shared_client):
        """测试用户名过短"""
        response = await shared_client.post(
            "/api/auth/register",
            json={"username": "ab", "password": "123456"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_register_short_password(self, shared_client):
        """测试密码过短"""
        response = await shared_client.post(
            "/api/auth/register",
            json={"username": "validuser", "password": "12345"},
        )
        assert response.status_code == 422


class TestAuthLogin:
    """用户登录测试"""

    @pytest.mark.asyncio
    async def test_login_success(self, shared_client):
        """测试登录成功"""
        user = make_test_user()
        # 先注册
        await shared_client.post("/api/auth/register", json=user)
        # 再登录
        response = await shared_client.post(
            "/api/auth/login",
            json={
                "username": user["username"],
                "password": user["password"],
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["user"]["username"] == user["username"]

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, shared_client):
        """测试密码错误"""
        user = make_test_user()
        await shared_client.post("/api/auth/register", json=user)
        response = await shared_client.post(
            "/api/auth/login",
            json={"username": user["username"], "password": "wrongpass"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_login_nonexistent_user(self, shared_client):
        """测试不存在的用户登录"""
        response = await shared_client.post(
            "/api/auth/login",
            json={"username": "nonexistent", "password": "123456"},
        )
        assert response.status_code == 401


class TestChangePassword:
    """修改密码测试"""

    @pytest.mark.asyncio
    async def test_change_password_success(self, shared_client):
        """测试修改密码成功"""
        user = make_test_user()
        # 注册并获取令牌
        register_resp = await shared_client.post("/api/auth/register", json=user)
        token = register_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 修改密码
        response = await shared_client.post(
            "/api/auth/change-password",
            json={"old_password": user["password"], "new_password": "newpass123"},
            headers=headers,
        )
        assert response.status_code == 200
        assert response.json()["message"] == "密码修改成功"

        # 用旧密码登录应该失败
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": user["username"], "password": user["password"]},
        )
        assert login_resp.status_code == 401

        # 用新密码登录应该成功
        login_resp = await shared_client.post(
            "/api/auth/login",
            json={"username": user["username"], "password": "newpass123"},
        )
        assert login_resp.status_code == 200

    @pytest.mark.asyncio
    async def test_change_password_wrong_old(self, shared_client):
        """测试旧密码错误时修改失败"""
        user = make_test_user()
        register_resp = await shared_client.post("/api/auth/register", json=user)
        token = register_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = await shared_client.post(
            "/api/auth/change-password",
            json={"old_password": "wrongoldpass", "new_password": "newpass123"},
            headers=headers,
        )
        assert response.status_code == 400
        assert "当前密码错误" in response.json()["detail"]


class TestGetCurrentUser:
    """获取当前用户信息测试"""

    @pytest.mark.asyncio
    async def test_get_me_with_token(self, shared_client):
        """测试带令牌获取用户信息"""
        user = make_test_user()
        register_resp = await shared_client.post("/api/auth/register", json=user)
        token = register_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = await shared_client.get("/api/auth/me", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["username"] == user["username"]
        assert data["role"] == "user"

    @pytest.mark.asyncio
    async def test_get_me_without_token(self, shared_client):
        """测试无令牌获取用户信息（应失败）"""
        response = await shared_client.get("/api/auth/me")
        assert response.status_code == 403  # Forbidden
