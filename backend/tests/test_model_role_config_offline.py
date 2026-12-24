"""按角色命名的模型配置：用合成值验证加载和请求参数，不读 dotenv、不访问真实模型服务。"""
from functools import partial
from types import SimpleNamespace

import httpx
import pytest

from app.core import config
from app.core.errors import ExternalServiceError

# 服务模块导入时会读取配置，先换成不读 .env 的合成配置
with pytest.MonkeyPatch.context() as _import_patch:
    _import_patch.setattr(
        config, "Settings",
        partial(config.Settings, _env_file=None, JWT_SECRET_KEY="offline-model-role-synthetic-key"),
    )
    config.get_settings.cache_clear()
    from app.services import embedding_service, llm_service, rerank_service  # noqa: E402
config.get_settings.cache_clear()

SECRET = "sk-synthetic-must-not-leak"
ROLE_ENV = {
    "LLM_API_KEY": SECRET, "LLM_BASE_URL": "https://llm.offline.invalid/v1", "LLM_MODEL": "llm-x",
    "EMBEDDING_API_KEY": SECRET + "-emb", "EMBEDDING_BASE_URL": "https://emb.offline.invalid/embeddings",
    "EMBEDDING_MODEL": "emb-x",
    "RERANK_API_KEY": SECRET + "-rr", "RERANK_BASE_URL": "https://rr.offline.invalid/rerank",
    "RERANK_MODEL": "rr-x",
}


@pytest.fixture
def role_settings(monkeypatch):
    for name, value in ROLE_ENV.items():
        monkeypatch.setenv(name, value)
    s = config.Settings(_env_file=None, VECTOR_DIMENSION=3)
    for mod in (embedding_service, rerank_service, llm_service):
        monkeypatch.setattr(mod, "settings", s)
    return s


def test_settings_load_role_names(role_settings):
    for name, value in ROLE_ENV.items():
        assert getattr(role_settings, name) == value


@pytest.fixture
def captured(monkeypatch):
    calls = []

    async def fake_post(self, url, json=None, headers=None):
        calls.append(SimpleNamespace(url=url, json=json, headers=headers))
        if "emb" in url:
            body = {"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]}
        else:
            body = {"results": [{"index": 0, "relevance_score": 0.9}]}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    return calls


async def test_embedding_request_uses_role_config(role_settings, captured):
    assert await embedding_service.embed_texts(["hi"]) == [[0.1, 0.2, 0.3]]
    call = captured[0]
    assert call.url == ROLE_ENV["EMBEDDING_BASE_URL"]
    assert call.headers["Authorization"] == f"Bearer {ROLE_ENV['EMBEDDING_API_KEY']}"
    assert call.json["model"] == "emb-x"
    # embedding 请求不再传 dimensions 参数（部分 embedding 后端不支持该字段），
    # 维度一致性改由数据库 pgvector 列定义（VECTOR_DIMENSION）保证
    assert "dimensions" not in call.json


async def test_rerank_request_uses_role_config(role_settings, captured):
    out = await rerank_service.rerank("q", [{"content": "doc"}], top_k=1)
    assert out[0]["rerank_score"] == 0.9
    call = captured[0]
    assert call.url == ROLE_ENV["RERANK_BASE_URL"]
    assert call.headers["Authorization"] == f"Bearer {ROLE_ENV['RERANK_API_KEY']}"
    assert call.json["query"] == "q" and call.json["documents"] == ["doc"] and call.json["top_n"] == 1
    assert call.json["model"] == "rr-x"


def test_llm_client_uses_role_config(role_settings):
    client = llm_service.get_client()
    assert client.api_key == SECRET
    assert str(client.base_url).rstrip("/") == ROLE_ENV["LLM_BASE_URL"]


@pytest.mark.parametrize("role, call", [
    ("EMBEDDING", lambda: embedding_service.embed_texts(["hi"])),
    ("RERANK", lambda: rerank_service.rerank("q", [{"content": "doc"}])),
])
async def test_missing_key_names_role_without_leaking(role_settings, monkeypatch, role, call):
    monkeypatch.setattr(role_settings, f"{role}_API_KEY", "")
    with pytest.raises(ExternalServiceError) as exc:
        await call()
    assert f"{role}_API_KEY" in str(exc.value) and SECRET not in str(exc.value)


def test_llm_missing_config_names_role_without_leaking(role_settings, monkeypatch):
    monkeypatch.setattr(role_settings, "LLM_MODEL", "")
    with pytest.raises(ExternalServiceError) as exc:
        llm_service.get_client()
    assert "LLM_MODEL" in str(exc.value) and SECRET not in str(exc.value)
