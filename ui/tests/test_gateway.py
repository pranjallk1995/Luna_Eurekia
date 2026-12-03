import unittest

import httpx
from starlette.testclient import TestClient

from config import SSOConfig, UIConfig
from gateway import UIGateway

ID = "0b7c1f0e-1111-4222-8333-944445555666"


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.seen = []

        def backend(request):
            self.seen.append(request)
            return httpx.Response(200, json={"ok": True})

        def sso(request):
            user = {"email": "a@b.c", "email_verified": True, "user_id": "owner", "hidden_apps": []}
            if request.headers["X-Luna-Session"] == "hidden":
                user["hidden_apps"] = ["eurekia"]
            return httpx.Response(200, json=user)

        config = UIConfig("http://backend", "t" * 40, frozenset(), SSOConfig("http://sso"))
        self.client = TestClient(
            UIGateway(config, httpx.MockTransport(backend), httpx.MockTransport(sso)).application())

    def test_nothing_without_signing_in(self):
        self.assertEqual(self.client.get("/api/entries").status_code, 401)
        self.client.cookies.set("luna_sso", "hidden")
        self.assertEqual(self.client.get("/api/entries").status_code, 403)
        self.assertEqual(self.seen, [])

    def test_only_the_pages_routes_are_forwarded_as_the_person(self):
        self.client.cookies.set("luna_sso", "session")
        self.assertEqual(self.client.put(f"/api/entries/{ID}", json={"title": "x"}).status_code, 200)
        self.assertEqual(self.seen[0].headers["x-luna-user"], "owner")
        self.assertEqual(self.client.delete("/api/users/someone").status_code, 404)
        self.assertEqual(self.client.post("/api/entries", json={}).status_code, 404)
        self.assertEqual(len(self.seen), 1)
