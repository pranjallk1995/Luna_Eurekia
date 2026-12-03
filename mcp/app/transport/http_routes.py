"""The REST routes behind the web UI; LunaMCP checks the token and the person first."""

from collections.abc import Callable
from typing import Any

import anyio
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response

from app.core.config import AppConfig
from app.services.application import KINDS, EurekiaService, NotFoundError
from app.services.authoring import AuthoringService
from app.transport.branding import ServerBranding

EDITABLE = {"title": str, "summary": str, "content": str, "kind": str, "tags": list}
ICON_HEADERS = {"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"}


class EurekiaHTTPRoutes:
    def __init__(self, mcp: FastMCP, service: EurekiaService, authoring: AuthoringService, branding: ServerBranding) -> None:
        self.service = service
        self.authoring = authoring
        self.branding = branding
        mcp.custom_route("/", methods=["GET"])(self.home)
        mcp.custom_route("/favicon.ico", methods=["GET"])(self.favicon)
        mcp.custom_route("/icons/{name}", methods=["GET"])(self.icon)
        mcp.custom_route("/health", methods=["GET"])(self.health)
        mcp.custom_route("/api/entries", methods=["GET"])(self.entries)
        mcp.custom_route("/api/search", methods=["GET"])(self.search)
        mcp.custom_route("/api/images/{image_id}", methods=["GET"])(self.image)
        mcp.custom_route("/api/tags", methods=["GET"])(self.tags)
        mcp.custom_route("/api/entries/{entry_id}", methods=["GET", "PUT", "DELETE"])(self.entry)

    @staticmethod
    async def answer(call: Callable[[], Any]) -> Response:
        try:
            return JSONResponse(await anyio.to_thread.run_sync(call))
        except NotFoundError as error:
            return JSONResponse({"error": str(error)}, status_code=404)
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    # Icons for MCP connector clients that fetch them by URL.
    async def home(self, _: Request) -> Response:
        return HTMLResponse(self.branding.home_page(), headers=ICON_HEADERS)

    async def favicon(self, _: Request) -> Response:
        return FileResponse(self.branding.favicon_path(), media_type="image/x-icon", headers=ICON_HEADERS)

    async def icon(self, request: Request) -> Response:
        try:
            path = self.branding.icon_path(request.path_params["name"])
        except FileNotFoundError:
            return JSONResponse({"error": "Not found."}, status_code=404)
        return FileResponse(path, media_type="image/png", headers=ICON_HEADERS)

    @staticmethod
    async def health(_: Request) -> Response:
        return JSONResponse({"status": "ok"})

    @staticmethod
    def filters(request: Request) -> dict[str, Any]:
        kind = request.query_params.get("kind")
        return {"kind": kind if kind in KINDS else None, "tags": request.query_params.getlist("tag")}

    async def entries(self, request: Request) -> Response:
        def call() -> Any:
            return self.service.browse(
                **self.filters(request), limit=20, offset=int(request.query_params.get("offset", "0")),
                sort=request.query_params.get("sort", "newest"))
        return await self.answer(call)

    async def search(self, request: Request) -> Response:
        return await self.answer(
            lambda: self.service.search(request.query_params.get("q", ""), **self.filters(request), limit=60,
                                        per_entry=AppConfig.PAGE_PASSAGES_PER_ENTRY))

    async def image(self, request: Request) -> Response:
        try:
            row = await anyio.to_thread.run_sync(lambda: self.authoring.image(request.path_params["image_id"]))
        except NotFoundError as error:
            return JSONResponse({"error": str(error)}, status_code=404)
        return Response(bytes(row["data"]), media_type=row["media_type"], headers={"X-Content-Type-Options": "nosniff"})

    async def tags(self, _: Request) -> Response:
        return await self.answer(lambda: {"tags": self.service.entries.tags()})

    async def entry(self, request: Request) -> Response:
        entry_id = request.path_params["entry_id"]
        if request.method == "GET":
            return await self.answer(lambda: self.service.read(entry_id))
        if request.method == "DELETE":
            return await self.answer(lambda: self.service.delete(entry_id) or {"status": "deleted"})
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or not all(
            isinstance(body[key], kind) for key, kind in EDITABLE.items() if key in body
        ) or not all(isinstance(tag, str) for tag in body.get("tags", [])):
            return JSONResponse({"error": "That change could not be read."}, status_code=400)
        changes = {key: body[key] for key in EDITABLE if key in body}
        return await self.answer(lambda: self.service.update(entry_id, **changes))
