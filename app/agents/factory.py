"""Builds the full agent graph.

`build_root_agent()` constructs every agent and wires them: orchestrator -> (decider,
drafting workflow -> (extractor, drafter, critic), rewriter). Kept separate from the
individual agent modules so tests can build a graph with fake models.
"""

from app.agents.critic import build_critic
from app.agents.decider import build_decider
from app.agents.drafter import build_drafter
from app.agents.extractor import build_extractor
from app.agents.orchestrator import OrchestratorAgent
from app.agents.rewriter import build_rewriter
from app.agents.workflow import DraftingWorkflowAgent
from app.config import get_settings


def build_root_agent() -> OrchestratorAgent:
    drafting = DraftingWorkflowAgent(
        extractor=build_extractor(),
        drafter=build_drafter(),
        critic=build_critic(),
        max_iterations=get_settings().max_critique_iterations,
    )
    return OrchestratorAgent(
        decider=build_decider(), drafting=drafting, rewriter=build_rewriter()
    )
