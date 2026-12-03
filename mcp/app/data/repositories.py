"""SQL over entries and their passages."""

from typing import Any

from app.core.config import AppConfig
from app.data.database import Database
from app.services.ordering import by_similarity

Row = dict[str, Any]
CARD = "entry_id::text, kind, title, summary, tags, source, source_url, image_url, created_at::text, updated_at::text"
ORDERS = {
    "newest": "e.updated_at DESC, e.entry_id",
    "oldest": "e.updated_at, e.entry_id",
    "title": "lower(e.title), e.entry_id",
    "title-desc": "lower(e.title) DESC, e.entry_id",
}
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

    def set_image(self, entry_id: str, image_url: str) -> Row | None:
        """Not a change to the text, so updated_at stays."""
        with self.database.connect() as connection:
            return connection.execute(
                f"UPDATE entries SET image_url = %s WHERE entry_id = %s RETURNING {CARD}", (image_url, entry_id)
            ).fetchone()

    def delete(self, entry_id: str) -> bool:
        with self.database.connect() as connection:
            return connection.execute("DELETE FROM entries WHERE entry_id = %s", (entry_id,)).rowcount > 0

    def browse(
        self, kind: str | None, tags: list[str] | None, limit: int, offset: int, missing_image: bool = False,
        sort: str = "newest", model: str = "",
    ) -> tuple[list[Row], int]:
        params = {"kind": kind, "tags": tags, "limit": limit, "offset": offset}
        where = f"{FILTERS} AND e.image_url = ''" if missing_image else FILTERS
        order = ORDERS.get(sort, ORDERS["newest"])
        with self.database.connect() as connection:
            if sort == "similarity":
                params["ids"] = self._similar_order(connection, where, {**params, "model": model})
                order = "array_position(%(ids)s::uuid[], e.entry_id), e.entry_id"
            rows = connection.execute(
                f"SELECT {CARD} FROM entries e WHERE {where} ORDER BY {order} LIMIT %(limit)s OFFSET %(offset)s", params,
            ).fetchall()
            total = connection.execute(f"SELECT count(*) AS n FROM entries e WHERE {where}", params).fetchone()["n"]
        return rows, total

    @staticmethod
    def _similar_order(connection: Any, where: str, params: Row) -> list[str]:
        """Every matching entry, alike ones together; those not embedded yet first, newest first."""
        rows = connection.execute(
            f"""SELECT e.entry_id::text, EXISTS (SELECT 1 FROM passages p WHERE p.entry_id = e.entry_id
                    AND p.embedding_model = %(model)s AND p.embedding IS NOT NULL) AS embedded
                FROM entries e WHERE {where} ORDER BY e.updated_at DESC, e.entry_id""", params).fetchall()
        embedded = [row["entry_id"] for row in rows if row["embedded"]]
        # An entry's embedding is the mean of its passages'.
        pairs = connection.execute(
            """WITH means AS MATERIALIZED (
                   SELECT entry_id, avg(embedding) AS mean FROM passages
                   WHERE entry_id = ANY(%s::uuid[]) AND embedding_model = %s AND embedding IS NOT NULL GROUP BY entry_id)
               SELECT a.entry_id::text AS a, b.entry_id::text AS b, 1 - (a.mean <=> b.mean) AS similarity
               FROM means a JOIN means b ON a.entry_id < b.entry_id""", (embedded, params["model"])).fetchall()
        alike = {(row["a"], row["b"]): row["similarity"] for row in pairs}
        return [row["entry_id"] for row in rows if not row["embedded"]] + by_similarity(embedded, alike)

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
        self, text: str, vector: list[float] | None, model: str, kind: str | None, tags: list[str] | None, limit: int,
        per_entry: int | None = None,
    ) -> list[Row]:
        """Rank passages by meaning and by words, fused with Reciprocal Rank Fusion; at most per_entry of each entry."""
        params = {
            "text": text, "vector": vector_text(vector) if vector else None, "model": model, "kind": kind,
            "tags": tags, "limit": limit, "k": AppConfig.RRF_K, "floor": AppConfig.MIN_SIMILARITY,
            "candidates": AppConfig.PAGE_CANDIDATES if per_entry else max(AppConfig.SEARCH_CANDIDATES, limit),
            "per_entry": per_entry,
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
                        ORDER BY ts_rank_cd(p.search_vector, q) DESC LIMIT %(candidates)s),
                    found AS (
                    SELECT p.passage_id, e.entry_id::text, e.title, e.kind, e.tags, e.source, e.image_url, e.updated_at::text,
                           p.heading, p.content AS passage, s.similarity,
                           coalesce(1.0 / (%(k)s + s.rank), 0) + coalesce(1.0 / (%(k)s + w.rank), 0) AS score
                    FROM semantic s FULL JOIN keyword w USING (passage_id)
                    JOIN passages p USING (passage_id) JOIN entries e USING (entry_id)),
                    placed AS (
                        SELECT *, row_number() OVER (PARTITION BY entry_id ORDER BY score DESC, passage_id) AS place
                        FROM found)
                    SELECT entry_id, title, kind, tags, source, image_url, updated_at, heading, passage, similarity, score
                    FROM placed WHERE %(per_entry)s::int IS NULL OR place <= %(per_entry)s
                    ORDER BY score DESC, passage_id LIMIT %(limit)s""",
                params,
            ).fetchall()
