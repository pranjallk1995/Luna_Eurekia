"""Validated settings, read from the environment."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar


@dataclass(frozen=True)
class AppConfig:
    ASSET_DIR: ClassVar[Path] = Path(__file__).resolve().parents[1] / "assets"
    MAX_CONTENT_CHARS: ClassVar[int] = 500_000
    PASSAGE_CHARS: ClassVar[int] = 1200
    # The vector size of qwen3-embedding:0.6b, which the passages table is made for.
    EMBEDDING_DIMENSIONS: ClassVar[int] = 1024
    EMBEDDING_BATCH: ClassVar[int] = 16
    EMBEDDING_TIMEOUT_SECONDS: ClassVar[float] = 120.0
    # A search does not wait long for a busy GPU: it falls back to matching words.
    QUERY_TIMEOUT_SECONDS: ClassVar[float] = 15.0
    INDEX_POLL_SECONDS: ClassVar[float] = 30.0
    SEARCH_CANDIDATES: ClassVar[int] = 40
    # The page shows one result per entry, so one long entry must not use up the candidates.
    PAGE_CANDIDATES: ClassVar[int] = 400
    PAGE_PASSAGES_PER_ENTRY: ClassVar[int] = 3
    RRF_K: ClassVar[int] = 60
    # Passages less similar than this are no meaning match. With qwen3-embedding:0.6b, unrelated ones reached 0.29.
    MIN_SIMILARITY: ClassVar[float] = 0.30
    DB_POOL_MAX_SIZE: ClassVar[int] = 8

    database_url: str
    api_token: str
    ollama_url: str = "http://luna-sentia-ollama:11434"
    embedding_model: str = "qwen3-embedding:0.6b"
    # Luna Visia keeps the pictures entries show; a blank token leaves storing them off.
    visia_api_url: str = "http://luna-visia-mcp:8000"
    visia_companion_token: str = ""
    # Luna Sentia's image model, which draws entry pictures on this machine ("" = off).
    imagegen_url: str = "http://luna-sentia-imagegen:8000"
    mcp_public_url: str = "http://localhost:18008"
    host: str = "0.0.0.0"
    port: int = 8000

    @classmethod
    def from_env(cls) -> "AppConfig":
        token = os.getenv("LUNAEUREKIA_API_TOKEN", "").strip()
        if len(token) < 32:
            raise RuntimeError("LUNAEUREKIA_API_TOKEN must contain at least 32 characters.")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            api_token=token,
            ollama_url=os.getenv("OLLAMA_URL", cls.ollama_url).rstrip("/"),
            embedding_model=os.getenv("EMBEDDING_MODEL", cls.embedding_model),
            visia_api_url=os.getenv("LUNAVISIA_API_URL", cls.visia_api_url).strip().rstrip("/"),
            visia_companion_token=os.getenv("LUNAVISIA_COMPANION_TOKEN", "").strip(),
            imagegen_url=os.getenv("SENTIA_IMAGEGEN_URL", cls.imagegen_url).strip().rstrip("/"),
            mcp_public_url=os.getenv("MCP_PUBLIC_URL", cls.mcp_public_url).strip().rstrip("/"),
        )
