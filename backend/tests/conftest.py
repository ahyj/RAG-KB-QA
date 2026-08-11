"""
pytest 全局配置

解决 Windows 异步事件循环问题：
- 设置 SelectorEventLoopPolicy（避免 Proactor 的不稳定性）
- session 级别 event_loop 确保所有测试共享同一个事件循环
- session 级别 shared_client 确保 FastAPI 应用只启动一次
"""
import sys
import asyncio
import pytest
from httpx import AsyncClient, ASGITransport

# 在任何事件循环创建前设置 SelectorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(scope="session")
def event_loop():
    """
    Session 级别的共享事件循环

    避免每个测试函数创建/销毁事件循环时，
    SQLAlchemy 异步连接池绑定旧循环导致的 RuntimeError。
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()


@pytest.fixture(scope="session")
async def shared_client():
    """
    Session 级别的共享 FastAPI 测试客户端

    整个测试会话只启动一次应用（含 lifespan），
    所有测试复用同一个客户端实例。
    """
    from app.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client
