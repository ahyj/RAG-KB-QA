"""
用户数据模型

定义用户表结构，使用 SQLAlchemy ORM 映射到 PostgreSQL
"""
from datetime import datetime
from sqlalchemy import String, Enum as SQLEnum, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
import enum
from app.core.database import Base


class UserRole(str, enum.Enum):
    """用户角色枚举"""
    ADMIN = "admin"  # 管理员：可管理知识库
    USER = "user"    # 普通用户：仅可问答


class User(Base):
    """
    用户表

    字段说明：
    - id: 主键，自增
    - username: 用户名，唯一，用于登录
    - password_hash: bcrypt 加密后的密码
    - role: 用户角色（admin/user）
    - created_at: 注册时间
    - updated_at: 最后修改时间
    """
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SQLEnum(UserRole), default=UserRole.USER, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username='{self.username}', role='{self.role}')>"
