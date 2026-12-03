"""Entries built part by part: drafts are kept between calls and stored once complete."""

from typing import Any

from psycopg.errors import UniqueViolation

from app.data.drafts import DraftRepository
from app.data.repositories import Row
from app.services.application import EurekiaService, NotFoundError, clean_tags
from app.services.workflow import EntryWorkflow


class AuthoringService:
    def __init__(self, service: EurekiaService, drafts: DraftRepository, workflow: EntryWorkflow) -> None:
        self.service = service
        self.drafts = drafts
        self.workflow = workflow

    def start(
        self, title: str, summary: str, tags: list[str] | None, source: str, source_url: str, entry_id: str | None
    ) -> Row:
        fields = {
            "title": title.strip(), "summary": summary.strip(), "tags": clean_tags(tags), "source": source.strip(),
            "source_url": source_url.strip(), "kind": "chapter",
        }
        # Refuse now what could not be stored at the end.
        self.service.prepare({**fields, "content": "draft"})
        if not fields["summary"]:
            raise ValueError("Give a summary of one or two sentences.")
        if entry_id:
            entry_id = self.service.read(entry_id)["entry_id"]
        self.drafts.prune()
        draft_id = self.drafts.add({"fields": fields, "draft": {"title": fields["title"]}}, entry_id)
        return {"draft_id": draft_id, "status": "waiting", "next": self.workflow.run({"title": title})["request"]}

    def submit(self, draft_id: str, submission: Row) -> Row:
        row = self.row(draft_id)
        if row["stored_entry_id"]:
            return self.stored(row["stored_entry_id"])
        state = self.workflow.run(row["state"]["draft"], submission)
        if state["problems"]:
            return {"draft_id": draft_id, "status": "incomplete", "fix": state["problems"], "next": state["request"]}
        draft = {key: state[key] for key in ("title", "outline", "chapters", "images") if state.get(key) is not None}
        # Checking the web takes a while, so the row is only taken now; a second call meanwhile is told to look again.
        images = self.drafts.advance(row, {**row["state"], "draft": draft}, state["fetched"])
        if images is None:
            raise ValueError("This draft changed meanwhile; call draft_status for what is next.")
        if not state["complete"]:
            return {"draft_id": draft_id, "status": "accepted", "next": state["request"]}
        return self.publish(draft_id)

    def publish(self, draft_id: str) -> Row:
        row = self.row(draft_id)
        content = self.workflow.assemble(row["state"]["draft"])
        prepared, passages = self.service.prepare({**row["state"]["fields"], "content": content})
        try:
            entry_id = self.drafts.publish(row, prepared, passages)
        except UniqueViolation:
            raise ValueError("Another entry already has exactly this text.") from None
        if entry_id is None:
            raise NotFoundError("The entry being rewritten is gone.")
        self.service.wake.set()
        return self.stored(entry_id)

    def stored(self, entry_id: str) -> Row:
        image_url = self.service.read(entry_id)["image_url"]
        return self.service.hinted({"status": "stored", "entry_id": entry_id, "image_url": image_url})

    def status(self, draft_id: str | None) -> Row:
        if not draft_id:
            return {"drafts": self.drafts.unfinished()}
        row = self.row(draft_id)
        if row["stored_entry_id"]:
            return self.stored(row["stored_entry_id"])
        draft = row["state"]["draft"]
        if draft.get("outline") and len(draft["chapters"]) == len(draft["outline"]):
            return self.publish(draft_id)  # Storing it failed last time.
        return {"draft_id": draft_id, "status": "waiting", "next": self.workflow.run(draft)["request"]}

    def image(self, image_id: str) -> Row:
        row = self.drafts.image(self.service.checked_id(image_id))
        if row is None:
            raise NotFoundError("There is no such image.")
        return row

    def row(self, draft_id: str) -> Row:
        row = self.drafts.get(self.service.checked_id(draft_id))
        if row is None:
            raise NotFoundError("There is no such draft; start again with start_entry.")
        return row
