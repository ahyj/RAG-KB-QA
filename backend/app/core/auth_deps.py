"""
认证依赖模块

提供 FastAPI 依赖注入函数，用于验证 JWT 令牌和权限控制
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.security import decode_access_token
from app.core.database import get_db
from app.models.user import User, UserRole

# HTTP Bearer Token 认证方案
security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    从请求的 JWT 令牌中获取当前登录用户

    用法：在需要登录的 API 路由中添加依赖
        @router.get("/profile")
        async def profile(current_user: dict = Depends(get_current_user)):
            ...

    Returns:
        包含 user_id, username, role 的字典
    """
    token = credentials.credentials
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录已过期，请重新登录",
        )

    # 验证用户是否仍存在于数据库中
    user_id = payload.get("user_id")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )

    return {
        "user_id": user.id,
        "username": user.username,
        "role": user.role.value,
    }


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    """
    验证当前用户是否为管理员

    用法：在仅管理员可访问的 API 路由中添加依赖
        @router.delete("/knowledge/{doc_id}")
        async def delete_doc(
            doc_id: int,
            current_user: dict = Depends(require_admin),
        ):
            ...

    Returns:
        当前管理员用户信息

    Raises:
        403: 如果当前用户不是管理员
    """
    if current_user["role"] != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅管理员可执行此操作",
        )
    return current_user
