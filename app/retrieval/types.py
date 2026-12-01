"""Shared dataclasses for the retrieval pipeline.

`Candidate` carries a chunk through the stages (fusion score, reranker score, final score and
which rankers found it) so results can be explained and debugged. `RetrievalResult` is what the
tool converts into its response.
"""

from dataclasses import dataclass, field


@dataclass
class Candidate:
    id: str
    text: str
    metadata: dict
    fusion_score: float = 0.0     # normalised 0..1 (RRF + metadata boost)
    rerank_score: float | None = None   # normalised 0..1 (None if reranker skipped/failed)
    final_score: float = 0.0
    found_by: set[str] = field(default_factory=set)


@dataclass
class RetrievalResult:
    chunks: list[Candidate]
    diagnostics: dict
