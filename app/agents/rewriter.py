"""Rewrite agent.

Rewrites exactly one selected section of a drafted proposal, given the selected text, the
adviser's optional instruction, the full proposal for context and the original notes. Returns
`RewriteResult(new_text)`. Guardrails (field whitelist, numeric-grounding check, diff for
accept/reject) are enforced by the orchestrator and API, not by this agent.
"""

from google.adk.agents import LlmAgent

from app.agents import prompts
from app.core.llm import build_llm, deterministic_config
from app.domain.models import RewriteResult


def build_rewriter() -> LlmAgent:
    return LlmAgent(
        name="rewrite_agent",
        model=build_llm(),
        description="Rewrites one selected proposal section.",
        instruction=prompts.REWRITER,
        output_schema=RewriteResult,
        output_key="rewrite_raw",
        generate_content_config=deterministic_config(0.4),
    )
