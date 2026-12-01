"""Embedding client backed by Ollama (default model: `qwen3-embedding:0.6b`).

Wraps the Ollama embed API. Qwen3-Embedding is instruction-aware: *queries* should be wrapped
as `Instruct: <task>\\nQuery: <text>` while *documents* are embedded as plain text, which
measurably improves retrieval. `embed_documents` and `embed_queries` encode that difference so
callers cannot mix it up. Both have async variants so retrieval does not block the event loop.
Run `ollama pull qwen3-embedding:0.6b` first.
"""

import ollama

from app.config import get_settings

DEFAULT_TASK = (
    "Given a description of a client meeting, retrieve example investment proposal text "
    "that best fits the situation"
)


def format_query(text: str, task: str = DEFAULT_TASK) -> str:
    return f"Instruct: {task}\nQuery: {text}"


class OllamaEmbedder:
    def __init__(self, host: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self._host = host or settings.ollama_api_base
        self._model = model or settings.embedding_model
        self._client = ollama.Client(host=self._host)
        self._aclient = ollama.AsyncClient(host=self._host)

    @property
    def model(self) -> str:
        return self._model

    # documents -------------------------------------------------------------------------
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return [list(v) for v in self._client.embed(model=self._model, input=texts)["embeddings"]]

    # queries ---------------------------------------------------------------------------
    def embed_queries(self, texts: list[str], task: str = DEFAULT_TASK) -> list[list[float]]:
        if not texts:
            return []
        inputs = [format_query(t, task) for t in texts]
        return [list(v) for v in self._client.embed(model=self._model, input=inputs)["embeddings"]]

    async def aembed_queries(self, texts: list[str], task: str = DEFAULT_TASK) -> list[list[float]]:
        if not texts:
            return []
        inputs = [format_query(t, task) for t in texts]
        response = await self._aclient.embed(model=self._model, input=inputs)
        return [list(v) for v in response["embeddings"]]
