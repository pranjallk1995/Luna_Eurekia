"""SQL over drafts in progress and the images entries show."""

from typing import Any

from psycopg.types.json import Jsonb

from app.data.database import Database
from app.data.repositories import EntryRepository, Row


class DraftRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def prune(self) -> None:
        with self.database.connect() as connection:
            connection.execute("DELETE FROM drafts WHERE updated_at < now() - interval '30 days'")
            connection.execute("DELETE FROM images WHERE entry_id IS NULL AND draft_id IS NULL")

    def add(self, state: Row, entry_id: str | None) -> str:
        with self.database.connect() as connection:
            return connection.execute(
                "INSERT INTO drafts (state, entry_id) VALUES (%s, %s) RETURNING draft_id::text", (Jsonb(state), entry_id)
            ).fetchone()["draft_id"]

    def get(self, draft_id: str) -> Row | None:
        with self.database.connect() as connection:
            return connection.execute(
                "SELECT draft_id::text, state, version, entry_id::text, stored_entry_id::text FROM drafts"
                " WHERE draft_id = %s", (draft_id,)
            ).fetchone()

    def unfinished(self) -> list[Row]:
        with self.database.connect() as connection:
            return connection.execute(
                """SELECT draft_id::text, state->'draft'->>'title' AS title, updated_at::text FROM drafts
                   WHERE stored_entry_id IS NULL ORDER BY updated_at DESC LIMIT 20""").fetchall()

    def advance(self, row: Row, state: Row, fetched: dict[str, tuple[str, bytes]]) -> dict[str, str] | None:
        """Save the next state and its new images; None when the draft changed since it was read."""
        with self.database.connect() as connection:
            current = connection.execute(
                "SELECT version FROM drafts WHERE draft_id = %s FOR UPDATE", (row["draft_id"],)).fetchone()
            if not current or current["version"] != row["version"]:
                return None
            images = dict(state["draft"].get("images") or {})
            for url, (media_type, data) in fetched.items():
                images[url] = connection.execute(
                    "INSERT INTO images (draft_id, media_type, data) VALUES (%s, %s, %s) RETURNING image_id::text",
                    (row["draft_id"], media_type, data)).fetchone()["image_id"]
            state = {**state, "draft": {**state["draft"], "images": images}}
            connection.execute(
                "UPDATE drafts SET state = %s, version = version + 1, updated_at = now() WHERE draft_id = %s",
                (Jsonb(state), row["draft_id"]))
            return images

    def publish(self, row: Row, fields: Row, passages: list[tuple[str, str]]) -> str | None:
        """Store the finished draft as a new entry, or over the one it rewrites; once, however often it is called."""
        with self.database.connect() as connection:
            draft = connection.execute(
                "SELECT stored_entry_id::text, entry_id::text FROM drafts WHERE draft_id = %s FOR UPDATE",
                (row["draft_id"],)).fetchone()
            if draft["stored_entry_id"]:
                return draft["stored_entry_id"]
            if row["entry_id"]:
                saved = connection.execute(
                    """UPDATE entries SET kind = %(kind)s, title = %(title)s, summary = %(summary)s,
                           content = %(content)s, content_hash = %(content_hash)s, tags = %(tags)s, updated_at = now()
                       WHERE entry_id = %(entry_id)s RETURNING entry_id::text""",
                    {**fields, "entry_id": row["entry_id"]}).fetchone()
            else:
                saved = connection.execute(
                    """INSERT INTO entries (kind, title, summary, content, content_hash, tags, source, source_url)
                       VALUES (%(kind)s, %(title)s, %(summary)s, %(content)s, %(content_hash)s, %(tags)s, %(source)s,
                               %(source_url)s) RETURNING entry_id::text""", fields).fetchone()
            if not saved:
                return None
            entry_id = saved["entry_id"]
            connection.execute("DELETE FROM passages WHERE entry_id = %s", (entry_id,))
            EntryRepository._put_passages(connection, entry_id, passages)
            connection.execute("DELETE FROM images WHERE entry_id = %s", (entry_id,))
            connection.execute("UPDATE images SET entry_id = %s WHERE draft_id = %s", (entry_id, row["draft_id"]))
            connection.execute("UPDATE drafts SET stored_entry_id = %s WHERE draft_id = %s", (entry_id, row["draft_id"]))
            return entry_id

    def image(self, image_id: str) -> dict[str, Any] | None:
        with self.database.connect() as connection:
            return connection.execute(
                "SELECT media_type, data FROM images WHERE image_id = %s", (image_id,)).fetchone()
