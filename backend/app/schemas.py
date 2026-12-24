import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

FOLLOW_UP = re.compile(
    r"\b(?:он|она|оно|они|его|её|ее|их|него|неё|нее|ним|ними|них|ней|нём|нем|"
    r"ему|нему|им|ей|этом|этого|подробнее|продолжи|it|its|they|them|their)\b",
    re.IGNORECASE,
)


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

    def search_query(self) -> str:
        # Resolve short follow-ups using the last topic supplied by the user.
        if FOLLOW_UP.search(self.question):
            for item in reversed(self.recent_history):
                if item.role == "user" and not FOLLOW_UP.search(item.content):
                    return f"{self.question}\n{item.content[:2000]}"
        return self.question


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
