import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from app.config import Settings
from app.embeddings import DIMENSION
from app.llm import no_context
from app.schemas import ChatRequest
from app.vector_store import COLLECTION
from fastapi.testclient import TestClient
from openai import OpenAI
from pydantic import AnyHttpUrl, SecretStr, ValidationError

OPENAI_ENV = ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL")


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in OPENAI_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def openai_env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "OPENAI_API_KEY=file-key\n"
        "OPENAI_BASE_URL=https://openrouter.ai/api/v1\n"
        "OPENAI_MODEL=provider/model\n",
        encoding="utf-8",
    )
    return path


def test_settings_read_env_file_without_export(openai_env_file):
    settings = Settings(_env_file=openai_env_file)
    assert isinstance(settings.openai_api_key, SecretStr)
    assert settings.openai_api_key.get_secret_value() == "file-key"
    assert str(settings.openai_base_url) == "https://openrouter.ai/api/v1"
    assert settings.openai_model == "provider/model"
    assert all(name not in os.environ for name in OPENAI_ENV)


def test_settings_environment_overrides_file(openai_env_file, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "process-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:8080/custom/api/")
    monkeypatch.setenv("OPENAI_MODEL", "local-model")
    settings = Settings(_env_file=openai_env_file)
    assert settings.openai_api_key.get_secret_value() == "process-key"
    assert str(settings.openai_base_url) == "http://localhost:8080/custom/api/"
    assert settings.openai_model == "local-model"


def test_settings_default_and_empty_base_url(tmp_path, monkeypatch):
    assert Settings().openai_base_url is None
    path = tmp_path / ".env"
    path.write_text("OPENAI_BASE_URL=\n", encoding="utf-8")
    assert Settings(_env_file=path).openai_base_url is None
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    assert Settings().openai_base_url is None


@pytest.mark.parametrize("url", ["/api/v1", "ftp://example.org", "https://", "http:/host"])
def test_settings_reject_invalid_base_url(monkeypatch, url):
    monkeypatch.setenv("OPENAI_BASE_URL", url)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert exc.value.errors()[0]["loc"] == ("openai_base_url",)


class FakeEncoder:
    """Deterministic vectors keep the HTTP and local Qdrant tests offline."""

    def __init__(self):
        self.encoded = []

    def offsets(self, text):
        return [match.span() for match in re.finditer(r"\S+", text)]

    def query(self, text):
        return [1.0 if "RAG" in text else -1.0] + [0.0] * (DIMENSION - 1)

    def passages(self, texts):
        self.encoded.extend(texts)
        return [self.query(text) for text in texts]


@pytest.fixture
def settings(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "rag.md").write_text("# Поиск\n## Индексация\nДанные о RAG.", encoding="utf-8")
    return Settings(
        docs_dir=docs,
        qdrant_path=tmp_path / "db",
        score_threshold=0.8,
    )


@pytest.fixture
def encoder():
    return FakeEncoder()


@pytest.fixture
def create_app(monkeypatch, encoder):
    # app.main constructs Settings() at import time, after isolate_settings runs.
    from app import main

    monkeypatch.setattr(main, "Embeddings", lambda cache: encoder)
    return main.create_app


def test_incremental_reindex_restart_and_delete(settings, encoder, create_app):
    with TestClient(create_app(settings)) as client:
        stats = client.get("/api/stats").json()
        assert stats["backend"] == "rag" and stats["status"] == "ok"
        assert stats["total_articles"] == stats["total_chunks"] == 1
        assert stats["last_indexed_at"].endswith("Z")
        page = settings.docs_dir / "another.md"
        page.write_text("# Ещё\nПервый раздел.\n## Заголовок\nВторой раздел.", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: client.post("/api/reindex").json(), range(2)))
        assert sorted(result["updated_files"] for result in results) == [0, 1]
        assert len(encoder.encoded) == 3

    with TestClient(create_app(settings)) as client:
        assert len(encoder.encoded) == 3
        page.write_text("# Заменённая статья\nНовая версия.", encoding="utf-8")
        (settings.docs_dir / "rag.md").unlink()
        assert client.post("/api/reindex").json() == {
            "status": "ok",
            "updated_files": 1,
            "total_articles": 1,
            "total_chunks": 1,
        }
        assert len(encoder.encoded) == 4
        index = client.app.state.index
        assert index.client.count(COLLECTION).count == 1
        assert not index.search("RAG")
        page.unlink()
        assert client.post("/api/reindex").json()["updated_files"] == 0
        assert index.client.count(COLLECTION).count == 0
        assert client.post("/api/chat", json={"question": "RAG"}).json()["has_context"] is False


def test_failed_reindex_keeps_previous_revision_until_retry(settings, create_app):
    with TestClient(create_app(settings)) as client:
        index = client.app.state.index
        (settings.docs_dir / "rag.md").write_text("# RAG\nНовая версия.", encoding="utf-8")
        broken = settings.docs_dir / "z.md"
        broken.write_bytes(b"\xff")
        assert client.post("/api/reindex").status_code == 503
        assert client.get("/api/stats").json()["status"] == "error"
        assert [hit.text for hit in index.search("RAG")] == ["Данные о RAG."]
        broken.unlink()
        assert client.post("/api/reindex").json()["updated_files"] == 1
        assert index.client.count(COLLECTION).count == 1
        assert [hit.text for hit in index.search("RAG")] == ["Новая версия."]


def test_table_row_can_retrieve_the_entire_section(settings, encoder, create_app, monkeypatch):
    table = (
        "| Система | Лицензия |\n| --- | --- |\n| Qdrant | Apache 2.0 |\n| Milvus | Apache 2.0 |"
    )
    (settings.docs_dir / "rag.md").write_text(f"# Обзор\n## СУБД\n{table}", encoding="utf-8")

    def embed(text):
        # Only the matching table row is close to the query vector.
        relevant = text.startswith("| Qdrant") or text == "Что такое Qdrant?"
        return [1.0 if relevant else -1.0] + [0.0] * (DIMENSION - 1)

    monkeypatch.setattr(encoder, "query", embed)
    with TestClient(create_app(settings)) as client:
        matches = client.app.state.index.search("Что такое Qdrant?")
        assert len(matches) == 1
        assert matches[0].source.url == "/rag#субд"
        assert matches[0].text == table


def test_follow_up_uses_previous_topic_only_for_related_questions():
    history = [
        {"role": "user", "content": "Что такое RAG?"},
        {"role": "assistant", "content": "Это метод поиска."},
    ]
    follow_up = ChatRequest(question="Как он работает?", history=history)
    assert follow_up.search_query() == "Как он работает?\nЧто такое RAG?"
    unrelated = ChatRequest(question="Какая погода?", history=history)
    assert unrelated.search_query() == unrelated.question


def test_cors_question_validation_and_missing_key(settings, create_app):
    with TestClient(create_app(settings)) as client:
        for host in ("localhost", "127.0.0.1"):
            for port in (5173, 8080):
                origin = f"http://{host}:{port}"
                response = client.options(
                    "/api/chat",
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": "Content-Type",
                    },
                )
                assert response.headers["access-control-allow-origin"] == origin
        for payload in (
            {},
            {"question": "  "},
            {"question": "я" * 2001},
            {"question": "RAG", "history": [{"role": "system", "content": "x"}]},
        ):
            response = client.post("/api/chat", json=payload)
            assert response.status_code == 422 and isinstance(response.json()["detail"], str)
        response = client.post("/api/chat", json={"question": " " + "я" * 2000 + " "})
        assert response.status_code == 200 and not response.json()["has_context"]
        response = client.post("/api/chat", json={"question": "RAG"})
        assert response.status_code == 503 and "OPENAI_API_KEY" in response.json()["detail"]


def chat_completion_response(
    content, *, model="gpt-6-luna", finish_reason="stop", refusal=None
):
    message = {"role": "assistant", "content": content}
    if refusal is not None:
        message["refusal"] = refusal
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl_test",
            "object": "chat.completion",
            "created": 1,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish_reason,
                    "message": message,
                }
            ],
        },
    )


def mock_openai_transport(monkeypatch, respond):
    def openai_client(**kwargs):
        kwargs["max_retries"] = 0
        return OpenAI(
            **kwargs,
            http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
        )

    monkeypatch.setattr("app.main.OpenAI", openai_client)


def test_chat_completions_api_and_grounded_sources(settings, create_app, monkeypatch):
    calls = []

    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        calls.append(json.loads(request.content))
        return chat_completion_response(
            json.dumps({"answer": "Данные о RAG.", "source_ids": [1, 1]}, ensure_ascii=False)
        )

    mock_openai_transport(monkeypatch, respond)
    settings = settings.model_copy(update={"openai_api_key": SecretStr("test-key")})
    with TestClient(create_app(settings)) as client:
        out_of_scope = client.post("/api/chat", json={"question": "Погода?"}).json()
        assert out_of_scope == no_context().model_dump()
        assert not calls
        history = [{"role": "user", "content": "Как устроен поиск?"}]
        payload = {"question": "  А RAG? ", "history": history}
        response = client.post("/api/chat", json=payload)
        assert response.status_code == 200
        assert response.json() == {
            "answer": "Данные о RAG.",
            "has_context": True,
            "sources": [
                {"title": "Поиск", "section": "Индексация", "url": "/rag#индексация", "score": 1.0}
            ],
        }
        assert len(calls) == 1
        call = calls[0]
        assert call["model"] == "gpt-6-luna"
        assert not {"reasoning", "store", "max_output_tokens", "response_format"} & call.keys()
        assert [message["role"] for message in call["messages"]] == ["system", "user"]
        assert '"answer"' in call["messages"][0]["content"]
        assert '"source_ids"' in call["messages"][0]["content"]
        data = json.loads(call["messages"][1]["content"])
        assert data["history"] == history and data["question"] == "А RAG?"
        assert data["sources"][0]["id"] == 1 and data["sources"][0]["text"] == "Данные о RAG."


def test_chat_completions_uses_openrouter_base_url_from_env_file(
    tmp_path, openai_env_file, create_app, monkeypatch
):
    assert "OPENAI_BASE_URL" not in os.environ
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "rag.md").write_text("# Поиск\n## Индексация\nДанные о RAG.", encoding="utf-8")
    calls = []

    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer file-key"
        body = json.loads(request.content)
        calls.append(body)
        return chat_completion_response(
            json.dumps({"answer": "Ответ через OpenRouter.", "source_ids": [1]}, ensure_ascii=False),
            model=body["model"],
        )

    mock_openai_transport(monkeypatch, respond)
    file_settings = Settings(
        _env_file=openai_env_file,
        docs_dir=docs,
        qdrant_path=tmp_path / "db",
        score_threshold=0.8,
    )
    with TestClient(create_app(file_settings)) as client:
        response = client.post("/api/chat", json={"question": "RAG"})
        assert response.status_code == 200
        assert response.json() == {
            "answer": "Ответ через OpenRouter.",
            "has_context": True,
            "sources": [
                {"title": "Поиск", "section": "Индексация", "url": "/rag#индексация", "score": 1.0}
            ],
        }
    assert len(calls) == 1
    assert calls[0]["model"] == "provider/model"
    assert [message["role"] for message in calls[0]["messages"]] == ["system", "user"]


@pytest.mark.parametrize(
    ("base_url", "expected_url"),
    [
        (
            "https://proxy.example.com/custom/api/v1",
            "https://proxy.example.com/custom/api/v1/chat/completions",
        ),
        (
            "https://proxy.example.com/custom/api/v1/",
            "https://proxy.example.com/custom/api/v1/chat/completions",
        ),
        (
            "http://localhost:11434/v1",
            "http://localhost:11434/v1/chat/completions",
        ),
        (
            "http://localhost:11434/v1/",
            "http://localhost:11434/v1/chat/completions",
        ),
    ],
)
def test_custom_base_url_preserves_path_prefix_and_model(
    settings, create_app, monkeypatch, base_url, expected_url
):
    model_name = "org/custom-model:free"
    seen = []

    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == expected_url
        assert request.headers["authorization"] == "Bearer custom-key"
        body = json.loads(request.content)
        seen.append(body)
        return chat_completion_response(
            json.dumps({"answer": "Ответ с прокси.", "source_ids": [1]}, ensure_ascii=False),
            model=body["model"],
        )

    mock_openai_transport(monkeypatch, respond)
    custom_settings = settings.model_copy(
        update={
            "openai_api_key": SecretStr("custom-key"),
            "openai_base_url": AnyHttpUrl(base_url),
            "openai_model": model_name,
        }
    )
    with TestClient(create_app(custom_settings)) as client:
        response = client.post("/api/chat", json={"question": "RAG"})
        assert response.status_code == 200
        assert response.json()["has_context"] is True
    assert len(seen) == 1
    assert seen[0]["model"] == model_name


def test_no_matching_articles_skips_llm_with_and_without_key(settings, create_app, monkeypatch):
    calls = []

    def respond(request):
        calls.append(request)
        return chat_completion_response('{"answer":"unexpected","source_ids":[1]}')

    mock_openai_transport(monkeypatch, respond)
    with_key = settings.model_copy(update={"openai_api_key": SecretStr("test-key")})
    for current in (settings, with_key):
        with TestClient(create_app(current)) as client:
            response = client.post("/api/chat", json={"question": "Погода сегодня?"})
            assert response.status_code == 200
            assert response.json() == no_context().model_dump()
    assert calls == []


def test_missing_key_allows_stats_and_reindex_but_returns_503_on_match(settings, create_app):
    with TestClient(create_app(settings)) as client:
        stats = client.get("/api/stats")
        assert stats.status_code == 200
        assert stats.json()["status"] == "ok"
        assert stats.json()["backend"] == "rag"

        reindex = client.post("/api/reindex")
        assert reindex.status_code == 200
        assert reindex.json()["status"] == "ok"

        chat = client.post("/api/chat", json={"question": "RAG"})
        assert chat.status_code == 503
        assert "OPENAI_API_KEY" in chat.json()["detail"]


def test_multiple_passages_deduplicate_urls_in_order_and_limit_history(
    tmp_path, create_app, monkeypatch
):
    docs = tmp_path / "docs"
    docs.mkdir()
    long_section = " ".join(f"RAG_{i}" for i in range(450))
    (docs / "rag.md").write_text(
        f"# Поиск\n## Индексация\n{long_section}\n## Архитектура\nRAG архитектура.",
        encoding="utf-8",
    )
    (docs / "guide.md").write_text(
        "# Руководство\n## Практика\nRAG практика.",
        encoding="utf-8",
    )
    captured = []

    def respond(request):
        body = json.loads(request.content)
        data = json.loads(body["messages"][1]["content"])
        captured.append(data)
        index_ids = [item["id"] for item in data["sources"] if item["section"] == "Индексация"]
        guide_ids = [item["id"] for item in data["sources"] if item["section"] == "Практика"]
        assert len(index_ids) == 2
        assert len(guide_ids) == 1
        answer_payload = {
            "answer": "  Сводный ответ по RAG.  ",
            "source_ids": [guide_ids[0], index_ids[0], index_ids[1], guide_ids[0]],
        }
        return chat_completion_response(json.dumps(answer_payload, ensure_ascii=False))

    mock_openai_transport(monkeypatch, respond)
    app_settings = Settings(
        docs_dir=docs,
        qdrant_path=tmp_path / "db",
        score_threshold=0.8,
        openai_api_key=SecretStr("test-key"),
    )
    long_message = "а" * 2500
    history = [
        {"role": "user", "content": "Старый вопрос 1"},
        {"role": "assistant", "content": "Старый ответ 1"},
        {"role": "user", "content": "Вопрос 2"},
        {"role": "assistant", "content": long_message},
        {"role": "user", "content": "Вопрос 3"},
        {"role": "assistant", "content": "Ответ 3"},
        {"role": "user", "content": "Вопрос 4"},
        {"role": "assistant", "content": "Ответ 4"},
    ]
    with TestClient(create_app(app_settings)) as client:
        response = client.post("/api/chat", json={"question": "RAG", "history": history})
        assert response.status_code == 200
        body = response.json()
        assert body["has_context"] is True
        assert body["answer"] == "Сводный ответ по RAG."
        assert [source["url"] for source in body["sources"]] == [
            "/guide#практика",
            "/rag#индексация",
        ]
    assert len(captured) == 1
    sent_history = captured[0]["history"]
    assert len(sent_history) == 6
    assert sent_history[0] == {"role": "user", "content": "Вопрос 2"}
    assert sent_history[1] == {"role": "assistant", "content": "а" * 2000}
    assert sent_history[-1] == {"role": "assistant", "content": "Ответ 4"}


@pytest.mark.parametrize(
    "payload",
    [
        {"answer": "   \n\t ", "source_ids": [1]},
        {"answer": "Данные о RAG.", "source_ids": []},
        {"answer": "Данные о RAG.", "source_ids": [0]},
        {"answer": "Данные о RAG.", "source_ids": [-1]},
        {"answer": "Данные о RAG.", "source_ids": [2]},
        {"answer": "Данные о RAG.", "source_ids": [1, 2]},
        {"answer": "Данные о RAG.", "source_ids": [1, 0]},
        {"answer": "Данные о RAG.", "source_ids": [1, -1]},
    ],
)
def test_ungrounded_or_out_of_range_citations_return_no_context(
    settings, create_app, monkeypatch, payload
):
    def respond(request):
        return chat_completion_response(json.dumps(payload, ensure_ascii=False))

    mock_openai_transport(monkeypatch, respond)
    with_key = settings.model_copy(update={"openai_api_key": SecretStr("test-key")})
    with TestClient(create_app(with_key)) as client:
        response = client.post("/api/chat", json={"question": "RAG"})
        assert response.status_code == 200
        assert response.json() == no_context().model_dump()


@pytest.mark.parametrize(
    "make_response",
    [
        pytest.param(
            lambda: httpx2.Response(
                200,
                json={
                    "id": "chatcmpl_test",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "gpt-6-luna",
                    "choices": [],
                },
            ),
            id="empty-choices",
        ),
        pytest.param(
            lambda: httpx2.Response(
                200,
                json={
                    "id": "chatcmpl_test",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "gpt-6-luna",
                },
            ),
            id="missing-choices",
        ),
        pytest.param(lambda: chat_completion_response(""), id="empty-content"),
        pytest.param(lambda: chat_completion_response("   \n "), id="whitespace-content"),
        pytest.param(lambda: chat_completion_response(None), id="null-content"),
        pytest.param(
            lambda: chat_completion_response(
                '{"answer":"Данные о RAG.","source_ids":[1]}',
                finish_reason="length",
            ),
            id="finish-reason-length",
        ),
        pytest.param(
            lambda: chat_completion_response(None, refusal="Отказ модели"),
            id="refusal-null-content",
        ),
        pytest.param(
            lambda: chat_completion_response(
                '{"answer":"Данные о RAG.","source_ids":[1]}',
                refusal="Отказ модели",
            ),
            id="refusal-with-content",
        ),
        pytest.param(
            lambda: chat_completion_response("Обычный текст вместо JSON"),
            id="invalid-json",
        ),
        pytest.param(
            lambda: chat_completion_response('```json\n{"answer":"RAG","source_ids":[1]}\n```'),
            id="markdown-fenced-json",
        ),
        pytest.param(
            lambda: chat_completion_response('{"answer":"Данные о RAG."}'),
            id="missing-source-ids",
        ),
        pytest.param(
            lambda: chat_completion_response('{"source_ids":[1]}'),
            id="missing-answer",
        ),
        pytest.param(
            lambda: chat_completion_response('{"answer":"Данные о RAG.","source_ids":["1"]}'),
            id="string-source-id",
        ),
        pytest.param(
            lambda: chat_completion_response('{"answer":"Данные о RAG.","source_ids":[true]}'),
            id="bool-source-id",
        ),
    ],
)
def test_invalid_completion_payloads_return_503(settings, create_app, monkeypatch, make_response):
    mock_openai_transport(monkeypatch, lambda request: make_response())
    with_key = settings.model_copy(update={"openai_api_key": SecretStr("test-key")})
    with TestClient(create_app(with_key)) as client:
        response = client.post("/api/chat", json={"question": "RAG"})
        assert response.status_code == 503
        detail = response.json()["detail"]
        assert isinstance(detail, str) and detail.strip()


@pytest.mark.parametrize(
    "make_failure",
    [
        pytest.param(
            lambda key, msg: httpx2.Response(
                401, json={"error": {"message": f"Unauthorized {key}: {msg}"}}
            ),
            id="http-401",
        ),
        pytest.param(
            lambda key, msg: httpx2.Response(
                429, json={"error": {"message": f"Rate limit {key}: {msg}"}}
            ),
            id="http-429",
        ),
        pytest.param(
            lambda key, msg: httpx2.Response(
                500, json={"error": {"message": f"Upstream {key}: {msg}"}}
            ),
            id="http-500",
        ),
        pytest.param(
            lambda key, msg: httpx2.Response(502, text=f"Bad gateway {key}: {msg}"),
            id="http-502",
        ),
        pytest.param(
            lambda key, msg: (_ for _ in ()).throw(
                httpx2.ReadTimeout(f"Timed out with {key}: {msg}")
            ),
            id="timeout",
        ),
    ],
)
def test_provider_errors_return_503_without_leaking_key_or_raw_message(
    settings, create_app, monkeypatch, caplog, make_failure
):
    secret_key = "sk-super-secret-leak-check-key"
    raw_message = "raw-provider-internal-error-details"

    mock_openai_transport(monkeypatch, lambda request: make_failure(secret_key, raw_message))
    with_key = settings.model_copy(update={"openai_api_key": SecretStr(secret_key)})
    with caplog.at_level(logging.INFO):
        with TestClient(create_app(with_key)) as client:
            response = client.post("/api/chat", json={"question": "RAG"})
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert isinstance(detail, str) and detail.strip()
    assert "Ошибка сервиса генерации:" in caplog.text
    assert secret_key not in response.text
    assert raw_message not in response.text
    assert secret_key not in caplog.text
    assert raw_message not in caplog.text
