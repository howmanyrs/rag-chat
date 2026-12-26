import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from app.config import Settings
from app.embeddings import DIMENSION
from app.schemas import ChatRequest
from app.vector_store import COLLECTION
from fastapi.testclient import TestClient
from openai import OpenAI
from pydantic import SecretStr, ValidationError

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


def chat_completion_response(content, *, model="gpt-4.1-mini", finish_reason="stop"):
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
                    "message": {
                        "role": "assistant",
                        "content": content,
                    },
                }
            ],
        },
    )


def test_chat_completions_api_and_grounded_sources(settings, create_app, monkeypatch):
    calls = []
    answer = {"answer": "Данные о RAG.", "source_ids": [1, 1]}

    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        calls.append(json.loads(request.content))
        if len(calls) == 4:
            return httpx2.Response(429, json={"error": {"message": "provider details"}})
        return chat_completion_response(json.dumps(answer, ensure_ascii=False))

    def openai_client(**kwargs):
        kwargs["max_retries"] = 0
        return OpenAI(
            **kwargs,
            http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
        )

    monkeypatch.setattr("app.main.OpenAI", openai_client)
    settings = settings.model_copy(update={"openai_api_key": SecretStr("test-key")})
    with TestClient(create_app(settings)) as client:
        out_of_scope = client.post("/api/chat", json={"question": "Погода?"}).json()
        assert out_of_scope["sources"] == [] and not out_of_scope["has_context"]
        assert not calls
        history = [{"role": "user", "content": "Как устроен поиск?"}]
        payload = {"question": "  А RAG? ", "history": history}
        response = client.post("/api/chat", json=payload)
        assert response.json() == {
            "answer": "Данные о RAG.",
            "has_context": True,
            "sources": [
                {"title": "Поиск", "section": "Индексация", "url": "/rag#индексация", "score": 1.0}
            ],
        }
        call = calls[0]
        assert call["model"] == "gpt-4.1-mini"
        assert not {"reasoning", "store", "max_output_tokens", "response_format"} & call.keys()
        assert [message["role"] for message in call["messages"]] == ["system", "user"]
        assert '"answer"' in call["messages"][0]["content"]
        assert '"source_ids"' in call["messages"][0]["content"]
        data = json.loads(call["messages"][1]["content"])
        assert data["history"] == history and data["question"] == "А RAG?"
        assert data["sources"][0]["id"] == 1 and data["sources"][0]["text"] == "Данные о RAG."
        for ids in ([], [0]):
            answer["source_ids"] = ids
            assert client.post("/api/chat", json=payload).json() == out_of_scope
        error = client.post("/api/chat", json=payload)
        assert error.status_code == 503 and "provider details" not in error.text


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

    def openai_client(**kwargs):
        kwargs["max_retries"] = 0
        return OpenAI(
            **kwargs,
            http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
        )

    monkeypatch.setattr("app.main.OpenAI", openai_client)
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
