"""End-to-end workflow test with a fake LLM (no Ollama needed).

Builds the real agent graph, swaps every agent's model for a scripted fake, and drives the
service layer through: draft with missing info -> pause (`awaiting_user`) -> resume with an
answer -> ready_for_review -> rewrite -> accept the change. Verifies state flow, the
deterministic validator wiring and the human-pause behaviour of the ADK agents.
"""

import json

import pytest
from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.agents.factory import build_root_agent
from app.core.runtime import AgentRuntime
from app.services import proposal_service as svc


class FakeLlm(BaseLlm):
    model: str = "fake"

    async def generate_content_async(self, llm_request, stream=False):
        system = str(llm_request.config.system_instruction)
        if "You extract structured facts" in system:
            fields = [
                {"path": "clientName", "value": "Thandi Nkosi", "evidence": "Thandi", "confidence": "high"},
                {"path": "strategy.keyFigures.totalInvestment", "value": "R8.5m", "evidence": "R8.5m"},
                {"path": "goalAssessment.currency", "value": "ZAR", "evidence": "R"},
                {"path": "objective.riskProfileCategory", "value": "moderate", "evidence": "moderate"},
            ]
            answers = system.split("ADDITIONAL ANSWERS FROM THE ADVISER:")[1].split("Allowed field")[0]
            if "five years" in answers:
                fields.append({"path": "objective.investmentHorizon", "value": "five years",
                               "evidence": "five years"})
            out = {"fields": fields}
        elif "You draft the narrative" in system:
            out = {"apply_model": "balanced", "prose": {
                "introduction": "Dear Thandi, thank you for meeting us.",
                "needs": "You wish to invest R8.5m for five years."}}
        elif "strict reviewer" in system:
            out = {"passed": True, "issues": []}
        elif "rewrite ONE section" in system:
            out = {"new_text": "Dear Thandi, it was a pleasure to meet you."}
        else:
            out = {"intent": "redraft"}
        yield LlmResponse(content=types.Content(
            role="model", parts=[types.Part(text=json.dumps(out))]))


def _swap_models(agent):
    if isinstance(agent, LlmAgent):
        agent.model = FakeLlm()
    for sub in agent.sub_agents:
        _swap_models(sub)


@pytest.fixture
def runtime():
    root = build_root_agent()
    _swap_models(root)
    return AgentRuntime(root)


async def test_full_flow(runtime):
    first = await svc.start_draft(runtime, "u1", "Met Thandi, R8.5m, moderate risk.", None)
    assert first["status"] == "awaiting_user"
    assert first["missing_fields"] == ["objective.investmentHorizon"]
    assert "investment horizon" in first["question"]

    second = await svc.submit_answer(runtime, "u1", first["proposal_id"], "five years", None)
    assert second["status"] == "ready_for_review", second["issues"]
    proposal = second["proposal"]
    assert proposal["strategy"]["keyFigures"]["totalInvestment"] == "8500000"
    assert proposal["objective"]["investmentHorizon"] == "5 years+"
    assert proposal["applyModel"] == "balanced"
    assert proposal["introGreetTo"] == "client"
    assert second["assumptions"]

    rewritten = await svc.rewrite(runtime, "u1", first["proposal_id"], "introduction",
                                  proposal["introduction"], "warmer")
    change = rewritten["pending_change"]
    assert change["proposed"].startswith("Dear Thandi, it was a pleasure")

    accepted = await svc.resolve_change(runtime, "u1", first["proposal_id"], True)
    assert accepted["proposal"]["introduction"] == change["proposed"]
    assert accepted["pending_change"] is None


async def test_unknown_proposal(runtime):
    with pytest.raises(svc.ProposalNotFound):
        await svc.get_proposal(runtime, "u1", "nope")
