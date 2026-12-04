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
from app.data.repositories import ORDERS, EntryRepository, Row
from app.integrations.embeddings import OllamaEmbedder
from app.integrations.visia import VisiaImages
from app.services import chunking

logger = logging.getLogger(__name__)
KINDS = ("chapter", "summary")
SORTS = ("similarity", *ORDERS)
# Only the subject changes, so every entry's picture looks like the others.
IMAGE_STYLE = (
    "Cinematic editorial illustration, realistic and richly detailed, the main subject centered in the middle band of "
    "the frame with calm space above and below. Dark, elegant palette: near-black surroundings, warm gold light, one "
    "cool accent color. Landscape 3:2 (1536x1024). No likeness of a real person, no text, no letters, no numbers, no "
    "logos, no watermark."
)
IMAGE_HINT = (
    "The entry is stored, and has no picture yet. Tell the user it is stored, then generate one and pass it to "
    "update_entry_image. Prompt: one sentence describing a single concrete scene that stands for the entry, followed by "
    f"exactly this: {IMAGE_STYLE} If you cannot generate images, call draw_entry_image: Luna's own image model "
    "draws it. Or search Luna Visia for a fitting one tagged \"luna eurekia\" and pass its public_url."
)


class NotFoundError(LookupError):
    """No such entry."""


def clean_tags(tags: list[str] | None) -> list[str]:
    cleaned = (" ".join(tag.lower().split())[:60] for tag in tags or [])
    return list(dict.fromkeys(tag for tag in cleaned if tag))[:20]


class EurekiaService:
    def __init__(self, entries: EntryRepository, embedder: OllamaEmbedder, images: VisiaImages) -> None:
        self.entries = entries
        self.images = images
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
            return self.hinted({**(self.entries.by_hash(prepared["content_hash"]) or {}), "status": "already_stored"})
        self.wake.set()
        return self.hinted({**row, "status": "stored"})

    @staticmethod
    def hinted(row: Row) -> Row:
        """Ask for a picture where an entry has none."""
        return row if row.get("image_url") else {**row, "image_hint": IMAGE_HINT}

    def update_image(self, entry_id: str, source: Row) -> Row:
        """Show a Visia image on an entry, or store a new one in Visia first; nothing changes unless Visia has it."""
        entry = self.read(entry_id)
        supplied = {field: value for field, value in source.items() if value}
        if len(supplied) != 1:
            raise ValueError("Give exactly one of file, image_url or content_base64.")
        image = self.images.keep(entry["title"], entry["tags"], supplied)
        row = self.entries.set_image(entry["entry_id"], image["public_url"])
        if row is None:
            raise NotFoundError("There is no such entry.")
        return {**row, "visia": {field: image.get(field) for field in ("status", "name", "image_id")}}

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

    def browse(self, kind: str | None = None, tags: list[str] | None = None, limit: int = 20, offset: int = 0,
               missing_image: bool = False, sort: str = "newest") -> Row:
        if sort not in SORTS:
            raise ValueError(f"sort must be one of: {', '.join(SORTS)}.")
        rows, total = self.entries.browse(
            kind, clean_tags(tags) or None, max(1, min(limit, 100)), max(0, offset), missing_image, sort,
            self.embedder.model)
        return {"entries": rows, "total": total}

    def search(self, query: str, kind: str | None = None, tags: list[str] | None = None, limit: int = 8,
               per_entry: int | None = None) -> Row:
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
            query, vector, self.embedder.model, kind, clean_tags(tags) or None, max(1, min(limit, 60)), per_entry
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
