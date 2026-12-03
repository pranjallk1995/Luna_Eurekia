import json
import unittest

import httpx

from app.core import tenancy
from app.integrations.visia import VisiaImages

ID = "0b7c1f0e-1111-4222-8333-944445555666"
REAL = f"https://visia.example/api/public/images/{ID}"


class VisiaTest(unittest.TestCase):
    def setUp(self):
        person = tenancy.acting_as("tester")
        person.__enter__()
        self.addCleanup(person.__exit__, None, None, None)
        self.seen = []

    def images(self, status=200, token="t" * 32, hidden=False):
        def visia(request):
            self.seen.append(request)
            if request.method == "GET":
                return httpx.Response(status, json={"images": [
                    {"image_id": ID, "name": "a.png", "public_url": REAL, "hidden": hidden}]})
            return httpx.Response(status, json={"public_url": REAL, "failed": []})
        return VisiaImages("http://visia", token, httpx.MockTransport(visia))

    def test_a_new_picture_is_stored_tagged_as_the_person(self):
        self.assertEqual(self.images().keep("Sky", ["space"], {"content_base64": "eA=="})["public_url"], REAL)
        self.assertEqual(json.loads(self.seen[0].content)["tags"], ["luna eurekia", "space"])
        self.assertEqual(self.seen[0].headers["x-luna-user"], "tester")

    def test_a_visia_link_is_checked_and_visias_own_address_kept(self):
        image = self.images().keep("Sky", [], {"image_url": f"https://evil.example/api/public/images/{ID}"})
        self.assertEqual((image["status"], image["public_url"]), ("linked", REAL))
        self.assertTrue(self.seen[1].url.path.endswith("/tags"))
        with self.assertRaises(ValueError):
            self.images(hidden=True).keep("Sky", [], {"image_url": REAL})

    def test_failures_are_said(self):
        for images in (self.images(500), self.images(401), self.images(400), self.images(token="")):
            with self.assertRaises(ValueError):
                images.keep("Sky", [], {"content_base64": "eA=="})
