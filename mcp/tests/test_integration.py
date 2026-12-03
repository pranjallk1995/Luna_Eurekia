"""Against a real PostgreSQL with pgvector: set EUREKIA_TEST_DATABASE_URL to a throwaway database."""

import json
import os
import unittest

import httpx

from app.core import tenancy
from app.data.database import Database
from app.data.drafts import DraftRepository
from app.data.repositories import EntryRepository
from app.integrations.embeddings import OllamaEmbedder
from app.services.application import EurekiaService, Indexer, NotFoundError
from app.services.authoring import AuthoringService
from app.services.workflow import EntryWorkflow
from test_workflow import OUTLINE, PNG, POINTS, SUBTOPIC, FakeWeb

URL = os.getenv("EUREKIA_TEST_DATABASE_URL", "")
TOPICS = ("payment", "brain", "star")
down = False


def fake_ollama(request: httpx.Request) -> httpx.Response:
    if down:
        return httpx.Response(503)
    vectors = []
    for text in json.loads(request.content)["input"]:
        vector = [0.0] * 1024
        for index, topic in enumerate(TOPICS):
            vector[index] = float(topic in text.lower() or (topic == "brain" and "consciousness" in text.lower()))
        vector[10] = 0.1
        vectors.append(vector)
    return httpx.Response(200, json={"embeddings": vectors})


@unittest.skipUnless(URL, "EUREKIA_TEST_DATABASE_URL is not set")
class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = Database(URL)
        cls.database.open()
        cls.service = EurekiaService(
            EntryRepository(cls.database), OllamaEmbedder("http://ollama", "fake", httpx.MockTransport(fake_ollama)))
        cls.indexer = Indexer(cls.service, cls.database.tenants.users)

    @classmethod
    def tearDownClass(cls):
        cls.database.close()

    def setUp(self):
        global down
        down = False
        person = tenancy.acting_as("tester")
        person.__enter__()
        self.addCleanup(person.__exit__, None, None, None)
        with self.database.connect() as connection:
            connection.execute("TRUNCATE entries CASCADE")

    def store(self, title, content, **fields):
        return self.service.store(**{
            "title": title, "content": content, "kind": "chapter", "summary": "", "tags": None, "source": "",
            "source_url": "", **fields})

    def test_meaning_finds_what_words_do_not(self):
        wanted = self.store("Mind", "## Cortex\nHow the brain makes experience.")
        self.store("UPI", "## Rails\nInstant payment between banks.")
        self.assertEqual(self.indexer.sync(), 2)
        found = self.service.search("consciousness")
        self.assertEqual([hit["entry_id"] for hit in found["results"]], [wanted["entry_id"]])
        self.assertEqual(found["matched_by"], "meaning and words")

    def test_words_still_work_while_the_model_is_down(self):
        global down
        down = True
        self.store("UPI", "Instant payment between banks.")
        found = self.service.search("payments")
        self.assertEqual(found["results"][0]["title"], "UPI")
        self.assertTrue(found["matched_by"].startswith("words only"))
        with self.assertRaises(httpx.HTTPError):
            self.indexer.sync()
        down = False
        self.assertEqual(self.indexer.sync(), 1)

    def test_the_same_text_is_stored_once(self):
        first = self.store("A", "same text")
        again = self.store("B", "  same text ")
        self.assertEqual((again["status"], again["entry_id"]), ("already_stored", first["entry_id"]))

    def test_appending_keeps_the_text_and_reindexes(self):
        entry = self.store("Sky", "Old star words.")
        self.indexer.sync()
        self.service.update(entry["entry_id"], append="New payment words.")
        self.assertEqual(self.service.read(entry["entry_id"])["content"], "Old star words.\n\nNew payment words.")
        self.assertEqual(self.indexer.sync(), 1)
        self.assertEqual(len(self.service.search("payment")["results"]), 1)

    def test_changes_are_checked(self):
        one, _ = self.store("A", "one"), self.store("B", "two")
        for change in ({"content": "two"}, {"title": " "}, {"kind": "poem"}, {"content": "x", "append": "y"}):
            with self.assertRaises(ValueError):
                self.service.update(one["entry_id"], **change)
        with self.assertRaises(ValueError):
            self.store("C", "three", source_url="javascript:alert(1)")
        self.assertEqual(self.service.read(one["entry_id"])["content"], "one")

    def test_filters_tags_and_deleting(self):
        self.store("A", "star one", tags=["Space ", "space"])
        gone = self.store("B", "star two", kind="summary", tags=["space", "sun"])
        self.assertEqual(self.service.browse(tags=["space"])["total"], 2)
        self.assertEqual(self.service.browse(kind="summary")["entries"][0]["title"], "B")
        self.assertEqual(self.service.entries.tags()[0], {"tag": "space", "entries": 2})
        self.assertEqual(len(self.service.search("star", kind="chapter")["results"]), 1)
        self.service.delete(gone["entry_id"])
        for missing in (gone["entry_id"], "not-an-id"):
            with self.assertRaises(NotFoundError):
                self.service.read(missing)

    def test_people_never_see_each_other(self):
        entry = self.store("Mine", "star secret")
        with tenancy.acting_as("another"):
            self.assertEqual(self.service.browse()["total"], 0)
            self.assertEqual(self.service.search("star secret")["results"], [])
            with self.assertRaises(NotFoundError):
                self.service.read(entry["entry_id"])

    def test_a_draft_becomes_one_entry_and_can_rewrite_it(self):
        authoring = AuthoringService(self.service, DraftRepository(self.database), EntryWorkflow(FakeWeb()))
        chapter = {"number": 1, "recap": POINTS, "subtopics": [SUBTOPIC], "omitted": {}}

        def build(entry_id=None, title="UPI"):
            draft = authoring.start(title, "How it works.", ["upi"], "ChatGPT", "", entry_id)["draft_id"]
            self.assertEqual(authoring.submit(draft, chapter)["status"], "incomplete")
            self.assertEqual(authoring.submit(draft, {"outline": OUTLINE})["status"], "accepted")
            self.assertEqual(authoring.submit(draft, {**chapter, "recap": ["Why?"] * 3})["status"], "incomplete")
            self.assertEqual(authoring.status(draft)["next"]["number"], 1)
            return draft, authoring.submit(draft, chapter)

        draft, done = build()
        self.assertEqual(done["status"], "stored")
        self.assertEqual(authoring.submit(draft, chapter), done)
        content = self.service.read(done["entry_id"])["content"]
        image = content.split("/api/images/")[1][:36]
        self.assertEqual(bytes(authoring.image(image)["data"]), PNG)
        with tenancy.acting_as("another"), self.assertRaises(NotFoundError):
            authoring.image(image)
        again = build(done["entry_id"], "UPI again")[1]
        self.assertEqual(again["entry_id"], done["entry_id"])
        self.assertEqual(self.service.browse()["total"], 1)
        with self.assertRaises(NotFoundError):
            authoring.image(image)
        self.service.delete(done["entry_id"])
        with self.database.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) AS n FROM images").fetchone()["n"], 0)
