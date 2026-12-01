"""Decider agent.

Only invoked for ambiguous typed instructions on an existing proposal (no text selected).
Classifies the instruction as `rewrite` (prose wording change), `field_edit` (structured value
change such as "set the fee to 0.5%") or `redraft` (start over). Clear cases (text selected,
or notes with no draft yet) are routed by code and never reach this agent.
"""

from google.adk.agents import LlmAgent

from app.agents import prompts
from app.core.llm import build_llm, deterministic_config
from app.domain.models import DeciderResult


def build_decider() -> LlmAgent:
    return LlmAgent(
        name="decider_agent",
        model=build_llm(),
        description="Classifies an instruction as rewrite, field_edit or redraft.",
        instruction=prompts.DECIDER,
        output_schema=DeciderResult,
        output_key="decider_raw",
        generate_content_config=deterministic_config(0.0),
    )
