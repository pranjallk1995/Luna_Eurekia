"""An entry's picture drawn by Luna Sentia's image model on this machine, in the look every entry's picture shares."""

from __future__ import annotations

import base64
from typing import Any

from app.integrations.local_images import LocalDrawings
from app.services.application import IMAGE_STYLE, EurekiaService, NotFoundError

DETAILS_MAX_LENGTH = 300
# Entry pictures are 3:2, like their cards.
ASPECT = 1.5


class EntryDrawings:
    def __init__(self, service: EurekiaService, drawings: LocalDrawings) -> None:
        self.service = service
        self.drawings = drawings

    @staticmethod
    def prompt(entry: dict[str, Any], details: str = "") -> str:
        """One concrete scene for the entry (the person's own, else one that stands for its title and summary),
        then the shared style."""
        scene = details.strip() or (
            f'A single concrete scene that stands for "{entry["title"]}"'
            + (f": {entry['summary'].strip()}" if (entry.get("summary") or "").strip() else "")
        )
        return f"{scene.rstrip('.')}. {IMAGE_STYLE}"

    def availability(self) -> dict[str, Any]:
        return self.drawings.availability()

    def draw(self, entry_id: str, details: str = "") -> dict[str, Any]:
        """Draw the entry's picture in the background; once drawn it is stored in Luna Visia and shown on the entry,
        replacing any picture it had, as update_entry_image does."""
        if len(details) > DETAILS_MAX_LENGTH:
            raise ValueError(f"Describe the picture in at most {DETAILS_MAX_LENGTH} characters.")
        entry = self.service.read(entry_id)

        def keep(picture: bytes) -> dict[str, Any]:
            return self.service.update_image(entry["entry_id"], {"content_base64": base64.b64encode(picture).decode("ascii")})

        return self.drawings.start(str(entry["entry_id"]), self.prompt(entry, details), keep, ASPECT)

    def drawing(self, drawing_id: str) -> dict[str, Any]:
        found = self.drawings.get(drawing_id)
        if found is None:
            raise NotFoundError("No such drawing; it may have finished a while ago.")
        return found
