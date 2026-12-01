"""Critique agent.

Reviews a draft that has ALREADY passed deterministic validation. Checks traceability of
figures, internal consistency, audience/tone, template leakage, completeness and compliance
language, and returns a `CritiqueResult` with field-path-level issues so the draft agent can
fix specific fields. May use a different (stronger) Ollama model via LLM_MODEL_CRITIC.
"""

from google.adk.agents import LlmAgent

from app.agents import prompts
from app.core.llm import critic_llm, deterministic_config
from app.domain.models import CritiqueResult


def build_critic() -> LlmAgent:
    return LlmAgent(
        name="critique_agent",
        model=critic_llm(),
        description="Reviews drafts and returns field-level issues.",
        instruction=prompts.CRITIC,
        output_schema=CritiqueResult,
        output_key="critique_raw",
        generate_content_config=deterministic_config(0.0),
    )
