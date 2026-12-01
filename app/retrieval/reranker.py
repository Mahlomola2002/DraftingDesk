"""LLM reranker (Ollama, default `qwen3.5:4b`).

Ollama has no dedicated rerank endpoint, so relevance scoring is done by an LLM in ONE listwise
call: the model sees the client situation plus the numbered candidate chunks and returns a
0-10 score for each, as structured JSON (enforced with Ollama's `format` JSON schema, thinking
disabled for speed and clean output). Candidates are relabelled 0..N-1 so the model cannot
return an unknown id.

The reranker judges usefulness as a *structure and tone reference* for the section, not factual
overlap. It never raises: on timeout, a bad response or an unreachable server it returns None
and the caller keeps the fusion order, so retrieval degrades gracefully.
"""

import asyncio
import logging
from typing import Optional

import ollama

from app.config import get_settings
from app.domain.jsonutil import coerce_json
from app.retrieval.types import Candidate

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "score": {"type": "integer", "minimum": 0, "maximum": 10},
                },
                "required": ["id", "score"],
            },
        }
    },
    "required": ["scores"],
}

SYSTEM = (
    "You rate example texts for an investment-proposal writer. For each numbered EXAMPLE, give a "
    "relevance score from 0 to 10 for how useful it is as a reference for writing {section_desc} "
    "for the CLIENT SITUATION. 10 = same kind of client and purpose, and a structure and tone "
    "worth following. 0 = irrelevant or a different kind of section. Judge fit of situation, "
    "purpose, structure and tone. Ignore specific names and numbers. Return JSON with a score "
    "for every example."
)


class LlmReranker:
    def __init__(self, client=None, model: Optional[str] = None,
                 timeout_s: Optional[float] = None, snippet_chars: int = 500) -> None:
        settings = get_settings()
        self._client = client or ollama.AsyncClient(host=settings.ollama_api_base)
        self._model = model or settings.rerank_model or settings.llm_model
        self._timeout = timeout_s or settings.rerank_timeout_s
        self._snippet = snippet_chars

    async def score(self, section_desc: str, context: str,
                    candidates: list[Candidate]) -> Optional[dict[str, float]]:
        """Return {candidate.id: 0..1} or None if scoring failed."""
        if not candidates:
            return {}
        examples = "\n\n".join(
            f"EXAMPLE {i}:\n{c.text[: self._snippet]}" for i, c in enumerate(candidates)
        )
        messages = [
            {"role": "system", "content": SYSTEM.format(section_desc=section_desc)},
            {"role": "user", "content": f"CLIENT SITUATION:\n{context}\n\n{examples}"},
        ]
        try:
            response = await asyncio.wait_for(
                self._client.chat(
                    model=self._model, messages=messages, format=SCHEMA, think=False,
                    options={"temperature": 0.0},
                ),
                timeout=self._timeout,
            )
            raw = coerce_json(response["message"]["content"])
            by_index = {int(r["id"]): float(r["score"]) for r in raw.get("scores", [])}
        except Exception as exc:  # network, timeout, malformed JSON ...
            log.warning("Reranker failed, using fusion order: %s", exc)
            return None
        if not by_index:
            return None
        # Candidates the model skipped get the neutral midpoint rather than 0.
        return {
            c.id: max(0.0, min(10.0, by_index.get(i, 5.0))) / 10.0
            for i, c in enumerate(candidates)
        }
