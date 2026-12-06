"""Entries, drafts and the indexer over an in-memory store, and the SQL layer over a recording connection."""

import json
import os
import unittest
from contextlib import contextmanager
from unittest import mock

import httpx
from psycopg.errors import UniqueViolation

from app.core import tenancy
from app.core.config import AppConfig
from app.data.database import Database
from app.data.drafts import DraftRepository
from app.data.repositories import EntryRepository, vector_text
from app.data.tenants import TenantSchemas
from app.integrations.embeddings import OllamaEmbedder
from app.services.application import EurekiaService, Indexer, NotFoundError, clean_tags
from app.services.authoring import AuthoringService
from app.services.workflow import EntryWorkflow
from test_workflow import OUTLINE, POINTS, SUBTOPIC, FakeWeb

ID = "0b7c1f0e-1111-4222-8333-944445555666"
OTHER = "0b7c1f0e-1111-4222-8333-944445555777"
ENTRY = {"title": "Sky", "content": "Star words.", "kind": "chapter", "summary": "", "tags": ["Space ", "space"],
         "source": "", "source_url": ""}
ROW = {**ENTRY, "entry_id": ID, "image_url": ""}


def embedder(status=200, size=AppConfig.EMBEDDING_DIMENSIONS):
    def answer(request):
        texts = json.loads(request.content)["input"]
        return httpx.Response(status, json={"embeddings": [[0.5] * size for _ in texts]})
    return OllamaEmbedder("http://ollama", "fake", httpx.MockTransport(answer))


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.entries, self.images = mock.Mock(), mock.Mock()
        self.entries.get.return_value = dict(ROW)
        self.service = EurekiaService(self.entries, embedder(), self.images)

    def test_storing_cleans_the_fields_and_asks_for_a_picture(self):
        self.entries.add.return_value = dict(ROW)
        stored = self.service.store(**{**ENTRY, "title": " Sky "})
        fields, passages = self.entries.add.call_args.args
        self.assertEqual((fields["title"], fields["tags"], passages), ("Sky", ["space"], [("", "Star words.")]))
        self.assertEqual(stored["status"], "stored")
        self.assertIn("update_entry_image", stored["image_hint"])
        self.assertTrue(self.service.wake.is_set())

    def test_the_same_text_is_only_pointed_to(self):
        self.entries.add.return_value = None
        self.entries.by_hash.return_value = {**ROW, "image_url": "https://v/x"}
        stored = self.service.store(**ENTRY)
        self.assertEqual((stored["status"], stored["entry_id"]), ("already_stored", ID))
        self.assertNotIn("image_hint", stored)
        self.assertFalse(self.service.wake.is_set())

    def test_what_cannot_be_stored_is_refused(self):
        for change in ({"kind": "poem"}, {"title": " "}, {"content": ""}, {"source_url": "javascript:alert(1)"},
                       {"title": "x" * 201}, {"content": "x" * (AppConfig.MAX_CONTENT_CHARS + 1)}):
            with self.subTest(list(change)), self.assertRaises(ValueError):
                self.service.store(**{**ENTRY, **change})
        self.entries.add.assert_not_called()

    def test_a_missing_entry_is_said_so_everywhere(self):
        self.entries.get.return_value = self.entries.update.return_value = None
        self.entries.delete.return_value = False
        for call in (lambda: self.service.read("not-an-id"), lambda: self.service.read(ID),
                     lambda: self.service.update(ID, title="x"), lambda: self.service.delete(ID)):
            with self.assertRaisesRegex(NotFoundError, "no such entry"):
                call()

    def test_updating_appends_or_replaces_never_both(self):
        changed = []

        def update(entry_id, change, prepare):
            changed.append(prepare(change(dict(ENTRY)))[0])
            return ROW
        self.entries.update.side_effect = update
        self.service.update(ID, append=" More. ")
        self.service.update(ID, title="New", summary=None)
        self.assertEqual(changed[0]["content"], "Star words.\n\nMore.")
        self.assertEqual((changed[1]["title"], changed[1]["content"]), ("New", "Star words."))
        with self.assertRaisesRegex(ValueError, "not both"):
            self.service.update(ID, append="x", content="y")
        self.entries.update.side_effect = UniqueViolation()
        with self.assertRaisesRegex(ValueError, "exactly this text"):
            self.service.update(ID, content="y")

    def test_a_picture_is_kept_in_visia_first(self):
        self.images.keep.return_value = {"public_url": "https://v/x", "status": "stored", "name": "n", "image_id": "i"}
        self.entries.set_image.return_value = {**ROW, "image_url": "https://v/x"}
        shown = self.service.update_image(ID, {"image_url": "https://a/b.png", "file": None})
        self.assertEqual(shown["visia"], {"status": "stored", "name": "n", "image_id": "i"})
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.service.update_image(ID, {})
        self.entries.set_image.return_value = None
        with self.assertRaises(NotFoundError):
            self.service.update_image(ID, {"content_base64": "eA=="})

    def test_browsing_is_bounded(self):
        self.entries.browse.return_value = ([ROW], 1)
        self.assertEqual(self.service.browse(limit=900, offset=-3), {"entries": [ROW], "total": 1})
        self.assertEqual(self.entries.browse.call_args.args, (None, None, 100, 0, False, "newest", "fake"))
        with self.assertRaises(ValueError):
            self.service.browse(sort="random")

    def test_search_falls_back_to_words(self):
        self.entries.search.side_effect = lambda *args: [{"score": 0.123456789, "similarity": 0.98765},
                                                         {"score": 1, "similarity": None}]
        found = self.service.search(" star ")
        self.assertEqual(found["matched_by"], "meaning and words")
        self.assertEqual(found["results"], [{"score": 0.12346, "similarity": 0.988}, {"score": 1.0, "similarity": None}])
        for broken in (embedder(status=503), embedder(size=3)):
            self.service.embedder = broken
            self.assertTrue(self.service.search("star")["matched_by"].startswith("words only"))
            self.assertIsNone(self.entries.search.call_args.args[1])
        with self.assertRaises(ValueError):
            self.service.search("  ")

    def test_tags_are_short_unique_and_few(self):
        self.assertEqual(clean_tags([" A  b ", "a B", ""]), ["a b"])
        self.assertEqual(len(clean_tags([str(n) for n in range(50)])), 20)
        self.assertEqual(clean_tags(None), [])

    def test_the_indexer_embeds_all_that_wait(self):
        waiting = [[{"passage_id": 1, "title": "T", "heading": "", "content": "C"}], []]
        self.entries.pending.side_effect = lambda *args: waiting.pop(0)
        self.assertEqual(Indexer(self.service, list).sync(), 1)
        model, vectors = self.entries.embed.call_args.args
        self.assertEqual((model, vectors[0][0], len(vectors[0][1])), ("fake", 1, AppConfig.EMBEDDING_DIMENSIONS))

    def test_the_indexer_outlives_a_failure_and_acts_as_each_person(self):
        class Stop(BaseException):
            pass
        seen, waits = [], []
        indexer = Indexer(self.service, lambda: ["ab1", "cd2"])

        def sync():
            seen.append(tenancy.current())
            if tenancy.current() == "cd2":
                raise RuntimeError("down")

        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 2:
                raise Stop
        indexer.sync = sync
        self.service.wake = mock.Mock(wait=wait)
        with self.assertLogs("app.services.application", "WARNING"), self.assertRaises(Stop):
            indexer._loop()
        self.assertEqual(seen, ["ab1", "cd2"] * 2)


class FakeDrafts:
    """DraftRepository in memory."""

    def __init__(self):
        self.rows, self.moved, self.clash, self.gone = {}, False, False, False

    def prune(self): pass

    def add(self, state, entry_id):
        self.rows[ID] = {"draft_id": ID, "state": state, "entry_id": entry_id, "stored_entry_id": None}
        return ID

    def get(self, draft_id): return self.rows.get(draft_id)

    def unfinished(self): return [{"draft_id": key} for key, row in self.rows.items() if not row["stored_entry_id"]]

    def advance(self, row, state, fetched):
        if self.moved:
            return None
        images = {url: ID for url in fetched}
        self.rows[row["draft_id"]] = {**row, "state": {**state, "draft": {**state["draft"], "images": images}}}
        return images

    def publish(self, row, fields, passages):
        if self.clash:
            raise UniqueViolation()
        if self.gone:
            return None
        self.rows[row["draft_id"]]["stored_entry_id"] = OTHER
        return OTHER

    def image(self, image_id): return None


class AuthoringTest(unittest.TestCase):
    CHAPTER = {"number": 1, "recap": POINTS, "subtopics": [SUBTOPIC], "omitted": {}}

    def setUp(self):
        entries = mock.Mock()
        entries.get.return_value = dict(ROW)
        self.drafts = FakeDrafts()
        self.authoring = AuthoringService(
            EurekiaService(entries, embedder(), mock.Mock()), self.drafts, EntryWorkflow(FakeWeb()))

    def start(self, entry_id=None):
        return self.authoring.start(" UPI ", "How it works.", ["upi"], "ChatGPT", "", entry_id)

    def test_a_draft_is_built_step_by_step_and_stored_once(self):
        self.assertEqual(self.start()["next"]["call"], "submit_outline")
        self.assertEqual(self.authoring.submit(ID, self.CHAPTER)["status"], "incomplete")
        self.assertEqual(self.authoring.submit(ID, {"outline": OUTLINE})["status"], "accepted")
        self.assertEqual(self.authoring.status(ID)["next"]["number"], 1)
        self.assertEqual(self.authoring.status(None), {"drafts": [{"draft_id": ID}]})
        done = self.authoring.submit(ID, self.CHAPTER)
        self.assertEqual((done["status"], done["entry_id"]), ("stored", OTHER))
        self.assertEqual(self.authoring.submit(ID, self.CHAPTER), done)
        self.assertEqual(self.authoring.status(ID), done)

    def test_a_failed_store_is_finished_by_asking_for_the_status(self):
        self.start(ID)
        self.authoring.submit(ID, {"outline": OUTLINE})
        self.drafts.clash = True
        with self.assertRaisesRegex(ValueError, "exactly this text"):
            self.authoring.submit(ID, self.CHAPTER)
        self.drafts.clash, self.drafts.gone = False, True
        with self.assertRaisesRegex(NotFoundError, "being rewritten"):
            self.authoring.status(ID)
        self.drafts.gone = False
        self.assertEqual(self.authoring.status(ID)["status"], "stored")

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "summary"):
            self.authoring.start("T", " ", None, "", "", None)
        with self.assertRaisesRegex(NotFoundError, "draft"):
            self.authoring.status(ID)
        with self.assertRaisesRegex(NotFoundError, "image"):
            self.authoring.image(ID)
        self.start()
        self.drafts.moved = True
        with self.assertRaisesRegex(ValueError, "changed meanwhile"):
            self.authoring.submit(ID, {"outline": OUTLINE})


class Recorder:
    """A connection that records queries and answers from a queue."""

    def __init__(self, *answers):
        self.answers, self.queries, self.rowcount = list(answers), [], 1

    def execute(self, query, params=()):
        self.queries.append((" ".join(str(query).split()), params))
        return self

    def fetchone(self): return self.answers.pop(0) if self.answers else None

    def fetchall(self): return self.fetchone() or []

    @contextmanager
    def connect(self): yield self

    def said(self, text): return [params for query, params in self.queries if text in query]


class EntryRepositoryTest(unittest.TestCase):
    def test_adding_stores_passages_only_for_a_new_text(self):
        for answer, stored in (({"entry_id": ID}, 2), (None, 0)):
            db = Recorder(answer)
            self.assertEqual(EntryRepository(db).add(ENTRY, [("H", "a"), ("", "b")]), answer)
            self.assertEqual(len(db.said("INSERT INTO passages")), stored)

    def test_an_update_holds_the_row_and_replaces_the_passages(self):
        db = Recorder(dict(ENTRY), {"entry_id": ID})
        row = EntryRepository(db).update(ID, lambda row: row, lambda fields: (fields, [("", "x")]))
        self.assertEqual(row, {"entry_id": ID})
        self.assertIn("FOR UPDATE", db.queries[0][0])
        self.assertEqual((len(db.said("DELETE FROM passages")), len(db.said("INSERT INTO passages"))), (1, 1))
        self.assertIsNone(EntryRepository(Recorder()).update(ID, None, None))

    def test_similarity_puts_unembedded_entries_first(self):
        rows = [{"entry_id": "a", "embedded": True}, {"entry_id": "n", "embedded": False},
                {"entry_id": "b", "embedded": True}]
        db = Recorder(rows, [{"a": "a", "b": "b", "similarity": 0.9}], [ROW], {"n": 3})
        self.assertEqual(EntryRepository(db).browse(None, None, 2, 0, True, "similarity", "m"), ([ROW], 3))
        ids = db.said("array_position")[0]["ids"]
        self.assertEqual((ids[0], sorted(ids[1:])), ("n", ["a", "b"]))
        self.assertTrue(db.said("e.image_url = ''"))

    def test_the_other_reads_and_writes(self):
        db = Recorder(ROW, ROW, ROW, [{"tag": "t"}], [{"passage_id": 1}], [{"score": 1}])
        repo = EntryRepository(db)
        self.assertEqual([repo.by_hash("h"), repo.get(ID), repo.set_image(ID, "u")], [ROW] * 3)
        self.assertTrue(repo.delete(ID))
        self.assertEqual(repo.tags(), [{"tag": "t"}])
        self.assertEqual(repo.pending("m", 4), [{"passage_id": 1}])
        repo.embed("m", [(1, [0.5, 1.0])])
        self.assertEqual(db.said("UPDATE passages"), [("[0.5,1.0]", "m", 1)])
        self.assertEqual(repo.search("q", [1.0], "m", None, None, 8, 3), [{"score": 1}])
        params = db.said("WITH semantic")[0]
        self.assertEqual((params["vector"], params["candidates"]), (vector_text([1.0]), AppConfig.PAGE_CANDIDATES))


class DraftRepositoryTest(unittest.TestCase):
    ROW = {"draft_id": ID, "version": 2, "entry_id": None}

    def test_a_draft_that_moved_on_is_not_advanced(self):
        for current in (None, {"version": 3}):
            db = Recorder(current)
            self.assertIsNone(DraftRepository(db).advance(self.ROW, {"draft": {}}, {}))
            self.assertEqual(len(db.queries), 1)

    def test_advancing_keeps_new_images_beside_the_old(self):
        db = Recorder({"version": 2}, {"image_id": "new"})
        images = DraftRepository(db).advance(self.ROW, {"draft": {"images": {"u0": "old"}}}, {"u1": ("image/png", b"x")})
        self.assertEqual(images, {"u0": "old", "u1": "new"})
        self.assertTrue(db.said("version = version + 1"))

    def test_publishing_adds_rewrites_or_repeats(self):
        db = Recorder({"stored_entry_id": OTHER})
        self.assertEqual(DraftRepository(db).publish(self.ROW, ENTRY, []), OTHER)
        self.assertEqual(len(db.queries), 1)
        for entry_id, statement in ((None, "INSERT INTO entries"), (OTHER, "UPDATE entries")):
            db = Recorder({"stored_entry_id": None}, {"entry_id": OTHER})
            self.assertEqual(DraftRepository(db).publish({**self.ROW, "entry_id": entry_id}, ENTRY, [("", "x")]), OTHER)
            self.assertEqual(len(db.said(statement)), 1)
            self.assertEqual(db.said("UPDATE drafts SET stored_entry_id"), [(OTHER, ID)])
        self.assertIsNone(DraftRepository(Recorder({"stored_entry_id": None})).publish(self.ROW, ENTRY, []))

    def test_the_other_reads_and_writes(self):
        db = Recorder({"draft_id": ID}, self.ROW, [self.ROW], {"data": b"x"})
        repo = DraftRepository(db)
        repo.prune()
        self.assertEqual(len(db.said("DELETE FROM")), 2)
        self.assertEqual(repo.add({}, None), ID)
        self.assertEqual((repo.get(ID), repo.unfinished(), repo.image(ID)), (self.ROW, [self.ROW], {"data": b"x"}))


class DatabaseTest(unittest.TestCase):
    def test_each_transaction_is_in_the_persons_own_schema(self):
        with mock.patch("app.data.database.ConnectionPool") as pool:
            database = Database("postgresql://x")
        connection = Recorder()
        pool.return_value.connection.side_effect = connection.connect
        database.tenants = mock.Mock()
        with tenancy.acting_as("ab12"), database.connect() as given:
            self.assertIs(given, connection)
        database.tenants.ensure.assert_called_once_with("ab12")
        self.assertIn("u_ab12", repr(connection.queries[0]))
        database.open()
        database.close()
        pool.return_value.close.assert_called_once_with()
        with self.assertRaises(tenancy.NoUserError), database.connect():
            self.fail("nobody is signed in")

    def test_a_persons_tables_are_made_once(self):
        connection, created = Recorder(), []
        schemas = TenantSchemas(connection.connect, created.append)
        schemas.ensure("eur91")
        schemas.ensure("eur91")
        self.assertEqual(created, [connection])


class ConfigTest(unittest.TestCase):
    def test_settings_are_checked_and_trimmed(self):
        env = {"LUNAEUREKIA_API_TOKEN": "t" * 32, "DATABASE_URL": "postgresql://x", "LUNAVISIA_API_URL": " http://v/ "}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(AppConfig.from_env().visia_api_url, "http://v")
        with mock.patch.dict(os.environ, {**env, "LUNAEUREKIA_API_TOKEN": "short"}, clear=True), \
                self.assertRaisesRegex(RuntimeError, "32"):
            AppConfig.from_env()


if __name__ == "__main__":
    unittest.main()
