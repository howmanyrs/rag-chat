from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = Path(os.getenv("DOCS_DIR", str(REPO_ROOT / "docs"))).resolve()
IGNORED_PARTS = {".vitepress", "public"}

R_CONTROL = re.compile(r"[\u0000-\u001f]")
R_SPECIAL = re.compile(r"[\s~`!@#$%^&*()\-_+=[\]{}|\\;:\"'“”‘’<>,.?/]+")
R_COMBINING = re.compile(r"[\u0300-\u036f]")
R_TOKEN = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9]{2,}")

STOP_WORDS = {
    "что", "как", "где", "когда", "почему", "зачем", "какой", "какая", "какие",
    "это", "этот", "эта", "эти", "для", "про", "при", "над", "под", "или", "если",
    "есть", "быть", "такое", "такой", "чем", "его", "она", "они", "так", "уже",
    "можно", "нужно", "надо", "расскажи", "объясни", "подскажи", "покажи", "the",
    "and", "for", "with", "what", "how", "are", "from",
}


def vitepress_slugify(text: str) -> str:
    """Точный аналог slugify из VitePress (@mdit-vue/shared)."""
    s = unicodedata.normalize("NFKD", text)
    s = R_COMBINING.sub("", s)
    s = R_CONTROL.sub("", s)
    s = R_SPECIAL.sub("-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    s = re.sub(r"^(\d)", r"_\1", s)
    return s.lower()


def tokenize(text: str) -> list[str]:
    tokens = [t.lower().replace("ё", "е") for t in R_TOKEN.findall(text)]
    return [t for t in tokens if t not in STOP_WORDS]


def stem_key(token: str) -> str:
    """Простой префиксный ключ для неточного совпадения русских окончаний в mock-режиме."""
    if len(token) >= 6:
        return token[:5]
    if len(token) >= 4:
        return token[:4]
    return token


def clean_markdown(text: str) -> str:
    lines: list[str] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith(":::"):
            continue
        lines.append(raw)
    cleaned = "\n".join(lines)
    # Убираем ссылки вида [текст](url) -> текст
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Убираем лишние пустые строки
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


@dataclass
class DocChunk:
    file_path: str
    title: str
    section: str | None
    url: str
    text: str
    tokens: set[str]
    stems: set[str]


class MockIndex:
    def __init__(self, docs_dir: Path) -> None:
        self.docs_dir = docs_dir
        self.file_hashes: dict[str, str] = {}
        self.chunks: list[DocChunk] = []
        self.total_articles: int = 0
        self.last_indexed_at: str | None = None

    def _iter_markdown_files(self) -> list[Path]:
        if not self.docs_dir.exists():
            return []
        result: list[Path] = []
        for path in sorted(self.docs_dir.rglob("*.md")):
            rel = path.relative_to(self.docs_dir)
            if any(part in IGNORED_PARTS for part in rel.parts):
                continue
            if rel.as_posix() == "index.md":
                continue
            result.append(path)
        return result

    def _parse_file(self, path: Path) -> list[DocChunk]:
        rel = path.relative_to(self.docs_dir)
        rel_posix = rel.as_posix()
        base_url = "/" + rel.with_suffix("").as_posix()
        if base_url.endswith("/index"):
            base_url = base_url[: -len("/index")] or "/"

        raw = path.read_text(encoding="utf-8")
        title: str | None = None
        body = raw

        # YAML frontmatter
        fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n?", raw, flags=re.DOTALL)
        if fm_match:
            fm_block = fm_match.group(1)
            body = raw[fm_match.end() :]
            t_match = re.search(r"^title:\s*(.+)$", fm_block, flags=re.MULTILINE)
            if t_match:
                title = t_match.group(1).strip().strip("\"'")

        # Fallback title из # H1
        h1_match = re.search(r"^#\s+(.+)$", body, flags=re.MULTILINE)
        if not title and h1_match:
            title = h1_match.group(1).strip()
        if not title:
            title = path.stem

        # Разбиваем на секции по ## / ###
        sections: list[tuple[str | None, list[str]]] = []
        current_section: str | None = None
        current_lines: list[str] = []

        for line in body.splitlines():
            if re.match(r"^#\s+", line):
                continue
            heading_match = re.match(r"^#{2,3}\s+(.+)$", line)
            if heading_match:
                if current_lines:
                    sections.append((current_section, current_lines))
                current_section = heading_match.group(1).strip()
                current_lines = []
            else:
                current_lines.append(line)

        if current_lines:
            sections.append((current_section, current_lines))

        chunks: list[DocChunk] = []
        for section, lines in sections:
            text = clean_markdown("\n".join(lines))
            if not text:
                continue
            url = base_url
            if section:
                anchor = vitepress_slugify(section)
                if anchor:
                    url = f"{base_url}#{anchor}"
            searchable = f"{title} {section or ''} {text}"
            toks = tokenize(searchable)
            chunks.append(
                DocChunk(
                    file_path=rel_posix,
                    title=title,
                    section=section,
                    url=url,
                    text=text,
                    tokens=set(toks),
                    stems={stem_key(t) for t in toks},
                )
            )
        return chunks

    def reindex(self) -> tuple[int, int, int]:
        files = self._iter_markdown_files()
        new_hashes: dict[str, str] = {}
        all_chunks: list[DocChunk] = []
        updated_files = 0

        for path in files:
            rel_posix = path.relative_to(self.docs_dir).as_posix()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            new_hashes[rel_posix] = digest
            if self.file_hashes.get(rel_posix) != digest:
                updated_files += 1
            all_chunks.extend(self._parse_file(path))

        # Также считаем удалённые файлы как изменения, если нужно, но по контракту updated_files — добавленные/изменённые
        self.file_hashes = new_hashes
        self.chunks = all_chunks
        self.total_articles = len(files)
        self.last_indexed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return updated_files, self.total_articles, len(self.chunks)

    def search(self, query: str, top_k: int = 3) -> list[tuple[DocChunk, float]]:
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        q_set = set(q_tokens)
        q_stems = {stem_key(t) for t in q_tokens}

        scored: list[tuple[DocChunk, float]] = []
        for chunk in self.chunks:
            exact_hits = len(q_set & chunk.tokens)
            stem_hits = len(q_stems & chunk.stems)
            if stem_hits == 0:
                continue

            # Небольшой бонус за совпадение в заголовке/секции
            title_stems = {stem_key(t) for t in tokenize(f"{chunk.title} {chunk.section or ''}")}
            title_hits = len(q_stems & title_stems)

            coverage = (exact_hits * 0.6 + stem_hits * 0.4 + title_hits * 0.35) / max(len(q_stems), 1)
            score = round(min(0.96, 0.38 + coverage * 0.48), 2)
            scored.append((chunk, score))

        scored.sort(key=lambda item: item[1], reverse=True)

        # Дедупликация по url
        deduped: list[tuple[DocChunk, float]] = []
        seen_urls: set[str] = set()
        for chunk, score in scored:
            if chunk.url in seen_urls:
                continue
            seen_urls.add(chunk.url)
            deduped.append((chunk, score))
            if len(deduped) >= top_k:
                break
        return deduped


# --- Pydantic-схемы по API_CONTRACT.md ---


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatHistoryItem] = Field(default_factory=list)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле question не должно быть пустым.")
        return cleaned


class SourceItem(BaseModel):
    title: str
    url: str
    section: str | None = None
    score: float | None = Field(default=None, ge=0.0, le=1.0)


class ChatResponse(BaseModel):
    answer: str
    has_context: bool
    sources: list[SourceItem]


class ReindexResponse(BaseModel):
    status: Literal["ok"] = "ok"
    updated_files: int
    total_articles: int
    total_chunks: int


class StatsResponse(BaseModel):
    status: Literal["ok", "indexing", "error"] = "ok"
    backend: Literal["mock", "rag"] = "mock"
    total_articles: int
    total_chunks: int
    last_indexed_at: str | None = None


index = MockIndex(DOCS_DIR)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    index.reindex()
    yield


app = FastAPI(
    title="RAG Knowledge Base — Mock Backend",
    version="0.1.0",
    description="Стартовый REST API (:8000) по контракту API_CONTRACT.md для ранней интеграции с VitePress.",
    lifespan=lifespan,
)

cors_origins_env = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080",
)
allowed_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def _extract_snippet(text: str, max_chars: int = 420) -> str:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip() and not p.strip().startswith("|")]
    snippet = paragraphs[0] if paragraphs else text
    if len(snippet) > max_chars:
        snippet = snippet[:max_chars].rsplit(" ", 1)[0].rstrip(".,;:") + "…"
    return snippet


@app.get("/api/stats", response_model=StatsResponse)
def get_stats() -> StatsResponse:
    return StatsResponse(
        status="ok",
        backend="mock",
        total_articles=index.total_articles,
        total_chunks=len(index.chunks),
        last_indexed_at=index.last_indexed_at,
    )


@app.post("/api/reindex", response_model=ReindexResponse)
def reindex() -> ReindexResponse:
    updated_files, total_articles, total_chunks = index.reindex()
    return ReindexResponse(
        status="ok",
        updated_files=updated_files,
        total_articles=total_articles,
        total_chunks=total_chunks,
    )


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    matches = index.search(payload.question, top_k=3)
    if not matches:
        return ChatResponse(
            answer=(
                "В базе знаний не найдено информации по этому вопросу. "
                "Попробуйте переформулировать запрос или выбрать тему из разделов сайта."
            ),
            has_context=False,
            sources=[],
        )

    best_chunk, _ = matches[0]
    snippet = _extract_snippet(best_chunk.text)
    section_note = f" (раздел **«{best_chunk.section}»**)" if best_chunk.section else ""

    answer = (
        f"По материалам статьи **«{best_chunk.title}»**{section_note}:\n\n"
        f"{snippet}\n\n"
        f"_Тестовый ответ `mock-backend` — ниже приложены найденные источники._"
    )

    sources = [
        SourceItem(
            title=chunk.title,
            section=chunk.section,
            url=chunk.url,
            score=score,
        )
        for chunk, score in matches
    ]

    return ChatResponse(
        answer=answer,
        has_context=True,
        sources=sources,
    )
