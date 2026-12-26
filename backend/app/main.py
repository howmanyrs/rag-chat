import logging
from contextlib import ExitStack, asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from openai import OpenAI
from qdrant_client import QdrantClient

from .config import Settings
from .embeddings import Embeddings
from .llm import GenerationError, generate
from .schemas import ChatRequest, ChatResponse, ReindexResponse, StatsResponse
from .vector_store import VectorStore

logger = logging.getLogger(__name__)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with ExitStack() as stack:
            embeddings = Embeddings(settings.fastembed_cache_path)
            client = QdrantClient(
                path=str(settings.qdrant_path), force_disable_check_same_thread=True
            )
            stack.callback(client.close)
            index = VectorStore(client, embeddings, settings)
            app.state.index = index
            try:
                index.reindex()
            except Exception:
                logger.exception("Не удалось обновить индекс при запуске")

            app.state.openai = None
            if settings.openai_api_key:
                app.state.openai = stack.enter_context(
                    OpenAI(
                        api_key=settings.openai_api_key.get_secret_value(),
                        base_url=(
                            str(settings.openai_base_url)
                            if settings.openai_base_url is not None
                            else None
                        ),
                        timeout=45,
                        max_retries=1,
                    )
                )
            else:
                logger.warning("Для генерации ответов нужен OPENAI_API_KEY в backend/.env")
            yield

    app = FastAPI(title="База знаний — RAG", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 8080)
        ],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        detail = "Проверьте формат JSON и историю диалога."
        if any("question" in error["loc"] for error in exc.errors()):
            detail = "Вопрос должен содержать от 1 до 2000 символов."
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.get("/api/stats")
    def stats() -> StatsResponse:
        return app.state.index.stats

    @app.post("/api/reindex")
    def reindex() -> ReindexResponse:
        try:
            return app.state.index.reindex()
        except Exception as exc:
            logger.exception("Ошибка переиндексации")
            raise HTTPException(503, "Не удалось обновить индекс статей.") from exc

    @app.post("/api/chat")
    def chat(payload: ChatRequest) -> ChatResponse:
        index: VectorStore = app.state.index
        if index.stats.status == "error" and not index.stats.last_indexed_at:
            raise HTTPException(503, "Индекс статей недоступен. Повторите индексацию.")
        try:
            matches = index.search(payload.search_query())
        except Exception as exc:
            logger.exception("Ошибка поиска")
            raise HTTPException(503, "Поиск по базе знаний временно недоступен.") from exc
        try:
            return generate(app.state.openai, settings.openai_model, payload, matches)
        except GenerationError as exc:
            raise HTTPException(503, str(exc)) from exc

    return app


app = create_app(Settings())
