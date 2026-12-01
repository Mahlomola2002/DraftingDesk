"""Entity extraction agent.

Reads the adviser's notes + optional query (+ any follow-up answers) and returns an
`ExtractionResult`: a list of {path, value, evidence, confidence}. It never decides whether
the information is sufficient; the deterministic validator does that. Uses ADK `output_schema`
(so no tools) and low temperature. Raw values are normalised in code afterwards.
"""

from google.adk.agents import LlmAgent

from app.agents import prompts
from app.core.llm import build_llm, deterministic_config
from app.domain.models import ExtractionResult


def build_extractor() -> LlmAgent:
    return LlmAgent(
        name="entity_extraction_agent",
        model=build_llm(),
        description="Extracts proposal fields from notes and queries.",
        instruction=prompts.EXTRACTOR,
        output_schema=ExtractionResult,
        output_key="extraction_raw",
        generate_content_config=deterministic_config(0.0),
    )
