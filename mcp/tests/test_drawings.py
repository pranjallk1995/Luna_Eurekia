"""An entry's picture drawn by Luna Sentia's image model, in the shared look, stored as update_entry_image does."""

import unittest
from typing import Any

from app.services.application import IMAGE_STYLE, NotFoundError
from app.services.drawings import EntryDrawings

ENTRY = {"entry_id": "c0718992-6eaf-4d48-baa8-6daf4d74d37d", "title": "Luna Mesh", "summary": "A design for jobs."}


class FakeService:
    def __init__(self) -> None:
        self.images: list[tuple[str, dict]] = []

    def read(self, entry_id: str) -> dict[str, Any]:
        if entry_id != ENTRY["entry_id"]:
            raise NotFoundError("There is no such entry.")
        return ENTRY

    def update_image(self, entry_id: str, source: dict) -> dict[str, Any]:
        self.images.append((entry_id, source))
        return {"entry_id": entry_id}


class FakeDrawings:
    def __init__(self) -> None:
        self.started: list[tuple[str, str, Any, float]] = []

    def start(self, subject: str, prompt: str, keep: Any, aspect: float = 1.0) -> dict[str, Any]:
        self.started.append((subject, prompt, keep, aspect))
        return {"id": "d1", "subject": subject, "status": "queued"}

    def get(self, drawing_id: str) -> dict[str, Any] | None:
        return None


class EntryDrawingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service, self.fake = FakeService(), FakeDrawings()
        self.drawings = EntryDrawings(self.service, self.fake)

    def test_draws_a_scene_for_the_title_and_summary_in_the_shared_look(self) -> None:
        self.drawings.draw(ENTRY["entry_id"])
        subject, prompt, keep, aspect = self.fake.started[0]
        self.assertEqual((subject, aspect), (ENTRY["entry_id"], 1.5))
        self.assertTrue(prompt.startswith('A single concrete scene that stands for "Luna Mesh": A design for jobs. '))
        self.assertTrue(prompt.endswith(IMAGE_STYLE))
        keep(b"png")
        self.assertEqual(self.service.images, [(ENTRY["entry_id"], {"content_base64": "cG5n"})])

    def test_the_persons_scene_replaces_the_default(self) -> None:
        self.drawings.draw(ENTRY["entry_id"], "A glowing server tower.")
        self.assertTrue(self.fake.started[0][1].startswith("A glowing server tower. Cinematic"))

    def test_unknown_entries_long_details_and_drawings(self) -> None:
        with self.assertRaises(NotFoundError):
            self.drawings.draw("00000000-0000-0000-0000-000000000000")
        with self.assertRaisesRegex(ValueError, "300"):
            self.drawings.draw(ENTRY["entry_id"], "x" * 301)
        with self.assertRaises(NotFoundError):
            self.drawings.drawing("missing")


if __name__ == "__main__":
    unittest.main()
