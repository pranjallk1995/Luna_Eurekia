"""Pictures drawn by Luna Sentia's image model: the UI's "Draw a picture" routes and the assistants' tools."""

from __future__ import annotations

from typing import Any

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.services.application import NotFoundError
from app.services.drawings import EntryDrawings


class EurekiaDrawings:
    def __init__(self, mcp: FastMCP, drawings: EntryDrawings) -> None:
        self.drawings = drawings
        mcp.custom_route("/api/drawings", methods=["GET"])(self.availability)
        mcp.custom_route("/api/entries/{entry_id}/drawing", methods=["POST"])(self.start)
        mcp.custom_route("/api/drawings/{drawing_id}", methods=["GET"])(self.state)
        writes = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
        reads = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
        mcp.tool(annotations=writes)(self.draw_entry_image)
        mcp.tool(annotations=reads)(self.get_entry_image_drawing)

    @staticmethod
    async def answer(call: Any, status: int = 200) -> Response:
        try:
            return JSONResponse(await anyio.to_thread.run_sync(call), status_code=status)
        except NotFoundError as error:
            return JSONResponse({"error": str(error)}, status_code=404)
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    async def availability(self, _: Request) -> Response:
        return await self.answer(self.drawings.availability)

    async def start(self, request: Request) -> Response:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        details = body.get("details") if isinstance(body, dict) else ""
        if not isinstance(details, str):
            return JSONResponse({"error": "details must be text."}, status_code=400)
        return await self.answer(lambda: self.drawings.draw(request.path_params["entry_id"], details), 202)

    async def state(self, request: Request) -> Response:
        return await self.answer(lambda: self.drawings.drawing(request.path_params["drawing_id"]))

    async def draw_entry_image(self, entry_id: str, details: str = "") -> dict[str, Any]:
        """Have Luna's own image model (on Luna Sentia, this machine's GPU) draw an entry's picture.

        Use it when the user asks for a picture drawn locally, or when an entry needs a picture and you cannot
        generate images yourself. details optionally describes the one scene it should show; otherwise one that
        stands for the entry's title and summary is drawn, in the look every entry's picture shares. It draws in
        the background, in one to four minutes; once drawn it is stored in Luna Visia and shown on the entry, as
        update_entry_image does. Tell the user it is being drawn; get_entry_image_drawing says how it is going.
        """
        return await anyio.to_thread.run_sync(self.drawings.draw, entry_id, details)

    async def get_entry_image_drawing(self, drawing_id: str) -> dict[str, Any]:
        """How a draw_entry_image drawing is going: queued, reading, drawing, storing, done or failed (with error)."""
        return await anyio.to_thread.run_sync(self.drawings.drawing, drawing_id)
