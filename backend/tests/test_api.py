import json
import re
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from app.config import Settings
from app.embeddings import DIMENSION
from app.main import create_app
from app.schemas import ChatRequest
from app.vector_store import COLLECTION
from fastapi.testclient import TestClient
from openai import OpenAI
from pydantic import SecretStr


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
def settings(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "rag.md").write_text("# Поиск\n## Индексация\nДанные о RAG.", encoding="utf-8")
    return Settings(
        _env_file=None,
        docs_dir=docs,
        qdrant_path=tmp_path / "db",
        score_threshold=0.8,
        openai_model="gpt-6.2-sol",
    )


@pytest.fixture
def encoder(monkeypatch):
    instance = FakeEncoder()
    monkeypatch.setattr("app.main.Embeddings", lambda cache: instance)
    return instance


def test_incremental_reindex_restart_and_delete(settings, encoder):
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


def test_failed_reindex_keeps_previous_revision_until_retry(settings, encoder):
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


def test_table_row_can_retrieve_the_entire_section(settings, encoder, monkeypatch):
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


def test_cors_question_validation_and_missing_key(settings, encoder):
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


def test_sol_responses_api_and_grounded_sources(settings, encoder, monkeypatch):
    calls = []
    answer = {"answer": "Данные о RAG.", "source_ids": [1, 1]}

    def respond(request):
        assert request.url.path == "/v1/responses"
        calls.append(json.loads(request.content))
        if len(calls) == 4:
            return httpx2.Response(429, json={"error": {"message": "provider details"}})
        return httpx2.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "model": "gpt-6.2-sol",
                "status": "completed",
                "created_at": 1,
                "output": [
                    {
                        "id": "msg_test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {"type": "output_text", "annotations": [], "text": json.dumps(answer)}
                        ],
                    }
                ],
            },
        )

    def openai_client(**kwargs):
        return OpenAI(
            api_key=kwargs["api_key"],
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
        )

    monkeypatch.setattr("app.main.OpenAI", openai_client)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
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
        assert call["model"] == "gpt-6.2-sol" and call["store"] is False
        assert call["text"]["format"]["type"] == "json_schema"
        data = json.loads(call["input"])
        assert data["history"] == history and data["question"] == "А RAG?"
        assert data["sources"][0]["text"] == "Данные о RAG."
        for ids in ([], [0]):
            answer["source_ids"] = ids
            assert client.post("/api/chat", json=payload).json() == out_of_scope
        error = client.post("/api/chat", json=payload)
        assert error.status_code == 503 and "provider details" not in error.text
