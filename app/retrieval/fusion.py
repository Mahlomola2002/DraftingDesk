"""Rank fusion and post-processing (pure functions, no I/O).

  * `rrf_fuse`       Weighted Reciprocal Rank Fusion across any number of ranked lists. RRF uses
                     ranks only, so dense similarities and BM25 scores (different scales) combine
                     without calibration.
  * `max_normalize`  Scale scores so the best is 1.0 (so they can be blended with reranker
                     scores). Deliberately NOT min-max: min-max turns tiny RRF gaps between
                     near-equal candidates into 0-vs-1, which would make the metadata boost and
                     the blend meaningless.
  * `metadata_boost` Small bonus when a chunk's template matches the client type / mandate /
                     currency. A boost, not a filter, because templates often lack metadata and
                     a hard filter would return nothing.
  * `limit_per_doc`  Diversity: cap how many chunks may come from one template document.
"""

from collections import defaultdict

from app.retrieval.types import Candidate


def rrf_fuse(rankings: list[tuple[list[str], float]], k: int = 60) -> dict[str, float]:
    """rankings: [(ordered ids best-first, weight), ...] -> {id: fused score}."""
    scores: dict[str, float] = defaultdict(float)
    for ids, weight in rankings:
        for rank, doc_id in enumerate(ids, start=1):
            scores[doc_id] += weight / (k + rank)
    return dict(scores)


def max_normalize(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    top = max(scores.values())
    if top <= 0:
        return {k: 0.0 for k in scores}
    return {k: v / top for k, v in scores.items()}


def metadata_boost(metadata: dict, wanted: dict[str, str | None], per_match: float = 0.08) -> float:
    boost = 0.0
    for key, value in wanted.items():
        if value and str(metadata.get(key, "")).strip().lower() == str(value).strip().lower():
            boost += per_match
    return boost


def limit_per_doc(ranked: list[Candidate], max_per_doc: int) -> list[Candidate]:
    seen: dict[str, int] = defaultdict(int)
    out = []
    for cand in ranked:
        doc = str(cand.metadata.get("doc_id", cand.id))
        if seen[doc] < max_per_doc:
            seen[doc] += 1
            out.append(cand)
    return out
