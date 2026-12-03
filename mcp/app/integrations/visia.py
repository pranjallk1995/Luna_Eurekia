"""Entries' pictures, stored in Luna Visia and tagged "luna eurekia" there."""

import re
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core import tenancy

TAGS = ("luna eurekia",)
PUBLIC_PATH = re.compile(r"/api/public/images/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/?", re.IGNORECASE)
# Visia captions a new image with its vision model before answering.
TIMEOUT_SECONDS = 300.0
ATTEMPTS = 2


class VisiaImages:
    def __init__(self, api_url: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self.api_url = api_url
        self.token = token
        self.transport = transport

    def keep(self, name: str, tags: list[str], source: dict[str, Any]) -> dict[str, Any]:
        """The Visia image a link names, or a new one stored from the source; raises unless Visia has it."""
        image_id = self.image_id(source.get("image_url"))
        if image_id:
            return self.linked(image_id)
        return self.post("/api/companion/images", {"name": name, "tags": [*TAGS, *tags[:5]], **source})

    @staticmethod
    def image_id(url: Any) -> str | None:
        parsed = urlparse(url) if isinstance(url, str) else None
        match = PUBLIC_PATH.fullmatch(parsed.path) if parsed and parsed.scheme in ("http", "https") else None
        return match[1].lower() if match else None

    def linked(self, image_id: str) -> dict[str, Any]:
        # Visia's own address for it, not the one given: the link may name another host.
        images = self.request("GET", "/api/metadata")["images"]
        found = next((i for i in images if str(i["image_id"]).lower() == image_id and not i.get("hidden")), None)
        if found is None:
            raise ValueError("Luna Visia has no such image.")
        result = self.post("/api/companion/images/tags", {"image_ids": [image_id], "tags": list(TAGS)})
        if result.get("failed"):
            raise ValueError(f"Luna Visia could not tag the image: {result['failed'][0].get('error')}")
        return {"status": "linked", "name": found["name"], "image_id": image_id, "public_url": found["public_url"]}

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", path, body)

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.token:
            raise ValueError("Luna Visia is not set up: set the same LUNAVISIA_COMPANION_TOKEN in Eurekia and Visia.")
        headers = {"Authorization": f"Bearer {self.token}", tenancy.USER_HEADER: tenancy.current()}
        failure = ""
        for _ in range(ATTEMPTS):  # Visia answers the same bytes with the image it has, so a retry adds nothing.
            try:
                with httpx.Client(timeout=TIMEOUT_SECONDS, transport=self.transport) as client:
                    response = client.request(method, f"{self.api_url}{path}", json=body, headers=headers)
            except httpx.TransportError as error:
                failure = f"{type(error).__name__}: {error}"
                continue
            if response.status_code < 500:
                break
            failure = f"HTTP {response.status_code}"
        else:
            raise ValueError(f"Luna Visia could not be used ({failure}); try again.")
        if response.status_code == 401:
            raise ValueError("Luna Visia rejected LUNAVISIA_COMPANION_TOKEN; set the same value in both apps.")
        if response.status_code >= 400:
            try:
                detail = response.json().get("error")
            except ValueError:
                detail = None
            raise ValueError(f"Luna Visia refused the image: {detail or f'HTTP {response.status_code}'}")
        return response.json()
