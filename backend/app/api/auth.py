"""
认证相关的 API 路由

提供用户注册、登录、修改密码等功能
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.database import get_db
from app.core.security import hash_password, verify_password, create_access_token, decode_access_token
from app.core.auth_deps import get_current_user
from app.models.user import User, UserRole
from app.schemas.user import (
    UserRegisterRequest,
    UserLoginRequest,
    ChangePasswordRequest,
    UserInfoResponse,
    TokenResponse,
    MessageResponse,
)

router = APIRouter(prefix="/api/auth", tags=["认证"])


@router.post("/register", response_model=TokenResponse, summary="用户注册")
async def register(request: UserRegisterRequest, db: AsyncSession = Depends(get_db)):
    """
    用户注册接口

    - 检查用户名是否已存在
    - 创建新用户（默认角色为 user）
    - 自动返回 JWT 令牌（注册即登录）
    """
    # 检查用户名是否已存在
    result = await db.execute(
        select(User).where(User.username == request.username)
    )
    existing_user = result.scalar_one_or_none()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="用户名已被注册",
        )

    # 创建新用户
    user = User(
        username=request.username,
        password_hash=hash_password(request.password),
        role=UserRole.USER,
    )
    db.add(user)
    await db.flush()  # 获取自增ID
    await db.refresh(user)

    # 生成JWT令牌（注册即登录）
    access_token = create_access_token(
        data={
            "user_id": user.id,
            "username": user.username,
            "role": user.role.value,
        }
    )

    return TokenResponse(
        access_token=access_token,
        user=UserInfoResponse(
            id=user.id,
            username=user.username,
            role=user.role.value,
            created_at=user.created_at,
        ),
    )


@router.post("/login", response_model=TokenResponse, summary="用户登录")
async def login(request: UserLoginRequest, db: AsyncSession = Depends(get_db)):
    """
    用户登录接口

    - 验证用户名和密码
    - 返回 JWT 令牌
    """
    # 查找用户
    result = await db.execute(
        select(User).where(User.username == request.username)
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    # 验证密码
    if not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    # 生成JWT令牌
    access_token = create_access_token(
        data={
            "user_id": user.id,
            "username": user.username,
            "role": user.role.value,
        }
    )

    return TokenResponse(
        access_token=access_token,
        user=UserInfoResponse(
            id=user.id,
            username=user.username,
            role=user.role.value,
            created_at=user.created_at,
        ),
    )


@router.post("/change-password", response_model=MessageResponse, summary="修改密码")
async def change_password(
    request: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """
    修改密码接口（需要登录）

    - 验证当前密码是否正确
    - 设置新密码
    """
    # 查找当前用户
    result = await db.execute(
        select(User).where(User.id == current_user["user_id"])
    )
    user = result.scalar_one_or_none()

    # 验证当前密码
    if not verify_password(request.old_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前密码错误",
        )

    # 更新密码
    user.password_hash = hash_password(request.new_password)
    await db.flush()

    return MessageResponse(message="密码修改成功")


@router.get("/me", response_model=UserInfoResponse, summary="获取当前用户信息")
async def get_current_user_info(
    current_user: dict = Depends(get_current_user),
):
    """
    获取当前登录用户的信息（需要登录）

    - 从 JWT 令牌中解析用户身份
    - 返回用户基本信息
    """
    return UserInfoResponse(
        id=current_user["user_id"],
        username=current_user["username"],
        role=current_user["role"],
    )
