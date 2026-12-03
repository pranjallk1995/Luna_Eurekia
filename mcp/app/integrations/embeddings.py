"""Text embeddings from Luna Sentia's Ollama."""

import httpx

from app.core.config import AppConfig


class OllamaEmbedder:
    """Qwen3 embeddings: a question carries a task instruction, a stored passage does not."""

    QUERY_TASK = "Given a question or topic, retrieve passages from the person's stored conversations about it"

    def __init__(self, base_url: str, model: str, transport: httpx.BaseTransport | None = None) -> None:
        self.url = f"{base_url}/api/embed"
        self.model = model
        self.client = httpx.Client(transport=transport)

    def _embed(self, texts: list[str], timeout: float) -> list[list[float]]:
        response = self.client.post(
            self.url, json={"model": self.model, "input": texts, "truncate": True}, timeout=timeout
        )
        response.raise_for_status()
        vectors = response.json()["embeddings"]
        if len(vectors) != len(texts) or any(len(v) != AppConfig.EMBEDDING_DIMENSIONS for v in vectors):
            raise ValueError(f"{self.model} did not return one {AppConfig.EMBEDDING_DIMENSIONS}-number vector per text.")
        return vectors

    def passages(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, AppConfig.EMBEDDING_TIMEOUT_SECONDS)

    def query(self, text: str) -> list[float]:
        return self._embed([f"Instruct: {self.QUERY_TASK}\nQuery: {text}"], AppConfig.QUERY_TIMEOUT_SECONDS)[0]
