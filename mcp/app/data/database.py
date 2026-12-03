"""The entries people store, and the passages they are searched by."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core import tenancy
from app.core.config import AppConfig
from app.data.tenants import TenantSchemas, use_space

# No vector index: an exact scan of one person's passages is fast, and never misses one.
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS entries (
    entry_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL CHECK (kind IN ('chapter', 'summary')),
    title text NOT NULL,
    summary text NOT NULL DEFAULT '',
    content text NOT NULL,
    content_hash text NOT NULL UNIQUE,
    tags text[] NOT NULL DEFAULT '{{}}',
    source text NOT NULL DEFAULT '',
    source_url text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- The entry's picture: its public address in Luna Visia.
ALTER TABLE entries ADD COLUMN IF NOT EXISTS image_url text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS passages (
    passage_id bigserial PRIMARY KEY,
    entry_id uuid NOT NULL REFERENCES entries (entry_id) ON DELETE CASCADE,
    position integer NOT NULL,
    heading text NOT NULL,
    content text NOT NULL,
    embedding vector({AppConfig.EMBEDDING_DIMENSIONS}),
    embedding_model text,
    search_vector tsvector NOT NULL,
    UNIQUE (entry_id, position)
);
CREATE INDEX IF NOT EXISTS passages_search_idx ON passages USING gin (search_vector);
-- An entry being built part by part; entry_id is the entry it rewrites, if any.
CREATE TABLE IF NOT EXISTS drafts (
    draft_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    state jsonb NOT NULL,
    version integer NOT NULL DEFAULT 0,
    entry_id uuid REFERENCES entries (entry_id) ON DELETE CASCADE,
    stored_entry_id uuid REFERENCES entries (entry_id) ON DELETE CASCADE,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS images (
    image_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    draft_id uuid REFERENCES drafts (draft_id) ON DELETE SET NULL,
    entry_id uuid REFERENCES entries (entry_id) ON DELETE CASCADE,
    media_type text NOT NULL,
    data bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS images_entry_idx ON images (entry_id);
"""


class Database:
    def __init__(self, url: str) -> None:
        self.pool = ConnectionPool(
            url, min_size=1, max_size=AppConfig.DB_POOL_MAX_SIZE, open=False, kwargs={"row_factory": dict_row}
        )
        self.tenants = TenantSchemas(self.pool.connection, lambda connection: connection.execute(SCHEMA))

    def open(self) -> None:
        self.pool.open(wait=True)

    def close(self) -> None:
        self.pool.close()

    @contextmanager
    def connect(self) -> Iterator[Any]:
        """One transaction in the current person's schema."""
        user_id = tenancy.current()
        self.tenants.ensure(user_id)
        with self.pool.connection() as connection:
            use_space(connection, user_id)
            yield connection
