"""Check links and fetch images an assistant names, from public addresses only.

The links come from a conversation, so nothing here may reach the home network: each host is resolved once, every
address must be public, and the connection goes to that checked address. Redirects are followed by the same rules.
"""

import ipaddress
import logging
import socket
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit

import httpx

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 8.0
TOTAL_SECONDS = 20.0
MAX_REDIRECTS = 4
MAX_IMAGE_BYTES = 5 * 1024 * 1024
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; LinkCheck/1.0)", "Accept": "*/*", "Accept-Encoding": "identity"}


class Refused(ValueError):
    """The link is not one to fetch."""


class Missing(ValueError):
    """The host does not exist."""


def addresses(host: str, port: int) -> list[str]:
    try:
        return list(dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except socket.gaierror as error:
        if error.errno == socket.EAI_NONAME:
            raise Missing(f"{host} does not exist") from None
        raise httpx.ConnectError(str(error)) from None
    except UnicodeError:
        raise Refused("the host name is not valid") from None


def image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


class PublicWeb:
    def __init__(self, resolve: Callable[[str, int], list[str]] = addresses, transport: httpx.BaseTransport | None = None) -> None:
        self.resolve = resolve
        self.transport = transport

    def target(self, url: str) -> tuple[httpx.URL, str]:
        try:
            parts = urlsplit(url)
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            raise Refused("the link is not valid") from None
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or port not in (80, 443):
            raise Refused("only plain web links are allowed")
        found = self.resolve(parts.hostname, port)
        if not found or not all(
            (ip := ipaddress.ip_address(a.split("%")[0])).is_global and not ip.is_multicast
            and getattr(ip, "ipv4_mapped", None) is None and getattr(ip, "sixtofour", None) is None
            for a in found
        ):
            raise Refused("the link is not on the public web")
        # IPv4 first: containers often have no IPv6 route.
        address = sorted(found, key=lambda a: ":" in a)[0]
        return httpx.URL(url).copy_with(host=address), parts.hostname

    @staticmethod
    def body(response: httpx.Response, limit: int, deadline: float) -> bytes:
        """At most ``limit`` + 1 bytes (or one piece more) of a response, read before the deadline."""
        data = b""
        for piece in response.iter_bytes():
            data += piece
            if len(data) > limit:
                break
            if time.monotonic() > deadline:
                raise httpx.ReadTimeout("too slow")
        return data

    def get(self, url: str, limit: int) -> tuple[int, bytes]:
        """The status, and at most ``limit`` + 1 bytes."""
        deadline = time.monotonic() + TOTAL_SECONDS
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=self.transport, trust_env=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                pinned, host = self.target(url)
                name = f"[{host}]" if ":" in host else host
                with client.stream(
                    "GET", pinned, headers={**HEADERS, "Host": name}, extensions={"sni_hostname": host}
                ) as response:
                    if response.is_redirect and "location" in response.headers:
                        url = urljoin(url, response.headers["location"])
                        continue
                    return response.status_code, self.body(response, limit, deadline) if limit else b""
        raise Refused("it redirects too often")

    def dead(self, url: str) -> bool:
        """Only a certain answer counts: many sites turn away automated visits to pages that do exist."""
        try:
            return self.get(url, 0)[0] in (404, 410)
        except (Refused, Missing):
            return True
        except (httpx.HTTPError, httpx.InvalidURL, OSError):
            return False

    def dead_links(self, urls: list[str]) -> list[str]:
        with ThreadPoolExecutor(8) as pool:
            return [url for url, dead in zip(urls, pool.map(self.dead, urls)) if dead]

    def image(self, url: str) -> tuple[str, bytes] | str:
        try:
            status, data = self.get(url, MAX_IMAGE_BYTES)
        except (Refused, Missing) as error:
            return f"The image {url} cannot be used: {error}"
        except (httpx.HTTPError, httpx.InvalidURL, OSError):
            return f"The image {url} could not be loaded"
        if status != 200:
            return f"The image {url} could not be loaded (HTTP {status})"
        if len(data) > MAX_IMAGE_BYTES:
            return f"The image {url} is larger than 5 MB"
        kind = image_type(data)
        return (kind, data) if kind else f"{url} is not a PNG, JPEG, WebP or GIF file"

    def images(self, urls: list[str]) -> tuple[dict[str, tuple[str, bytes]], list[str]]:
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(self.image, urls))
        return (
            {url: result for url, result in zip(urls, results) if isinstance(result, tuple)},
            [result for result in results if isinstance(result, str)],
        )
