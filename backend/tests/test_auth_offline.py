"""复用原认证用例，以内存 SQLite 替代 PostgreSQL，不启动应用 lifespan。"""
from functools import partial

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core import config

with pytest.MonkeyPatch.context() as _import_patch:
    _import_patch.setattr(
        config, "Settings",
        partial(
            config.Settings, _env_file=None,
            JWT_SECRET_KEY="offline-auth-regression-synthetic-key",
            DB_HOST="offline.invalid", DB_USER="synthetic", DB_PASSWORD="synthetic",
        ),
    )
    config.get_settings.cache_clear()
    config.get_settings()

from app.api.auth import router  # noqa: E402
from app.core.database import get_db  # noqa: E402
from app.models.user import User  # noqa: E402
from tests.test_auth import (  # noqa: E402, F401
    TestAuthRegister,
    TestAuthLogin,
    TestChangePassword,
    TestGetCurrentUser,
)


class _AsyncSessionAdapter:
    """仅适配认证路由调用的异步方法，实际执行 SQLite SQL 与 ORM 更新。"""

    def __init__(self, session):
        self.session = session

    async def execute(self, statement):
        return self.session.execute(statement)

    def add(self, value):
        self.session.add(value)

    async def flush(self):
        self.session.flush()

    async def refresh(self, value):
        self.session.refresh(value)


@pytest.fixture
async def shared_client():
    engine = create_engine("sqlite:///:memory:", hide_parameters=True)
    User.__table__.create(engine)
    app = FastAPI()
    app.include_router(router)

    async def offline_db():
        with Session(engine) as session:
            try:
                yield _AsyncSessionAdapter(session)
                session.commit()
            except Exception:
                session.rollback()
                raise

    app.dependency_overrides[get_db] = offline_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client
    finally:
        engine.dispose()
