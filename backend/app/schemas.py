from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    history: list[ChatHistoryItem] = Field(default_factory=list)

    @property
    def recent_history(self) -> list[ChatHistoryItem]:
        return self.history[-6:]


class SourceItem(BaseModel):
    title: str
    section: str | None
    url: str
    score: float = Field(ge=0, le=1)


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
    status: Literal["ok", "indexing", "error"]
    backend: Literal["rag"] = "rag"
    total_articles: int
    total_chunks: int
    last_indexed_at: datetime | None
