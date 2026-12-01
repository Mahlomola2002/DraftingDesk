"""Template retrieval for drafting and the ADK template tool.

The public tool accepts only the SECTION it is drafting. The search text itself (adviser query,
notes, follow-up answers, and the client type / mandate / currency already extracted) is read
from the ADK session state through `tool_context`, so a small LLM never has to copy long notes
into a tool call. Retrieval is hybrid (dense + BM25), fused with RRF and reranked; see
`app/retrieval/hybrid.py`.

Returns a few ranked chunks plus a reminder that templates are for structure and tone only.
Never raises: on failure it returns an empty result so drafting can continue without examples.
"""

import logging
from functools import lru_cache
from typing import Any

from google.adk.tools import ToolContext

from app.config import get_settings
from app.retrieval.hybrid import HybridRetriever
from app.templates_store.store import get_template_store

log = logging.getLogger(__name__)

VALID_SECTIONS = ["introduction", "needs", "about", "process", "rationale", "risk_profile"]
# Keep the tool result small enough for a local model to read and then return its draft in the
# same turn. The drafter uses one style reference, not a full template pack.
MAX_CHUNKS = 2
MAX_CHARS = 900
REMINDER = ("Use these examples for structure and tone ONLY. Do not copy names, figures or "
            "facts from them.")


@lru_cache
def get_retriever() -> HybridRetriever:
    # Drafting already has an LLM call in flight. Keep template lookup retrieval-only so a
    # single draft does not become an LLM -> reranker -> LLM chain on a local machine.
    settings = get_settings().model_copy(
        update={"rerank_mode": "none", "retrieval_dense_k": 0}
    )
    return HybridRetriever(get_template_store(), settings=settings)


async def retrieve_template_examples(state: dict[str, Any]) -> str:
    """Return a small, fast style context for the drafter.

    This deliberately uses the same indexed template store as the public tool, but runs before
    the LLM call. The drafter therefore receives examples as context instead of having to make
    a tool call and then recover a final JSON response in the same turn.
    """
    fields = state.get("extracted_fields") or {}
    try:
        result = await get_retriever().retrieve(
            section="introduction",
            user_query=state.get("query"),
            notes=state.get("notes"),
            addendum=state.get("notes_addendum"),
            client_name=fields.get("clientName"),
            client_type=fields.get("goalAssessment.clientType"),
            mandate_type=fields.get("goalAssessment.mandateType"),
            currency=fields.get("goalAssessment.currency"),
            top_k=MAX_CHUNKS,
        )
    except Exception:
        log.exception("Template retrieval failed while preparing draft context")
        return ""

    return "\n\n".join(
        f"EXAMPLE {index} ({chunk.metadata.get('filename') or 'template'}):\n"
        f"{chunk.text[:MAX_CHARS]}"
        for index, chunk in enumerate(result.chunks, start=1)
    )


async def retrieve_templates(section: str, tool_context: ToolContext) -> dict:
    """Retrieve ranked example text from company proposal templates for one section.

    The search automatically uses the adviser's query and meeting notes, so only the section
    is needed.

    Args:
        section: Section being drafted. One of: introduction, needs, about, process,
            rationale, risk_profile.

    Returns:
        A dict with status, ranked example chunks (text, source, relevance) and a usage note.
    """
    name = section.strip().lower().replace(" ", "_").replace("-", "_")
    if name not in VALID_SECTIONS:
        return {"status": "error", "error": f"Unknown section '{section}'. "
                f"Use one of {VALID_SECTIONS}.", "chunks": []}

    state = tool_context.state
    fields = state.get("extracted_fields") or {}
    try:
        result = await get_retriever().retrieve(
            section=name,
            user_query=state.get("query"),
            notes=state.get("notes"),
            addendum=state.get("notes_addendum"),
            client_name=fields.get("clientName"),
            client_type=fields.get("goalAssessment.clientType"),
            mandate_type=fields.get("goalAssessment.mandateType"),
            currency=fields.get("goalAssessment.currency"),
        )
    except Exception as exc:  # retrieval must never crash drafting
        log.exception("Template retrieval failed")
        return {"status": "error", "error": str(exc), "chunks": []}

    return {
        "status": "success",
        "section": name,
        "note": REMINDER,
        "chunks": [
            {"text": c.text[:MAX_CHARS], "source": c.metadata.get("filename"),
             "relevance": round(c.final_score, 2)}
            for c in result.chunks[:MAX_CHUNKS]
        ],
        "diagnostics": result.diagnostics,
    }
