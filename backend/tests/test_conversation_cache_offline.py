"""会话答案缓存隔离与独立问答回归，不读 dotenv、不连接外部服务。"""
import json
import fnmatch
import hashlib
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core import config

with pytest.MonkeyPatch.context() as _import_patch:
    _import_patch.setattr(
        config, "Settings",
        partial(
            config.Settings, _env_file=None,
            JWT_SECRET_KEY="offline-conversation-synthetic-key",
            DB_HOST="offline.invalid", DB_PASSWORD="synthetic",
            REDIS_HOST="offline.invalid", LLM_API_KEY="synthetic",
            LLM_BASE_URL="https://offline.invalid", LLM_MODEL="synthetic",
            EMBEDDING_API_KEY="synthetic", RERANK_API_KEY="synthetic",
        ),
    )
    config.get_settings.cache_clear()
    config.get_settings()

from app.api import conversations, qa  # noqa: E402
from app.core.auth_deps import get_current_user  # noqa: E402
from app.core.database import get_db  # noqa: E402
from app.models.conversation import MessageRole  # noqa: E402
from app.services import cache_service, rag_pipeline  # noqa: E402

QUESTION = "那需要怎么办？"
CHUNKS = [{"chunk_id": 1, "document_id": 1, "filename": "synthetic.txt", "content": "合成参考资料"}]
CITATIONS = [{"index": 1, "filename": "synthetic.txt", "document_id": 1, "chunk_id": 1, "content_summary": "合成参考资料"}]


@pytest.fixture
async def isolated_qa(monkeypatch):
    histories = {
        1: [SimpleNamespace(role=MessageRole.USER, content="年假申请"),
            SimpleNamespace(role=MessageRole.ASSISTANT, content="年假规则")],
        2: [SimpleNamespace(role=MessageRole.USER, content="加班申请"),
            SimpleNamespace(role=MessageRole.ASSISTANT, content="加班规则")],
    }
    saved = []
    prompts = []
    db = SimpleNamespace(commit=AsyncMock())
    cache_read = AsyncMock(return_value={"answer": "预置共享答案", "citations": CITATIONS})
    cache_write = AsyncMock()
    for module in (cache_service, rag_pipeline, conversations):
        monkeypatch.setattr(module, "search_cache", cache_read, raising=False)
        monkeypatch.setattr(module, "save_to_cache", cache_write, raising=False)

    async def save_message(conversation_id, role, content, _db, citations=None):
        message = SimpleNamespace(id=100 + len(saved), role=role, content=content, citations=citations)
        histories[conversation_id].append(message)
        saved.append((conversation_id, message))
        return message

    async def get_history(conversation_id, _db):
        return list(histories[conversation_id])

    async def complete(**kwargs):
        prompts.append(kwargs["messages"])
        answer = kwargs["messages"][1]["content"] + "：独立回答"
        if kwargs.get("stream"):
            async def tokens():
                for token in (answer[:2], answer[2:]):
                    yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=token))])
            return tokens()
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))])

    async def standalone_tokens(**_kwargs):
        yield "独立问答"
        yield "生成答案"

    monkeypatch.setattr(conversations, "get_conversation_detail", AsyncMock(return_value=SimpleNamespace(title="已有标题")))
    monkeypatch.setattr(conversations, "save_message", save_message)
    monkeypatch.setattr(conversations, "get_conversation_history", get_history)
    monkeypatch.setattr(conversations, "get_client", lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))))
    monkeypatch.setattr(rag_pipeline, "rewrite_query", AsyncMock(return_value=QUESTION))
    monkeypatch.setattr(rag_pipeline, "hybrid_search", AsyncMock(return_value=CHUNKS))
    monkeypatch.setattr(rag_pipeline, "rerank", AsyncMock(return_value=CHUNKS))
    monkeypatch.setattr(rag_pipeline, "generate_answer", AsyncMock(return_value="独立问答生成答案"))
    monkeypatch.setattr(rag_pipeline, "generate_answer_stream", standalone_tokens)

    app = FastAPI()
    app.include_router(conversations.router)
    app.include_router(qa.router)

    async def offline_db():
        yield db

    app.dependency_overrides[get_db] = offline_db
    app.dependency_overrides[get_current_user] = lambda: {"user_id": 7, "username": "synthetic", "role": "user"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield SimpleNamespace(
            client=client, cache_read=cache_read, cache_write=cache_write,
            histories=histories, saved=saved, prompts=prompts, db=db,
        )


@pytest.mark.parametrize("mode", ["ask", "stream"])
@pytest.mark.parametrize("cached", [True, False])
async def test_conversations_keep_their_own_history_without_shared_cache(isolated_qa, mode, cached):
    state = isolated_qa
    if not cached:
        state.cache_read.return_value = None
    for conversation_id, context in ((1, "年假申请"), (2, "加班申请")):
        response = await state.client.post(
            f"/api/conversations/{conversation_id}/{mode}", json={"question": QUESTION}
        )
        assert response.status_code == 200
        answer = context + "：独立回答"
        if mode == "ask":
            assert response.json() == {"answer": answer, "citations": CITATIONS, "message_id": 101 + (conversation_id - 1) * 2}
        else:
            assert response.headers["content-type"].startswith("text/event-stream")
            assert response.headers["cache-control"] == "no-cache"
            first, rest = (
                json.dumps(answer[:2], ensure_ascii=False),
                json.dumps(answer[2:], ensure_ascii=False),
            )
            assert response.text.startswith(f"data: {first}\n\ndata: {rest}\n\n")
            assert "event: citations\ndata: " in response.text
            citation_event = response.text.split("event: citations\ndata: ", 1)[1].split("\n\n", 1)[0]
            assert json.loads(citation_event) == CITATIONS
            assert response.text.endswith("data: [DONE]\n\n")
        assert "预置共享答案" not in response.text
        assert state.histories[conversation_id][-1].content == answer
        assert state.histories[conversation_id][-2].content == QUESTION

    assert [messages[1]["content"] for messages in state.prompts] == ["年假申请", "加班申请"]
    assert [messages[2]["content"] for messages in state.prompts] == ["年假规则", "加班规则"]
    assert all(len(messages) == 4 and QUESTION in messages[-1]["content"] for messages in state.prompts)
    assert len(state.saved) == 4
    assert state.db.commit.await_count == 2
    state.cache_read.assert_not_awaited()
    state.cache_write.assert_not_awaited()


@pytest.mark.parametrize("cached", [True, False])
async def test_standalone_ask_keeps_cache_behavior(isolated_qa, cached):
    state = isolated_qa
    if not cached:
        state.cache_read.return_value = None
    response = await state.client.post("/api/qa/ask", json={"question": QUESTION})
    assert response.status_code == 200
    assert response.json()["answer"] == ("预置共享答案" if cached else "独立问答生成答案")
    assert response.json()["from_cache"] is cached
    assert response.json()["citations"] == CITATIONS
    state.cache_read.assert_awaited_once_with(QUESTION)
    if cached:
        state.cache_write.assert_not_awaited()
    else:
        state.cache_write.assert_awaited_once_with(QUESTION, "独立问答生成答案", CITATIONS)


async def test_standalone_stream_keeps_cache_write(isolated_qa):
    state = isolated_qa
    response = await state.client.post("/api/qa/stream", json={"question": QUESTION})
    assert response.status_code == 200
    assert "event: citations\ndata: " in response.text
    assert 'data: "独立问答"\n\ndata: "生成答案"\n\n' in response.text
    assert response.text.endswith("data: [DONE]\n\n")
    state.cache_read.assert_not_awaited()
    state.cache_write.assert_awaited_once_with(QUESTION, "独立问答生成答案", CITATIONS)


@pytest.fixture
def namespace_cache(monkeypatch):
    """仅模拟 Redis 键空间，执行实际缓存服务，绝不连接 Redis。"""
    legacy_key = "rag:cache:" + hashlib.md5(QUESTION.encode()).hexdigest()
    legacy_entry = json.dumps({
        "question": QUESTION, "answer": "历史会话私有答案",
        "citations": [], "embedding": [1.0, 0.0],
    })
    entries = {legacy_key: legacy_entry}

    def setex(key, _ttl, value):
        entries[key] = value

    def delete(*keys):
        for key in keys:
            del entries[key]

    redis = SimpleNamespace(
        keys=AsyncMock(side_effect=lambda pattern: [key for key in entries if fnmatch.fnmatchcase(key, pattern)]),
        get=AsyncMock(side_effect=entries.get),
        setex=AsyncMock(side_effect=setex),
        delete=AsyncMock(side_effect=delete),
    )
    monkeypatch.setattr(cache_service, "_get_redis", AsyncMock(return_value=redis))
    monkeypatch.setattr(cache_service, "embed_texts", AsyncMock(return_value=[[1.0, 0.0]]))
    return SimpleNamespace(redis=redis, entries=entries, legacy_key=legacy_key, legacy_entry=legacy_entry)


@pytest.mark.parametrize("new_embedding", [None, [0.0, 1.0]])
async def test_legacy_answers_are_invisible_without_fallback(namespace_cache, new_embedding):
    state = namespace_cache
    if new_embedding is not None:
        state.entries["rag:qa:cache:v2:unrelated"] = json.dumps({
            "question": "无关问题", "answer": "无关答案", "citations": [], "embedding": new_embedding,
        })
    assert await cache_service.search_cache(QUESTION) is None
    state.redis.keys.assert_awaited_once_with("rag:qa:cache:v2:*")
    assert all(call.args[0].startswith("rag:qa:cache:v2:") for call in state.redis.get.await_args_list)
    assert state.entries[state.legacy_key] == state.legacy_entry
    state.redis.setex.assert_not_awaited()
    state.redis.delete.assert_not_awaited()


async def test_new_namespace_write_and_semantic_read(namespace_cache):
    state = namespace_cache
    await cache_service.save_to_cache(QUESTION, "新的独立问答答案", CITATIONS)
    new_key = "rag:qa:cache:v2:" + hashlib.md5(QUESTION.encode()).hexdigest()
    args = state.redis.setex.await_args.args
    assert args[:2] == (new_key, cache_service.CACHE_TTL_SECONDS)
    assert json.loads(args[2])["answer"] == "新的独立问答答案"
    # 查询文本不同，向量相同，验证语义扫描只检索新命名空间。
    assert await cache_service.search_cache("同义的合成追问") == {
        "question": QUESTION, "answer": "新的独立问答答案", "citations": CITATIONS,
    }
    state.redis.keys.assert_awaited_once_with("rag:qa:cache:v2:*")
    state.redis.get.assert_awaited_once_with(new_key)
    assert state.entries[state.legacy_key] == state.legacy_entry
    state.redis.delete.assert_not_awaited()


async def test_clear_cache_is_scoped_to_new_namespace_in_fake_redis(namespace_cache):
    state = namespace_cache
    new_key = "rag:qa:cache:v2:synthetic"
    state.entries[new_key] = "synthetic"
    assert await cache_service.clear_cache() == 1
    state.redis.keys.assert_awaited_once_with("rag:qa:cache:v2:*")
    state.redis.delete.assert_awaited_once_with(new_key)
    assert state.entries == {state.legacy_key: state.legacy_entry}
