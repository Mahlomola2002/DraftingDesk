"""Turn the adviser's query + notes into search queries.

The draft agent only supplies a *section*; the actual search text comes from session state so
a small LLM never has to copy long notes into a tool argument. This module builds:
  * a "query" ranker (only when the adviser typed a query; it gets a higher weight because it
    states intent, e.g. "income-focused proposal for a retiree trust"),
  * a "notes" ranker (a digest of the meeting notes + any follow-up answers).
Each ranker has dense text (for the embedding model) and keyword tokens (for BM25).

Specifics are stripped before searching (amounts, emails, phones, the client's name): templates
are masked at ingestion, and we want to match on the *situation* (client type, goals, tone),
not on figures that cannot appear in templates.
"""

import re
from dataclasses import dataclass, field

from app.retrieval.keyword import tokenize, top_terms
from app.templates_store.ingest import sanitise

_PLACEHOLDER = re.compile(r"\[(?:EMAIL|PHONE|AMOUNT|CLIENT)\]")

SECTION_DESCRIPTIONS = {
    "introduction": "the introduction / cover letter",
    "needs": "the client's needs and objectives",
    "about": "the about-the-firm section",
    "process": "the investment process",
    "rationale": "the strategy rationale",
    "risk_profile": "the risk profile",
}


@dataclass
class RankerQuery:
    name: str            # "query" | "notes" | "section"
    dense_text: str
    tokens: list[str]
    weight: float


@dataclass
class SearchQueries:
    section: str
    rankers: list[RankerQuery] = field(default_factory=list)
    rerank_context: str = ""
    used_user_query: bool = False


def strip_specifics(text: str, client_name: str | None = None) -> str:
    text = sanitise(text, [client_name] if client_name else None)
    text = _PLACEHOLDER.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def digest(text: str, max_chars: int) -> str:
    """Trim to max_chars, preferring a sentence boundary."""
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    end = max(cut.rfind(". "), cut.rfind("; "), cut.rfind("\n"))
    return cut[: end + 1] if end > max_chars * 0.5 else cut


def build_search_queries(
    section: str,
    user_query: str | None,
    notes: str | None,
    addendum: str | None = None,
    client_name: str | None = None,
    query_weight: float = 1.5,
    max_notes_chars: int = 1200,
) -> SearchQueries:
    section_desc = SECTION_DESCRIPTIONS.get(section, section)
    query = strip_specifics(user_query or "", client_name)
    notes_text = strip_specifics(" ".join(p for p in (notes, addendum) if p), client_name)
    notes_text = digest(notes_text, max_notes_chars)

    result = SearchQueries(section=section)
    if query:
        result.used_user_query = True
        result.rankers.append(RankerQuery(
            name="query", dense_text=f"{section_desc}: {query}",
            tokens=tokenize(query), weight=query_weight))
    if notes_text:
        result.rankers.append(RankerQuery(
            name="notes", dense_text=f"{section_desc} for this client: {notes_text}",
            tokens=top_terms(notes_text), weight=1.0))
    if not result.rankers:  # nothing to go on: fall back to the section itself
        result.rankers.append(RankerQuery(
            name="section", dense_text=section_desc, tokens=tokenize(section_desc), weight=1.0))

    result.rerank_context = digest(
        " ".join(p for p in (query, notes_text) if p), 900) or section_desc
    return result
