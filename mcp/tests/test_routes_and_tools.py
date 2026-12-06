"""The whole server as main builds it, over fake services: its icons, REST routes and MCP tools."""

import asyncio
import os
import unittest
from unittest import mock

from starlette.testclient import TestClient

from app.core.config import AppConfig
from app.main import build
from app.services.application import NotFoundError
from app.transport.branding import ServerBranding
from app.transport.http_routes import EurekiaHTTPRoutes
from app.transport.mcp_tools import EurekiaMCPTools, FileReference
from mcp.server.fastmcp import FastMCP
from test_workflow import OUTLINE, POINTS, SUBTOPIC

ID = "0b7c1f0e-1111-4222-8333-944445555666"


class RoutesTest(unittest.TestCase):
    def setUp(self):
        self.service, self.authoring = mock.Mock(), mock.Mock()
        server = FastMCP("test")
        EurekiaHTTPRoutes(server, self.service, self.authoring, ServerBranding())
        self.client = TestClient(server.streamable_http_app())

    def test_icons_home_and_health(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertIn('href="/icons/icon-192.png"', self.client.get("/").text)
        self.assertEqual(self.client.get("/favicon.ico").headers["content-type"], "image/x-icon")
        self.assertEqual(self.client.get("/icons/icon-192.png").headers["content-type"], "image/png")
        self.assertEqual(self.client.get("/icons/missing.png").status_code, 404)

    def test_public_icons_come_first(self):
        icons = ServerBranding("https://mcp.example/").mcp_icons()
        self.assertEqual(icons[0].src, "https://mcp.example/icons/icon-48.png")
        self.assertTrue(icons[-1].src.startswith("data:image/png"))

    def test_the_library_filters_and_pages(self):
        self.service.browse.return_value = {"entries": [], "total": 0}
        self.client.get("/api/entries?kind=poem&tag=a&tag=b&offset=20&sort=title")
        self.service.browse.assert_called_once_with(kind=None, tags=["a", "b"], limit=20, offset=20, sort="title")
        self.assertEqual(self.client.get("/api/entries?offset=x").status_code, 400)
        self.service.search.return_value = {"results": []}
        self.client.get("/api/search?q=sky&kind=summary")
        self.service.search.assert_called_once_with(
            "sky", kind="summary", tags=[], limit=60, per_entry=AppConfig.PAGE_PASSAGES_PER_ENTRY)
        self.service.entries.tags.return_value = [{"tag": "t"}]
        self.assertEqual(self.client.get("/api/tags").json(), {"tags": [{"tag": "t"}]})

    def test_one_entry_is_read_changed_and_deleted(self):
        path = f"/api/entries/{ID}"
        self.service.read.return_value = {"title": "T"}
        self.assertEqual(self.client.get(path).json(), {"title": "T"})
        self.service.update.return_value = {"title": "N"}
        self.client.put(path, json={"title": "N", "entry_id": "ignored"})
        self.service.update.assert_called_once_with(ID, title="N")
        for bad in ({"title": 5}, {"tags": [1]}, ["title"]):
            self.assertEqual(self.client.put(path, json=bad).status_code, 400)
        self.assertEqual(self.client.put(path, content=b"{").status_code, 400)
        self.service.delete.return_value = None
        self.assertEqual(self.client.delete(path).json(), {"status": "deleted"})
        self.service.read.side_effect = NotFoundError("gone")
        missing = self.client.get(path)
        self.assertEqual((missing.status_code, missing.json()), (404, {"error": "gone"}))

    def test_images_are_served_with_their_own_type(self):
        self.authoring.image.return_value = {"data": memoryview(b"x"), "media_type": "image/webp"}
        image = self.client.get(f"/api/images/{ID}")
        self.assertEqual((image.content, image.headers["content-type"], image.headers["x-content-type-options"]),
                         (b"x", "image/webp", "nosniff"))
        self.authoring.image.side_effect = NotFoundError("gone")
        self.assertEqual(self.client.get(f"/api/images/{ID}").status_code, 404)


class ToolsTest(unittest.TestCase):
    def setUp(self):
        self.service, self.authoring = mock.Mock(), mock.Mock()
        self.server = FastMCP("test")
        self.tools = EurekiaMCPTools(self.server, self.service, self.authoring)

    def test_reading_tools_say_so(self):
        listed = {tool.name: tool.annotations for tool in asyncio.run(self.server.list_tools())}
        self.assertEqual({name for name, notes in listed.items() if notes.readOnlyHint},
                         {"search", "read_entry", "list_entries"})
        self.assertTrue(listed["delete_entry"].destructiveHint)

    def test_building_an_entry(self):
        async def go():
            await self.tools.start_entry("T", "S", ["a"])
            await self.server.call_tool("submit_outline", {"draft_id": ID, "chapters": OUTLINE})
            await self.server.call_tool(
                "submit_chapter", {"draft_id": ID, "number": 1, "subtopics": [SUBTOPIC], "recap": POINTS})
            await self.tools.draft_status()
        self.authoring.submit.return_value = {"status": "accepted"}
        asyncio.run(go())
        self.authoring.start.assert_called_once_with("T", "S", ["a"], "", "", None)
        outline, chapter = (call.args[1] for call in self.authoring.submit.call_args_list)
        self.assertEqual(outline, {"outline": OUTLINE})
        self.assertEqual((chapter["number"], chapter["omitted"]["table"]), (1, ""))
        self.authoring.status.assert_called_once_with(None)

    def test_keeping_and_finding_entries(self):
        async def go():
            await self.tools.store_summary("T", "C")
            await self.tools.search("q", limit=500)
            await self.tools.read_entry(ID)
            await self.tools.list_entries(missing_image=True)
            await self.tools.update_entry(ID, append="x")
            await self.tools.update_entry_image(ID, file=FileReference(download_url="https://a/b"))
            return await self.tools.delete_entry(ID)
        self.assertEqual(asyncio.run(go()), {"status": "deleted"})
        self.assertEqual(self.service.store.call_args.kwargs["kind"], "summary")
        self.service.search.assert_called_once_with("q", None, None, 30)
        self.service.browse.assert_called_once_with(None, None, 20, 0, True, "newest")
        self.assertEqual(self.service.update.call_args.args, (ID, "x"))
        self.assertEqual(self.service.update_image.call_args.args[1]["file"]["download_url"], "https://a/b")


class BuildTest(unittest.TestCase):
    def test_main_builds_a_server_that_needs_signing_in(self):
        config = AppConfig("postgresql://x", "t" * 32)
        with mock.patch.dict(os.environ, {"LUNA_SSO_URL": "https://auth.example", "UI_PUBLIC_URL": "https://ui.example"}):
            server, indexer = build(config, mock.Mock(), mock.Mock())
        client = TestClient(server.streamable_http_app(), raise_server_exceptions=False)
        self.assertEqual(client.get("/health").status_code, 200)
        self.assertEqual(client.post("/mcp", json={}).status_code, 401)
        self.assertEqual(client.get("/api/entries").status_code, 401)
        self.assertIsNotNone(indexer.service)


if __name__ == "__main__":
    unittest.main()
