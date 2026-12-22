cccccdcinjhrlfgtdvvkfghbugvcrdrejgeugliuvelf
import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel
from qdrant_client import QdrantClient, models

from .config import Settings
from .embeddings import DIMENSION, MODEL, Embeddings
from .parser import Chunk, article_paths, parse_article, table_rows
from .schemas import ReindexResponse, SourceItem, StatsResponse

COLLECTION = "knowledge_base"
INDEX_VERSION = f"{MODEL}:1"
logger = logging.getLogger(__name__)


class IndexedFile(BaseModel):
    file_path: str
    content_hash: str
    chunks: int

    @property
    def revision(self) -> str:
        return f"{INDEX_VERSION}:{self.file_path}:{self.content_hash}"


@dataclass(frozen=True)
class Match:
    source: SourceItem
    text: str


class VectorStore:
    def __init__(self, client: QdrantClient, embeddings: Embeddings, settings: Settings):
        self.client = client
        self.embeddings = embeddings
        self.settings = settings
        self._lock = Lock()
        if not client.collection_exists(COLLECTION):
            client.create_collection(
                collection_name=COLLECTION,
                vectors_config=models.VectorParams(
                    size=DIMENSION,
                    distance=models.Distance.COSINE,
                    multivector_config=models.MultiVectorConfig(
                        comparator=models.MultiVectorComparator.MAX_SIM
                    ),
                ),
            )
        metadata = client.get_collection(COLLECTION).config.metadata or {}
        self.files: dict[str, IndexedFile] = {}
        if metadata.get("version") == INDEX_VERSION:
            for entry in metadata["files"]:
                file = IndexedFile.model_validate(entry)
                self.files[file.file_path] = file
        self.stats = StatsResponse(
            status="indexing",
            total_articles=len(self.files),
            total_chunks=sum(file.chunks for file in self.files.values()),
            last_indexed_at=metadata.get("last_indexed_at"),
        )

    def _active_revisions(self) -> models.FieldCondition:
        return models.FieldCondition(
            key="revision",
            match=models.MatchAny(any=[file.revision for file in self.files.values()]),
        )

    def _embedding_text(self, chunk: Chunk) -> str:
        heading = f"{chunk.title}\n{chunk.section or ''}".strip()
        # Reserve sufficient room for the chunk within the 512-token E5 context.
        spans = self.embeddings.offsets(heading)
        if len(spans) > 96:
            heading = heading[: spans[95][1]]
        return f"{heading}\n{chunk.text}"

    def _index_file(self, path: Path, raw: bytes, digest: str) -> IndexedFile:
        chunks = list(parse_article(path, raw, self.embeddings.offsets))
        file = IndexedFile(file_path=path.as_posix(), content_hash=digest, chunks=len(chunks))
        if not chunks:
            return file
        # A question can match one row more closely than the entire table.
        # MAX_SIM returns the same chunk (with headers and context) in both cases.
        points = [
            models.PointStruct(
                id=str(uuid5(NAMESPACE_URL, f"{file.revision}:{i}")),
                vector=self.embeddings.passages(
                    [self._embedding_text(chunk), *table_rows(chunk.text)]
                ),
                payload={
                    "file_path": file.file_path,
                    "content_hash": digest,
                    "revision": file.revision,
                    "title": chunk.title,
                    "section": chunk.section,
                    "url": chunk.url,
                    "text": chunk.text,
                },
            )
            for i, chunk in enumerate(chunks)
        ]
        self.client.upsert(collection_name=COLLECTION, points=points, wait=True)
        return file

    def reindex(self) -> ReindexResponse:
        with self._lock:
            self.stats = self.stats.model_copy(update={"status": "indexing"})
            try:
                return self._refresh()
            except Exception:
                self.stats = self.stats.model_copy(update={"status": "error"})
                raise

    def _refresh(self) -> ReindexResponse:
        updated = 0
        files = {}
        for path in article_paths(self.settings.docs_dir):
            raw = (self.settings.docs_dir / path).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            key = path.as_posix()
            previous = self.files.get(key)
            if previous and previous.content_hash == digest:
                files[key] = previous
            else:
                files[key] = self._index_file(path, raw, digest)
                updated += 1

        # Publish only a complete set of revisions. A failed upsert leaves the old
        # set searchable, and deterministic point IDs make a retry idempotent.
        now = datetime.now(UTC)
        self.client.update_collection(
            collection_name=COLLECTION,
            metadata={
                "version": INDEX_VERSION,
                "files": [file.model_dump() for file in files.values()],
                "last_indexed_at": now.isoformat(),
            },
        )
        self.files = files
        self.stats = StatsResponse(
            status="ok",
            total_articles=len(files),
            total_chunks=sum(file.chunks for file in files.values()),
            last_indexed_at=now,
        )
        # Also remove any uncommitted points left by a previous interrupted run.
        obsolete = models.Filter(must_not=[self._active_revisions()]) if files else models.Filter()
        try:
            self.client.delete(collection_name=COLLECTION, points_selector=obsolete, wait=True)
        except Exception:
            logger.exception("Очистка старых версий будет повторена при следующей индексации")
        return ReindexResponse(
            updated_files=updated,
            total_articles=self.stats.total_articles,
            total_chunks=self.stats.total_chunks,
        )

    def search(self, question: str) -> list[Match]:
        with self._lock:
            if not self.stats.total_chunks:
                return []
            results = self.client.query_points(
                collection_name=COLLECTION,
                query=[self.embeddings.query(question)],
                query_filter=models.Filter(must=[self._active_revisions()]),
                score_threshold=self.settings.score_threshold,
                limit=5,
                with_payload=True,
            )
        matches = []
        for point in results.points:
            payload = point.payload
            source = SourceItem(
                title=payload["title"],
                section=payload["section"],
                url=payload["url"],
                score=round(min(1.0, point.score), 4),
            )
            matches.append(Match(source=source, text=payload["text"]))
        return matches
