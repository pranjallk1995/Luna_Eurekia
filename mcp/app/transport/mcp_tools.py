"""The tools an AI assistant stores and finds conversations with."""

from collections.abc import Callable
from typing import Annotated, Any, Literal

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from app.services.application import EurekiaService
from app.services.authoring import AuthoringService
from app.services.drafts import Omitted, OutlineChapter, Points, Subtopic

INSTRUCTIONS = """Luna Eurekia keeps what the user learns in conversations, as Markdown chapters and summaries.
Store only when the user asks ("store this convo", "save this as a chapter"). If the user does not say which, build a
chapter entry. Leave out secrets and passwords.

A chapter entry is a complete, illustrated reference, built in steps. Call start_entry, then do what each result's
"next" asks: submit_outline (chapters, subtopics, questions), then submit_chapter once per chapter (explanations, key
points, a recap, an answer to every question, tables, charts or step diagrams, images, reference links). When the status is "incomplete",
correct everything in "fix" and send that part again. Keep calling, without asking the user between steps, until the
status is "stored"; only then say it is stored. Never store a list of the questions: questions the conversation left
open are to be researched (browse the web) and answered. Every link, image and number must be real and found, never
guessed; keep opinions and uncertainty marked as such. draft_status resumes an unfinished entry. To redo a thin or old
entry, read it and call start_entry with its entry_id.

A summary is the key points only, through store_summary. To add to an entry later, search first and use update_entry's
append. When the user asks what they learned or discussed before, use search and cite the entries by title."""


async def run(call: Callable[[], Any]) -> Any:
    # A worker thread, which carries along whose request this is.
    return await anyio.to_thread.run_sync(call)


class EurekiaMCPTools:
    def __init__(self, mcp: FastMCP, service: EurekiaService, authoring: AuthoringService) -> None:
        self.service = service
        self.authoring = authoring
        reads = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
        writes = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
        destroys = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
        # Checks links and fetches images on the web; with an entry_id, replaces that entry at the end.
        builds = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=True)
        mcp.tool(annotations=builds)(self.start_entry)
        mcp.tool(annotations=writes)(self.submit_outline)
        mcp.tool(annotations=builds)(self.submit_chapter)
        mcp.tool(annotations=writes)(self.draft_status)
        mcp.tool(annotations=writes)(self.store_summary)
        mcp.tool(annotations=reads)(self.search)
        mcp.tool(annotations=reads)(self.read_entry)
        mcp.tool(annotations=reads)(self.list_entries)
        mcp.tool(annotations=destroys)(self.update_entry)
        mcp.tool(annotations=destroys)(self.delete_entry)

    async def start_entry(
        self,
        title: str,
        summary: str,
        tags: list[str] | None = None,
        source: str = "",
        source_url: str = "",
        entry_id: str | None = None,
    ) -> dict[str, Any]:
        """Start a chapter entry from this conversation, when the user asks to store it. Then do what "next" asks.

        summary is one or two sentences, tags are 2-6 short topics, source is the assistant ("Claude", "ChatGPT"),
        source_url the conversation's link if known. entry_id rewrites that entry instead of adding one; the old
        text stays until the new one is complete.
        """
        return await run(lambda: self.authoring.start(title, summary, tags, source, source_url, entry_id))

    async def submit_outline(
        self, draft_id: str, chapters: Annotated[list[OutlineChapter], Field(min_length=1, max_length=12)]
    ) -> dict[str, Any]:
        """The entry's chapters, their subtopics, and the questions each subtopic answers: everything the user asked."""
        outline = [chapter.model_dump() for chapter in chapters]
        return await run(lambda: self.authoring.submit(draft_id, {"outline": outline}))

    async def submit_chapter(
        self,
        draft_id: str,
        number: int,
        subtopics: Annotated[list[Subtopic], Field(min_length=1, max_length=8)],
        recap: Points,
        omitted: Omitted | None = None,
    ) -> dict[str, Any]:
        """One complete chapter: for each outlined subtopic its full explanation, key points, an answer to every question, tables,
        charts, step diagrams, images and reference links. recap sums up the chapter's crucial
        points as statements, not questions. The entry is stored with its last chapter (status "stored").
        """
        sent = {
            "number": number, "recap": recap, "subtopics": [subtopic.model_dump() for subtopic in subtopics],
            "omitted": (omitted or Omitted()).model_dump(),
        }
        return await run(lambda: self.authoring.submit(draft_id, sent))

    async def draft_status(self, draft_id: str | None = None) -> dict[str, Any]:
        """What an unfinished entry needs next; without draft_id, the unfinished entries."""
        return await run(lambda: self.authoring.status(draft_id))

    async def store_summary(
        self, title: str, content: str, summary: str = "", tags: list[str] | None = None, source: str = "",
        source_url: str = "",
    ) -> dict[str, Any]:
        """Store the key points of this conversation, only when the user asks for a summary; otherwise start_entry.

        content is Markdown with ## headings, stating what was learned, with reference links. The same text is never
        stored twice (status "already_stored").
        """
        return await run(lambda: self.service.store(
            title=title, content=content, kind="summary", summary=summary, tags=tags, source=source,
            source_url=source_url))

    async def search(
        self, query: str, kind: Literal["chapter", "summary"] | None = None, tags: list[str] | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        """Find passages in stored entries by meaning and by words. Read a whole entry with read_entry."""
        return await run(lambda: self.service.search(query, kind, tags, limit))

    async def read_entry(self, entry_id: str) -> dict[str, Any]:
        """One whole entry, with its Markdown content."""
        return await run(lambda: self.service.read(entry_id))

    async def list_entries(
        self, kind: Literal["chapter", "summary"] | None = None, tags: list[str] | None = None, limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Stored entries, the latest changed first, without their content. tags must all match."""
        return await run(lambda: self.service.browse(kind, tags, limit, offset))

    async def update_entry(
        self,
        entry_id: str,
        append: str | None = None,
        title: str | None = None,
        content: str | None = None,
        kind: Literal["chapter", "summary"] | None = None,
        summary: str | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Change an entry. append adds Markdown at its end; content replaces all its text, so read it first."""
        return await run(lambda: self.service.update(
            entry_id, append, title=title, content=content, kind=kind, summary=summary, tags=tags))

    async def delete_entry(self, entry_id: str) -> dict[str, str]:
        """Delete an entry for good. Only when the user asks for that entry to be deleted."""
        await run(lambda: self.service.delete(entry_id))
        return {"status": "deleted"}
