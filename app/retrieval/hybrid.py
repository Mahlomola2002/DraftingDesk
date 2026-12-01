"""Hybrid retriever: dense + keyword search, RRF fusion, metadata boost, rerank.

Pipeline for one section:
  1. Build rankers from the adviser's query (if any) and the notes (`query_builder`).
  2. Dense search: one embedding query per ranker (Qwen3-Embedding, instruction-formatted).
  3. Keyword search: BM25 over the section's chunks, one query per ranker.
  4. Weighted RRF over all rankings (the adviser's query ranks count more than the notes).
  5. Take the top `rerank_candidates`, add a small client-type/mandate/currency boost.
  6. Rerank those with the LLM reranker and blend with the fusion score
     (final = blend * rerank + (1 - blend) * fusion). If reranking fails, fusion order is kept.
  7. Enforce diversity (max chunks per template document) and return the top-k.
If a section has no chunks (templates whose headings were not recognised), it falls back to
searching all sections. Results are cached per (section, query context, store version) so the
critique loop's redrafts do not repeat embedding and reranking work.
"""

import asyncio
import hashlib
from typing import Optional

from app.config import Settings, get_settings
from app.retrieval import fusion
from app.retrieval.keyword import BM25Index
from app.retrieval.query_builder import SECTION_DESCRIPTIONS, build_search_queries
from app.retrieval.reranker import LlmReranker
from app.retrieval.types import Candidate, RetrievalResult


class HybridRetriever:
    def __init__(self, store, reranker=None, settings: Optional[Settings] = None) -> None:
        self._store = store
        self._settings = settings or get_settings()
        self._reranker = reranker if reranker is not None else (
            LlmReranker() if self._settings.rerank_mode == "llm" else None)
        self._bm25_cache: dict[tuple, tuple[list[dict], BM25Index]] = {}
        self._result_cache: dict[tuple, RetrievalResult] = {}

    # ---- keyword corpus -----------------------------------------------------------------
    def _corpus(self, section: Optional[str]) -> tuple[list[dict], BM25Index]:
        key = (section, self._store.version)
        if key not in self._bm25_cache:
            self._bm25_cache = {k: v for k, v in self._bm25_cache.items()
                                if k[1] == self._store.version}  # drop stale versions
            chunks = self._store.get_chunks(section)
            self._bm25_cache[key] = (chunks, BM25Index([c["text"] for c in chunks]))
        return self._bm25_cache[key]

    # ---- main entry ---------------------------------------------------------------------
    async def retrieve(
        self,
        section: str,
        user_query: Optional[str] = None,
        notes: Optional[str] = None,
        addendum: Optional[str] = None,
        client_name: Optional[str] = None,
        client_type: Optional[str] = None,
        mandate_type: Optional[str] = None,
        currency: Optional[str] = None,
        top_k: Optional[int] = None,
    ) -> RetrievalResult:
        s = self._settings
        top_k = top_k or s.retrieval_top_k
        queries = build_search_queries(
            section, user_query, notes, addendum, client_name, s.retrieval_query_weight)

        cache_key = (section, hashlib.sha1(
            "|".join([queries.rerank_context, client_type or "", mandate_type or "",
                      currency or "", str(top_k)]).encode()).hexdigest(), self._store.version)
        if cache_key in self._result_cache:
            return self._result_cache[cache_key]

        diagnostics: dict = {"used_user_query": queries.used_user_query,
                             "rankers": [r.name for r in queries.rankers]}

        # Section filter, with fallback when the section has no chunks.
        chunks, index = await asyncio.to_thread(self._corpus, section)
        section_filter: Optional[str] = section
        if not chunks:
            chunks, index = await asyncio.to_thread(self._corpus, None)
            section_filter = None
            diagnostics["fallback_all_sections"] = True
        if not chunks:
            diagnostics["empty_store"] = True
            return RetrievalResult(chunks=[], diagnostics=diagnostics)
        by_id = {c["id"]: c for c in chunks}

        rankings: list[tuple[list[str], float]] = []
        found_by: dict[str, set[str]] = {}
        # A zero dense_k is useful for latency-sensitive callers such as the drafting tool:
        # keyword retrieval still gives section-aware examples without another Ollama call.
        if s.retrieval_dense_k > 0:
            embeddings = await self._store.embedder.aembed_queries(
                [r.dense_text for r in queries.rankers])
            dense_hits = await asyncio.gather(*[
                asyncio.to_thread(self._store.dense_search, emb, s.retrieval_dense_k,
                                  section_filter)
                for emb in embeddings])
            for ranker, hits in zip(queries.rankers, dense_hits):
                ids = [h["id"] for h in hits]
                rankings.append((ids, ranker.weight))
                for i in ids:
                    by_id.setdefault(i, next(h for h in hits if h["id"] == i))
                    found_by.setdefault(i, set()).add(f"dense:{ranker.name}")

        # Keyword rankings
        for ranker in queries.rankers:
            top = index.top(ranker.tokens, s.retrieval_keyword_k)
            ids = [chunks[i]["id"] for i, _ in top]
            rankings.append((ids, ranker.weight))
            for i in ids:
                found_by.setdefault(i, set()).add(f"bm25:{ranker.name}")

        # Fusion + metadata boost
        fused = fusion.max_normalize(fusion.rrf_fuse(rankings, s.retrieval_rrf_k))
        wanted = {"clientType": client_type, "mandateType": mandate_type, "currency": currency}
        candidates = [
            Candidate(id=i, text=by_id[i]["text"], metadata=by_id[i]["metadata"],
                      fusion_score=score + fusion.metadata_boost(by_id[i]["metadata"], wanted),
                      found_by=found_by.get(i, set()))
            for i, score in fused.items()
        ]
        candidates.sort(key=lambda c: -c.fusion_score)
        candidates = candidates[: s.rerank_candidates]
        for c in candidates:
            c.final_score = c.fusion_score

        # Rerank
        diagnostics["rerank"] = "disabled"
        if self._reranker is not None and len(candidates) > 1:
            scores = await self._reranker.score(
                SECTION_DESCRIPTIONS.get(section, section), queries.rerank_context, candidates)
            if scores is None:
                diagnostics["rerank"] = "failed_fallback_to_fusion"
            else:
                diagnostics["rerank"] = "llm"
                top_fusion = max(c.fusion_score for c in candidates) or 1.0
                for c in candidates:
                    c.rerank_score = scores.get(c.id)
                    c.final_score = (s.rerank_blend * (c.rerank_score or 0.0)
                                     + (1 - s.rerank_blend) * (c.fusion_score / top_fusion))
            candidates.sort(key=lambda c: -c.final_score)

        final = fusion.limit_per_doc(candidates, s.retrieval_max_per_doc)[:top_k]
        result = RetrievalResult(chunks=final, diagnostics=diagnostics)
        if len(self._result_cache) > 128:
            self._result_cache.clear()
        self._result_cache[cache_key] = result
        return result
