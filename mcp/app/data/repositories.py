"""SQL over entries and their passages."""

from typing import Any

from app.core.config import AppConfig
from app.data.database import Database

Row = dict[str, Any]
CARD = "entry_id::text, kind, title, summary, tags, source, source_url, created_at::text, updated_at::text"
FILTERS = """(%(kind)s::text IS NULL OR e.kind = %(kind)s)
             AND (%(tags)s::text[] IS NULL OR e.tags @> %(tags)s)"""


def vector_text(vector: list[float]) -> str:
    return "[" + ",".join(map(str, vector)) + "]"


class EntryRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def add(self, fields: Row, passages: list[tuple[str, str]]) -> Row | None:
        """Store an entry with its passages; None when the same text is already stored."""
        with self.database.connect() as connection:
            row = connection.execute(
                f"""INSERT INTO entries (kind, title, summary, content, content_hash, tags, source, source_url)
                    VALUES (%(kind)s, %(title)s, %(summary)s, %(content)s, %(content_hash)s, %(tags)s,
                            %(source)s, %(source_url)s)
                    ON CONFLICT (content_hash) DO NOTHING RETURNING {CARD}""",
                fields,
            ).fetchone()
            if row:
                self._put_passages(connection, row["entry_id"], passages)
            return row

    def by_hash(self, content_hash: str) -> Row | None:
        with self.database.connect() as connection:
            return connection.execute(
                f"SELECT {CARD} FROM entries WHERE content_hash = %s", (content_hash,)
            ).fetchone()

    def get(self, entry_id: str) -> Row | None:
        with self.database.connect() as connection:
            return connection.execute(
                f"SELECT {CARD}, content FROM entries WHERE entry_id = %s", (entry_id,)
            ).fetchone()

    def update(self, entry_id: str, change: Any, prepare: Any) -> Row | None:
        """Change an entry while holding its row, so two changes at once cannot lose text."""
        with self.database.connect() as connection:
            current = connection.execute(
                "SELECT kind, title, summary, content, tags, source, source_url FROM entries"
                " WHERE entry_id = %s FOR UPDATE",
                (entry_id,),
            ).fetchone()
            if not current:
                return None
            fields, passages = prepare(change(current))
            row = connection.execute(
                f"""UPDATE entries SET kind = %(kind)s, title = %(title)s, summary = %(summary)s,
                        content = %(content)s, content_hash = %(content_hash)s, tags = %(tags)s,
                        source = %(source)s, source_url = %(source_url)s, updated_at = now()
                    WHERE entry_id = %(entry_id)s RETURNING {CARD}""",
                {**fields, "entry_id": entry_id},
            ).fetchone()
            connection.execute("DELETE FROM passages WHERE entry_id = %s", (entry_id,))
            self._put_passages(connection, entry_id, passages)
            return row

    def delete(self, entry_id: str) -> bool:
        with self.database.connect() as connection:
            return connection.execute("DELETE FROM entries WHERE entry_id = %s", (entry_id,)).rowcount > 0

    def browse(self, kind: str | None, tags: list[str] | None, limit: int, offset: int) -> tuple[list[Row], int]:
        params = {"kind": kind, "tags": tags, "limit": limit, "offset": offset}
        with self.database.connect() as connection:
            rows = connection.execute(
                f"""SELECT {CARD} FROM entries e WHERE {FILTERS}
                    ORDER BY e.updated_at DESC, e.entry_id LIMIT %(limit)s OFFSET %(offset)s""",
                params,
            ).fetchall()
            total = connection.execute(f"SELECT count(*) AS n FROM entries e WHERE {FILTERS}", params).fetchone()["n"]
        return rows, total

    def tags(self) -> list[Row]:
        with self.database.connect() as connection:
            return connection.execute(
                "SELECT tag, count(*) AS entries FROM entries, unnest(tags) AS tag GROUP BY tag ORDER BY 2 DESC, 1"
            ).fetchall()

    # Passages

    @staticmethod
    def _put_passages(connection: Any, entry_id: str, passages: list[tuple[str, str]]) -> None:
        # Searchable by words at once; the indexer adds the embeddings.
        for position, (heading, content) in enumerate(passages):
            connection.execute(
                """INSERT INTO passages (entry_id, position, heading, content, search_vector)
                   SELECT e.entry_id, %s, %s, %s,
                          setweight(to_tsvector('english', e.title || ' ' || array_to_string(e.tags, ' ')), 'A')
                          || setweight(to_tsvector('english', %s), 'B') || to_tsvector('english', %s)
                   FROM entries e WHERE e.entry_id = %s""",
                (position, heading, content, heading, content, entry_id),
            )

    def pending(self, model: str, limit: int) -> list[Row]:
        with self.database.connect() as connection:
            return connection.execute(
                """SELECT p.passage_id, p.heading, p.content, e.title FROM passages p JOIN entries e USING (entry_id)
                   WHERE p.embedding IS NULL OR p.embedding_model IS DISTINCT FROM %s
                   ORDER BY p.passage_id LIMIT %s""",
                (model, limit),
            ).fetchall()

    def embed(self, model: str, vectors: list[tuple[int, list[float]]]) -> None:
        with self.database.connect() as connection:
            for passage_id, vector in vectors:
                connection.execute(
                    "UPDATE passages SET embedding = %s::vector, embedding_model = %s WHERE passage_id = %s",
                    (vector_text(vector), model, passage_id),
                )

    def search(
        self, text: str, vector: list[float] | None, model: str, kind: str | None, tags: list[str] | None, limit: int
    ) -> list[Row]:
        """Rank passages by meaning and by words, fused with Reciprocal Rank Fusion."""
        params = {
            "text": text, "vector": vector_text(vector) if vector else None, "model": model, "kind": kind,
            "tags": tags, "limit": limit, "k": AppConfig.RRF_K, "floor": AppConfig.MIN_SIMILARITY,
            "candidates": max(AppConfig.SEARCH_CANDIDATES, limit),
        }
        with self.database.connect() as connection:
            return connection.execute(
                f"""WITH semantic AS (
                        SELECT passage_id, similarity, row_number() OVER (ORDER BY similarity DESC) AS rank
                        FROM (SELECT p.passage_id, 1 - (p.embedding <=> %(vector)s::vector) AS similarity
                              FROM passages p JOIN entries e USING (entry_id)
                              WHERE %(vector)s::text IS NOT NULL AND p.embedding_model = %(model)s AND {FILTERS}
                              ORDER BY similarity DESC LIMIT %(candidates)s) s
                        WHERE similarity >= %(floor)s),
                    query AS (
                        SELECT replace(plainto_tsquery('english', %(text)s)::text, ' & ', ' | ')::tsquery AS q),
                    keyword AS (
                        SELECT p.passage_id, row_number() OVER (ORDER BY ts_rank_cd(p.search_vector, q) DESC) AS rank
                        FROM passages p JOIN entries e USING (entry_id), query
                        WHERE p.search_vector @@ q AND {FILTERS}
                        ORDER BY ts_rank_cd(p.search_vector, q) DESC LIMIT %(candidates)s)
                    SELECT e.entry_id::text, e.title, e.kind, e.tags, e.source, e.updated_at::text,
                           p.heading, p.content AS passage, s.similarity,
                           coalesce(1.0 / (%(k)s + s.rank), 0) + coalesce(1.0 / (%(k)s + w.rank), 0) AS score
                    FROM semantic s FULL JOIN keyword w USING (passage_id)
                    JOIN passages p USING (passage_id) JOIN entries e USING (entry_id)
                    ORDER BY score DESC, p.passage_id LIMIT %(limit)s""",
                params,
            ).fetchall()
