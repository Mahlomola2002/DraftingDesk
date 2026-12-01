"""Integration tests: real ChromaDB + BM25 + RRF + reranker, with fake embedder/LLM.

Covers hybrid behaviour (semantic and keyword paths both contribute), user-query priority,
metadata boost, reranker reordering and graceful fallback, per-document diversity, section
fallback, caching invalidation on store changes, and the ADK tool wrapper reading session state.
"""

import pytest

from app.config import Settings
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.reranker import LlmReranker
from app.templates_store.ingest import chunk_by_sections
from app.templates_store.store import TemplateStore
from app.tools import retrieval as tool
from tests.fakes import FakeChatClient, FakeEmbedder

INCOME = "# Needs\nThe client requires regular monthly income to fund retirement living expenses with capital preservation."
GROWTH = "# Needs\nThe client seeks long term capital growth through global equity exposure over a long horizon."
TRUST = "# Needs\nThe trustees require an offshore structure with diversified bonds and property for the beneficiaries."
INTRO = "# Introduction\nThank you for meeting with us about your retirement income plans."


def make_settings(**kw):
    return Settings(_env_file=None, rerank_mode="none", **kw)


@pytest.fixture
def store(tmp_path):
    s = TemplateStore(embedder=FakeEmbedder(), path=str(tmp_path / "chroma"))
    for name, text, meta in [
        ("income.md", INCOME, {"clientType": "Individual"}),
        ("growth.md", GROWTH, {"clientType": "Individual"}),
        ("trust.md", TRUST, {"clientType": "Trust"}),
        ("intro.md", INTRO, {}),
    ]:
        s.add_document(name, chunk_by_sections(text), meta)
    return s


def filenames(result):
    return [c.metadata["filename"] for c in result.chunks]


async def test_semantic_path_finds_related_template(store):
    r = HybridRetriever(store, settings=make_settings())
    res = await r.retrieve("needs", user_query=None, notes="retired client wants monthly income for living expenses")
    assert filenames(res)[0] == "income.md"
    assert all(c.metadata["section"] == "needs" for c in res.chunks)  # section filter applied


async def test_keyword_path_finds_rare_term(store):
    r = HybridRetriever(store, settings=make_settings())
    res = await r.retrieve("needs", user_query="offshore", notes="")
    assert filenames(res)[0] == "trust.md"
    assert any(f.startswith("bm25") for f in res.chunks[0].found_by)


async def test_user_query_outweighs_notes(store):
    r = HybridRetriever(store, settings=make_settings())
    res = await r.retrieve("needs", user_query="long term capital growth global equity",
                           notes="retired client wants monthly income for living expenses")
    assert filenames(res)[0] == "growth.md"
    assert res.diagnostics["used_user_query"] is True


async def test_metadata_boost_breaks_near_ties(tmp_path):
    text = "# Needs\nThe client wants retirement income planning with capital preservation."
    s = TemplateStore(embedder=FakeEmbedder(), path=str(tmp_path / "c"))
    s.add_document("trust.md", chunk_by_sections(text), {"clientType": "Trust"})
    s.add_document("individual.md", chunk_by_sections(text), {"clientType": "Individual"})
    r = HybridRetriever(s, settings=make_settings())
    for wanted, expected in [("Trust", "trust.md"), ("Individual", "individual.md")]:
        res = await r.retrieve("needs", notes="retirement income planning", client_type=wanted)
        assert filenames(res)[0] == expected


async def test_reranker_reorders_and_blend_controls_influence(store):
    client = FakeChatClient({"long term capital growth": 10, "regular monthly income": 0})
    rr = LlmReranker(client=client, model="m", timeout_s=5)
    notes = "retired client wants monthly income for living expenses"
    base = await HybridRetriever(store, settings=make_settings()).retrieve("needs", notes=notes)
    assert filenames(base)[0] == "income.md"
    res = await HybridRetriever(store, reranker=rr, settings=Settings(
        _env_file=None, rerank_mode="llm", rerank_blend=1.0)).retrieve("needs", notes=notes)
    assert filenames(res)[0] == "growth.md"
    assert res.diagnostics["rerank"] == "llm"


async def test_reranker_failure_falls_back_to_fusion(store):
    rr = LlmReranker(client=FakeChatClient(raise_error=True), model="m")
    r = HybridRetriever(store, reranker=rr, settings=Settings(_env_file=None, rerank_mode="llm"))
    res = await r.retrieve("needs", notes="retired client wants monthly income")
    assert res.diagnostics["rerank"] == "failed_fallback_to_fusion"
    assert filenames(res)[0] == "income.md"


async def test_diversity_limit(tmp_path):
    s = TemplateStore(embedder=FakeEmbedder(), path=str(tmp_path / "c"))
    text = "\n".join(f"# Needs\nincome retirement plan number {i}" for i in range(4))
    s.add_document("big.md", chunk_by_sections(text), {})
    res = await HybridRetriever(s, settings=make_settings(retrieval_max_per_doc=2)).retrieve(
        "needs", notes="income retirement")
    assert len(res.chunks) == 2


async def test_section_fallback_and_empty_store(tmp_path):
    s = TemplateStore(embedder=FakeEmbedder(), path=str(tmp_path / "c"))
    r = HybridRetriever(s, settings=make_settings())
    assert (await r.retrieve("needs", notes="x")).diagnostics["empty_store"] is True
    s.add_document("a.md", chunk_by_sections("# Introduction\nretirement income"), {})
    res = await r.retrieve("needs", notes="retirement income")
    assert res.diagnostics["fallback_all_sections"] is True and len(res.chunks) == 1


async def test_cache_invalidated_when_store_changes(store):
    r = HybridRetriever(store, settings=make_settings())
    first = await r.retrieve("needs", notes="income")
    assert await r.retrieve("needs", notes="income") is first  # cached
    store.add_document("new.md", chunk_by_sections("# Needs\nincome income income"), {})
    assert await r.retrieve("needs", notes="income") is not first


class Ctx:
    def __init__(self, state):
        self.state = state


async def test_tool_reads_state_and_validates_section(store, monkeypatch):
    monkeypatch.setattr(tool, "get_retriever", lambda: HybridRetriever(store, settings=make_settings()))
    state = {"notes": "retired client wants monthly income", "query": "", "notes_addendum": "",
             "extracted_fields": {"clientName": "Thandi", "goalAssessment.clientType": "Individual"}}
    out = await tool.retrieve_templates("Needs", Ctx(state))
    assert out["status"] == "success" and out["chunks"][0]["source"] == "income.md"
    assert "structure and tone" in out["note"]
    bad = await tool.retrieve_templates("pricing", Ctx(state))
    assert bad["status"] == "error"
