"""
认证相关配置的安全校验测试（离线，P0 第 1 项）

覆盖：
- JWT_SECRET_KEY 缺失 / 空串 / 仍是旧固定默认值 → 校验失败，报错不含密钥内容
- get_settings() 这一"启动即失败"的把关点
- 合法密钥下 create_access_token + decode_access_token 往返成功、换密钥验签失败
- 首次初始化管理员：ADMIN_PASSWORD 缺失 / 弱默认值 → 失败；合法密码 → 创建成功且不写入日志
- 已有管理员 + 未配置 ADMIN_PASSWORD → 正常通过

约束（务必保持）：
- 不连数据库、不连 Redis、不调用任何外部模型接口：数据库会话用假替身 _FakeSession。
- 不使用 conftest.py 里的 shared_client 夹具（它会启动真实 lifespan 去连库）。
- 断言用的配置一律用 Settings(_env_file=None, ...) 显式构造，不读 backend/.env。
  本测试的定位是在 worktree 内离线运行，而 worktree 的 backend/ 下没有被跟踪的 .env。
- 断言与输出里不出现任何真实密钥/密码，只出现本文件里自己造的无意义假值。
"""
import logging
import os
from functools import partial

import pytest

# app.core.database / app.core.security / app.core.init_admin 在模块级调用 get_settings()，
# 所以导入前先塞一个"测试占位密钥"（纯假值，不是任何真实凭据），保证模块能正常导入。
# 这里用 setdefault：如果运行环境已经配了密钥，就不去覆盖它。
_TEST_JWT_SECRET = "offline-unit-test-jwt-secret-not-a-real-key"
os.environ.setdefault("JWT_SECRET_KEY", _TEST_JWT_SECRET)

from app.core import config as config_module  # noqa: E402

# 模块级 get_settings() 也必须禁用 dotenv，不能依赖工作区恰好没有 .env。
with pytest.MonkeyPatch.context() as _import_patch:
    _import_patch.setattr(
        config_module, "Settings",
        partial(config_module.Settings, _env_file=None, JWT_SECRET_KEY=_TEST_JWT_SECRET),
    )
    config_module.get_settings.cache_clear()
    config_module.get_settings()

from app.core import init_admin as init_admin_module  # noqa: E402
from app.core import security as security_module  # noqa: E402
from app.core.config import (  # noqa: E402
    LEGACY_ADMIN_PASSWORD,
    LEGACY_JWT_SECRET_KEY,
    InsecureConfigError,
    Settings,
    validate_first_admin_password,
    validate_jwt_secret_key,
)
from app.core.init_admin import init_admin_user  # noqa: E402
from app.core.security import (  # noqa: E402
    create_access_token,
    decode_access_token,
    verify_password,
)
from app.models.user import User, UserRole  # noqa: E402


def make_settings(**overrides) -> Settings:
    """显式构造 Settings，强制不读 backend/.env（那里可能有真实凭据）"""
    return Settings(_env_file=None, **overrides)


def settings_with(**attributes) -> Settings:
    """
    构造 Settings 后按属性覆盖

    用于模拟"配置项整个缺失（None）"这一类 pydantic 不接受 None 的场景，
    效果等同于配置里根本没有这一项。
    """
    settings = make_settings()
    for name, value in attributes.items():
        setattr(settings, name, value)
    return settings


# ==================== 数据库会话替身 ====================


class _FakeResult:
    """SQLAlchemy Result 的最小替身"""

    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _FakeSession:
    """
    AsyncSession 的最小替身

    只实现 init_admin_user 用到的 execute / add / flush，不连任何真实数据库。
    """

    def __init__(self, existing_admin=None):
        self.existing_admin = existing_admin
        self.added = []
        self.flush_count = 0

    async def execute(self, *_args, **_kwargs):
        return _FakeResult(self.existing_admin)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.flush_count += 1


# ==================== JWT 密钥校验 ====================


class TestJwtSecretKeyValidation:
    """JWT_SECRET_KEY 不可用时必须失败，且报错不能泄露密钥内容"""

    @pytest.mark.parametrize(
        "bad_value, label",
        [
            (None, "完全没有配置"),
            ("", "空串"),
            ("   ", "只有空白"),
            (LEGACY_JWT_SECRET_KEY, "仍是旧版本固定默认值"),
        ],
    )
    def test_rejects_unusable_secret(self, bad_value, label):
        """缺失 / 空串 / 旧默认值 → 抛 InsecureConfigError"""
        with pytest.raises(InsecureConfigError) as exc_info:
            validate_jwt_secret_key(bad_value)

        message = str(exc_info.value)
        assert "JWT_SECRET_KEY" in message, "报错要说明是哪个配置不对"
        assert "显式配置" in message, "报错要说明需要显式配置"
        # 报错不能出现密钥内容（连前缀都不许）
        assert LEGACY_JWT_SECRET_KEY not in message
        assert "rag-kb-qa" not in message

    def test_settings_default_is_no_longer_usable(self, monkeypatch):
        """不配置时 JWT_SECRET_KEY / ADMIN_PASSWORD 的默认值都是空的（不再有可用默认值）"""
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        settings = make_settings()
        assert settings.JWT_SECRET_KEY == ""
        assert settings.JWT_SECRET_KEY != LEGACY_JWT_SECRET_KEY
        assert settings.ADMIN_PASSWORD == ""
        assert settings.ADMIN_PASSWORD != LEGACY_ADMIN_PASSWORD
        with pytest.raises(InsecureConfigError):
            validate_jwt_secret_key(settings.JWT_SECRET_KEY)

    def test_normal_secret_passes(self):
        """合法密钥原样返回"""
        secret = "3c1f0a5b9e8d7c6b5a49382716050f4e3d2c1b0a9f8e7d6c5b4a39281706f5e4"
        assert validate_jwt_secret_key(secret) == secret

    def test_get_settings_fails_fast_on_bad_secret(self):
        """get_settings() 是启动把关点：密钥不可用时直接抛错（应用启动失败）"""
        config_module.get_settings.cache_clear()
        try:
            for bad_value in ("", LEGACY_JWT_SECRET_KEY):
                with pytest.MonkeyPatch.context() as mp:
                    # 把 Settings 换成"不读 .env、密钥固定为坏值"的构造器
                    mp.setattr(
                        config_module,
                        "Settings",
                        partial(
                            Settings, _env_file=None, JWT_SECRET_KEY=bad_value
                        ),
                    )
                    with pytest.raises(InsecureConfigError) as exc_info:
                        config_module.get_settings()
                    assert LEGACY_JWT_SECRET_KEY not in str(exc_info.value)
        finally:
            config_module.get_settings.cache_clear()


# ==================== JWT 签发与验签 ====================


class TestTokenRoundTrip:
    """合法配置下登录用的签发/验签链路能走通"""

    def test_create_and_decode_access_token(self, monkeypatch):
        secret = "unit-test-signing-secret-0a1b2c3d4e5f60718293a4b5c6d7e8f9"
        monkeypatch.setattr(
            security_module,
            "settings",
            make_settings(JWT_SECRET_KEY=secret, JWT_ACCESS_TOKEN_EXPIRE_MINUTES=5),
        )

        token = create_access_token({"user_id": 7, "username": "unit_tester", "role": "admin"})
        payload = decode_access_token(token)

        assert payload is not None
        assert payload["user_id"] == 7
        assert payload["username"] == "unit_tester"
        assert payload["role"] == "admin"

    def test_token_from_other_secret_is_rejected(self, monkeypatch):
        """换一把密钥后，旧令牌必须验签失败（证明密钥真的参与签名）"""
        monkeypatch.setattr(
            security_module,
            "settings",
            make_settings(JWT_SECRET_KEY="unit-test-signing-secret-aaa"),
        )
        token = create_access_token({"user_id": 1})

        monkeypatch.setattr(
            security_module,
            "settings",
            make_settings(JWT_SECRET_KEY="unit-test-signing-secret-bbb"),
        )
        assert decode_access_token(token) is None


# ==================== 首次管理员初始化 ====================


class TestFirstAdminPassword:
    """首次创建管理员：弱密码必须失败；已有管理员不受影响"""

    @pytest.mark.parametrize(
        "bad_value, label",
        [
            (None, "完全没有配置"),
            ("", "空串"),
            ("   ", "只有空白"),
            (LEGACY_ADMIN_PASSWORD, "仍是旧版本弱默认值"),
        ],
    )
    async def test_missing_or_weak_password_fails(self, monkeypatch, caplog, bad_value, label):
        """库里没有管理员 + 密码不可用 → 明确失败，不落库，日志不含密码"""
        monkeypatch.setattr(
            init_admin_module, "settings", settings_with(ADMIN_PASSWORD=bad_value)
        )
        db = _FakeSession(existing_admin=None)

        with caplog.at_level(logging.DEBUG):
            with pytest.raises(InsecureConfigError) as exc_info:
                await init_admin_user(db)

        message = str(exc_info.value)
        assert "ADMIN_PASSWORD" in message, "报错要说明是哪个配置不对"
        assert "首次创建管理员" in message, "报错要说明为什么失败"
        assert LEGACY_ADMIN_PASSWORD not in message
        assert db.added == [], "校验失败时不应向数据库写入管理员"
        assert LEGACY_ADMIN_PASSWORD not in caplog.text

    async def test_valid_password_creates_admin_without_leaking_it(self, monkeypatch, caplog):
        """无管理员 + 合法密码 → 创建成功；日志只记用户名，不记密码"""
        password = "Offline-Test-Strong-Pass-9x"
        monkeypatch.setattr(
            init_admin_module,
            "settings",
            make_settings(ADMIN_USERNAME="admin", ADMIN_PASSWORD=password),
        )
        db = _FakeSession(existing_admin=None)

        with caplog.at_level(logging.DEBUG):
            await init_admin_user(db)

        assert len(db.added) == 1
        created = db.added[0]
        assert created.username == "admin"
        assert created.role == UserRole.ADMIN
        assert created.password_hash != password, "库里只能存哈希"
        assert verify_password(password, created.password_hash)
        assert db.flush_count == 1

        # 日志里不能出现明文密码，也不能出现密码哈希
        assert password not in caplog.text
        assert created.password_hash not in caplog.text

    async def test_existing_admin_needs_no_password(self, monkeypatch):
        """已有管理员 + 未配置 ADMIN_PASSWORD → 正常通过（老部署不能因此起不来）"""
        monkeypatch.setattr(
            init_admin_module, "settings", make_settings(ADMIN_PASSWORD="")
        )
        existing = User(username="admin", password_hash="not-a-real-hash", role=UserRole.ADMIN)
        db = _FakeSession(existing_admin=existing)

        await init_admin_user(db)  # 不应抛异常

        assert db.added == []
        assert db.flush_count == 0

    @pytest.mark.parametrize("password", ["", "Offline-Test-Strong-Pass-9x"])
    async def test_existing_regular_user_is_configuration_conflict(self, monkeypatch, password):
        monkeypatch.setattr(
            init_admin_module, "settings", make_settings(ADMIN_PASSWORD=password)
        )
        existing = User(id=7, username="admin", password_hash="unchanged-hash", role=UserRole.USER)
        db = _FakeSession(existing_admin=existing)

        with pytest.raises(InsecureConfigError, match="ADMIN_USERNAME.*配置冲突"):
            await init_admin_user(db)

        assert db.existing_admin is existing
        assert (existing.id, existing.username, existing.password_hash, existing.role) == (
            7, "admin", "unchanged-hash", UserRole.USER,
        )
        assert db.added == []
        assert db.flush_count == 0


@pytest.mark.parametrize("debug", [None, True])
def test_debug_sql_hides_bound_parameters(monkeypatch, caplog, debug):
    """用实际应用引擎参数驱动 SQLite 替身，验证成功 SQL 和失败异常的参数隐藏。"""
    import runpy
    import sqlalchemy.ext.asyncio
    from pathlib import Path
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import StatementError
    from app.core import database

    options = {}

    def capture_engine(_url, **kwargs):
        options.update(kwargs)
        return database.engine

    monkeypatch.delenv("DEBUG", raising=False)
    if debug is True:
        monkeypatch.setenv("DEBUG", "true")
    settings = make_settings()
    assert settings.DEBUG is (debug is True)
    monkeypatch.setattr(config_module, "get_settings", lambda: settings)
    monkeypatch.setattr(sqlalchemy.ext.asyncio, "create_async_engine", capture_engine)
    runpy.run_path(str(Path(database.__file__)))
    assert options["echo"] is (debug is True)
    assert options.get("hide_parameters") is True

    engine = create_engine(
        "sqlite:///:memory:", echo=options["echo"], hide_parameters=options["hide_parameters"]
    )
    assert engine.echo is (debug is True)
    secret = "synthetic-password-hash-must-not-appear"
    try:
        with caplog.at_level(logging.INFO, logger="sqlalchemy.engine.Engine"):
            with engine.connect() as connection:
                assert connection.execute(text("SELECT :secret"), {"secret": secret}).scalar_one() == secret
                with pytest.raises(StatementError) as exc_info:
                    connection.execute(text("SELECT * FROM missing_table WHERE value = :secret"), {"secret": secret})
            logger = logging.getLogger("offline.sql.failure")
            logger.error(
                "SQL failed: %s", exc_info.value,
                exc_info=(type(exc_info.value), exc_info.value, exc_info.value.__traceback__),
            )

        assert "SELECT" in caplog.text
        assert "SQL parameters hidden" in caplog.text
        assert secret not in caplog.text
        assert secret not in str(exc_info.value)
        assert "SQL parameters hidden" in str(exc_info.value)
    finally:
        engine.dispose()


# ==================== 首次管理员密码校验函数 ====================


class TestAdminPasswordValidator:
    """validate_first_admin_password 的直接行为"""

    def test_rejects_legacy_default_without_echoing_it(self):
        with pytest.raises(InsecureConfigError) as exc_info:
            validate_first_admin_password(LEGACY_ADMIN_PASSWORD)
        assert LEGACY_ADMIN_PASSWORD not in str(exc_info.value)

    def test_accepts_strong_password(self):
        password = "Offline-Test-Strong-Pass-9x"
        assert validate_first_admin_password(password) == password