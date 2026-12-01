"""Proposal draft agent.

Given validated fields, notes and (on retries) critique feedback, it uses the
pre-fetched company template examples, then returns a JSON object:
the chosen `apply_model` plus prose for the permitted prose fields only. It does not write
numbers: allocation, composition and fees come from the model portfolio in the proposal tool.
The workflow gives it an optional template-style context and parses the saved response with
`DraftOutput`. Plain JSON text is intentional:
the local Qwen model can stop early when ADK sends the open-ended prose dictionary as a response
schema.
"""

from google.adk.agents import LlmAgent

from app.agents import prompts
from app.core.llm import build_llm, deterministic_config


def build_drafter() -> LlmAgent:
    return LlmAgent(
        name="proposal_draft_agent",
        model=build_llm(),
        description="Drafts proposal prose and selects a model portfolio.",
        instruction=prompts.DRAFTER,
        output_key="draft_raw",
        generate_content_config=deterministic_config(0.3, max_output_tokens=8192),
    )
