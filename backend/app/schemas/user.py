"""
用户相关的 Pydantic 请求/响应模型

用于 API 的数据校验和序列化
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ============ 请求模型 ============

class UserRegisterRequest(BaseModel):
    """用户注册请求"""
    username: str = Field(
        min_length=3,
        max_length=50,
        description="用户名，3-50个字符",
        examples=["zhangsan"],
    )
    password: str = Field(
        min_length=6,
        max_length=100,
        description="密码，至少6个字符",
        examples=["123456"],
    )


class UserLoginRequest(BaseModel):
    """用户登录请求"""
    username: str = Field(description="用户名")
    password: str = Field(description="密码")


class ChangePasswordRequest(BaseModel):
    """修改密码请求"""
    old_password: str = Field(description="当前密码")
    new_password: str = Field(
        min_length=6,
        max_length=100,
        description="新密码，至少6个字符",
    )


# ============ 响应模型 ============

class UserInfoResponse(BaseModel):
    """用户信息响应"""
    id: int
    username: str
    role: str
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True  # 允许从 ORM 模型自动转换


class TokenResponse(BaseModel):
    """登录成功后返回的令牌"""
    access_token: str = Field(description="JWT 访问令牌")
    token_type: str = Field(default="bearer", description="令牌类型")
    user: UserInfoResponse = Field(description="用户信息")


class MessageResponse(BaseModel):
    """通用消息响应"""
    message: str = Field(description="操作结果消息")
