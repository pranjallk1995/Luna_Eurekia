"""Store, read, change and search entries."""

import hashlib
import logging
import threading
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import httpx
from psycopg.errors import UniqueViolation

from app.core import tenancy
from app.core.config import AppConfig
from app.data.repositories import EntryRepository, Row
from app.integrations.embeddings import OllamaEmbedder
from app.services import chunking

logger = logging.getLogger(__name__)
KINDS = ("chapter", "summary")


class NotFoundError(LookupError):
    """No such entry."""


def clean_tags(tags: list[str] | None) -> list[str]:
    cleaned = (" ".join(tag.lower().split())[:60] for tag in tags or [])
    return list(dict.fromkeys(tag for tag in cleaned if tag))[:20]


class EurekiaService:
    def __init__(self, entries: EntryRepository, embedder: OllamaEmbedder) -> None:
        self.entries = entries
        self.embedder = embedder
        self.wake = threading.Event()

    @staticmethod
    def prepare(fields: Row) -> tuple[Row, list[tuple[str, str]]]:
        """Checked fields, and the passages they are searched by."""
        fields = {key: value.strip() if isinstance(value, str) else value for key, value in fields.items()}
        if fields["kind"] not in KINDS:
            raise ValueError(f"kind must be one of: {', '.join(KINDS)}.")
        if not fields["title"] or not fields["content"]:
            raise ValueError("An entry needs a title and content.")
        if len(fields["content"]) > AppConfig.MAX_CONTENT_CHARS:
            raise ValueError(f"An entry holds at most {AppConfig.MAX_CONTENT_CHARS} characters.")
        if fields["source_url"] and urlparse(fields["source_url"]).scheme not in ("http", "https"):
            raise ValueError("source_url must be an http(s) link.")
        for key, limit in (("title", 200), ("summary", 2000), ("source", 60), ("source_url", 2000)):
            if len(fields[key]) > limit:
                raise ValueError(f"{key} holds at most {limit} characters.")
        fields["tags"] = clean_tags(fields["tags"])
        fields["content_hash"] = hashlib.sha256(fields["content"].encode()).hexdigest()
        return fields, chunking.passages(fields["summary"], fields["content"], AppConfig.PASSAGE_CHARS)

    @staticmethod
    def checked_id(entry_id: str) -> str:
        try:
            return str(UUID(entry_id))
        except ValueError:
            raise NotFoundError("There is no such entry.") from None

    def store(self, **fields: Any) -> Row:
        prepared, passages = self.prepare(fields)
        row = self.entries.add(prepared, passages)
        if row is None:
            return {**(self.entries.by_hash(prepared["content_hash"]) or {}), "status": "already_stored"}
        self.wake.set()
        return {**row, "status": "stored"}

    def read(self, entry_id: str) -> Row:
        row = self.entries.get(self.checked_id(entry_id))
        if row is None:
            raise NotFoundError("There is no such entry.")
        return row

    def update(self, entry_id: str, append: str | None = None, **changes: Any) -> Row:
        given = {key: value for key, value in changes.items() if value is not None}
        if append and "content" in given:
            raise ValueError("Give content to replace the text, or append to add to it, not both.")

        def change(current: Row) -> Row:
            fields = {**current, **given}
            if append:
                fields["content"] = f"{current['content']}\n\n{append.strip()}"
            return fields

        try:
            row = self.entries.update(self.checked_id(entry_id), change, self.prepare)
        except UniqueViolation:
            raise ValueError("Another entry already has exactly this text.") from None
        if row is None:
            raise NotFoundError("There is no such entry.")
        self.wake.set()
        return row

    def delete(self, entry_id: str) -> None:
        if not self.entries.delete(self.checked_id(entry_id)):
            raise NotFoundError("There is no such entry.")

    def browse(self, kind: str | None = None, tags: list[str] | None = None, limit: int = 20, offset: int = 0) -> Row:
        rows, total = self.entries.browse(kind, clean_tags(tags) or None, max(1, min(limit, 100)), max(0, offset))
        return {"entries": rows, "total": total}

    def search(self, query: str, kind: str | None = None, tags: list[str] | None = None, limit: int = 8) -> Row:
        query = query.strip()[:2000]
        if not query:
            raise ValueError("Say what to search for.")
        vector, matched = None, "meaning and words"
        try:
            vector = self.embedder.query(query)
        except (httpx.HTTPError, ValueError, KeyError) as error:
            logger.warning("Searching by words only: %s", error)
            matched = "words only: the embedding model did not answer"
        rows = self.entries.search(
            query, vector, self.embedder.model, kind, clean_tags(tags) or None, max(1, min(limit, 30))
        )
        for row in rows:
            row["score"] = round(float(row["score"]), 5)
            row["similarity"] = None if row["similarity"] is None else round(float(row["similarity"]), 3)
        return {"matched_by": matched, "results": rows}


class Indexer:
    """Embeds passages in the background, retrying whatever the model could not do yet."""

    def __init__(self, service: EurekiaService, users: Any) -> None:
        self.service = service
        self.users = users

    def start(self) -> None:
        threading.Thread(target=self._loop, name="eurekia-embeddings", daemon=True).start()

    def sync(self) -> int:
        """Embed everything the current person has waiting."""
        entries, embedder, done = self.service.entries, self.service.embedder, 0
        while rows := entries.pending(embedder.model, AppConfig.EMBEDDING_BATCH):
            texts = ["\n".join(filter(None, (row["title"], row["heading"], row["content"]))) for row in rows]
            entries.embed(embedder.model, list(zip((row["passage_id"] for row in rows), embedder.passages(texts))))
            done += len(rows)
        return done

    def _loop(self) -> None:
        while True:
            self.service.wake.clear()
            try:
                for user_id in self.users():
                    with tenancy.acting_as(user_id):
                        self.sync()
            except Exception:  # noqa: BLE001 - the worker outlives a model or database outage
                logger.warning("Embedding will be tried again", exc_info=True)
            self.service.wake.wait(AppConfig.INDEX_POLL_SECONDS)
