"""Embedder protocol and lazy CPU FastEmbed provider (384-dim, zero extra API key)."""

import asyncio
import logging
import threading
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    async def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, query: str) -> list[float]: ...


class FastEmbedProvider:
    """Lazy singleton wrapper around fastembed.TextEmbedding run via asyncio.to_thread."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        cache_dir: str | None = None,
        threads: int = 2,
    ) -> None:
        self._model_name = model_name
        self._cache_dir = cache_dir or None
        self._threads = threads
        self._model: Any = None
        self._lock = threading.Lock()

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                logger.info(
                    "Loading FastEmbed model=%s cache_dir=%s threads=%d",
                    self._model_name,
                    self._cache_dir or "default",
                    self._threads,
                )
                self._model = TextEmbedding(
                    model_name=self._model_name,
                    cache_dir=self._cache_dir,
                    threads=self._threads,
                )
        return self._model

    def _encode_passages_sync(self, texts: list[str], batch_size: int = 64) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = list(model.passage_embed(texts, batch_size=batch_size))
        return [vec.tolist() for vec in vectors]

    def _encode_query_sync(self, query: str) -> list[float]:
        model = self._get_model()
        vec = next(iter(model.query_embed(query)))
        result: list[float] = vec.tolist()
        return result

    async def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return await asyncio.to_thread(self._encode_passages_sync, texts)

    async def embed_query(self, query: str) -> list[float]:
        return await asyncio.to_thread(self._encode_query_sync, query)

    def model_info(self) -> dict[str, Any]:
        return {
            "model_name": self._model_name,
            "cache_dir": self._cache_dir or "default_temp",
            "threads": self._threads,
            "loaded": self._model is not None,
        }
