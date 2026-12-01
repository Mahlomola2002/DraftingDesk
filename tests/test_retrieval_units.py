"""Unit tests for BM25, query building, fusion and the LLM reranker."""

import pytest

from app.retrieval import fusion
from app.retrieval.keyword import BM25Index, tokenize, top_terms
from app.retrieval.query_builder import build_search_queries
from app.retrieval.reranker import LlmReranker
from app.retrieval.types import Candidate
from tests.fakes import FakeChatClient


def test_tokenize_stems_and_drops_stopwords():
    assert tokenize("The client is investing in funds") == ["client", "invest", "fund"]


def test_bm25_ranks_exact_terms_first():
    docs = ["regular monthly income for retirement", "global equity growth", "offshore trust structure"]
    idx = BM25Index(docs)
    assert idx.top(tokenize("offshore trust"), 3)[0][0] == 2
    assert idx.top(tokenize("nothing matches zzz"), 3) == []


def test_top_terms_frequency_order():
    assert top_terms("income income growth income growth bonds", 2) == ["income", "growth"]


def test_query_builder_prefers_query_and_strips_specifics():
    q = build_search_queries(
        "needs", "income focused proposal", "Thandi Nkosi wants R8.5m, email t@x.com, retire soon",
        client_name="Thandi Nkosi")
    assert [r.name for r in q.rankers] == ["query", "notes"]
    assert q.rankers[0].weight > q.rankers[1].weight
    notes_text = q.rankers[1].dense_text
    assert "Thandi" not in notes_text and "R8.5m" not in notes_text and "t@x.com" not in notes_text
    assert q.used_user_query


def test_query_builder_without_query_or_notes():
    q = build_search_queries("needs", None, None)
    assert [r.name for r in q.rankers] == ["section"]


def test_rrf_rewards_agreement_and_weights():
    fused = fusion.rrf_fuse([(["a", "b", "c"], 1.0), (["b", "a"], 1.0)], k=60)
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 62)
    heavy = fusion.rrf_fuse([(["a"], 1.0), (["b"], 3.0)], k=60)
    assert heavy["b"] > heavy["a"]


def test_max_normalize_and_boost_and_limit():
    assert fusion.max_normalize({"a": 2.0, "b": 4.0}) == {"a": 0.5, "b": 1.0}
    assert fusion.max_normalize({"a": 1.0, "b": 1.0}) == {"a": 1.0, "b": 1.0}
    assert fusion.metadata_boost({"clientType": "Trust"}, {"clientType": "trust", "currency": "ZAR"}) == 0.08
    cands = [Candidate(id=str(i), text="", metadata={"doc_id": "d1" if i < 3 else "d2"}) for i in range(4)]
    assert [c.id for c in fusion.limit_per_doc(cands, 2)] == ["0", "1", "3"]


async def test_reranker_scores_and_call_args():
    client = FakeChatClient({"retiree": 9})
    rr = LlmReranker(client=client, model="m", timeout_s=5)
    cands = [Candidate(id="x", text="growth equity", metadata={}),
             Candidate(id="y", text="retiree income", metadata={})]
    scores = await rr.score("the client's needs", "retired client wants income", cands)
    assert scores == {"x": 0.1, "y": 0.9}
    call = client.calls[0]
    assert call["think"] is False and call["format"]["type"] == "object"


async def test_reranker_returns_none_on_failure_or_garbage():
    cands = [Candidate(id="x", text="a", metadata={})]
    assert await LlmReranker(client=FakeChatClient(raise_error=True), model="m").score("s", "c", cands) is None
    assert await LlmReranker(client=FakeChatClient(raw="not json"), model="m").score("s", "c", cands) is None
