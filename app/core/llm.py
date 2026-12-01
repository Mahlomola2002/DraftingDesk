"""LLM factory: Google ADK models backed by Ollama.

ADK reaches non-Gemini models through LiteLLM. This module is the only place that knows
how to build those model objects, so swapping the model or provider is a one-file change.
Use the `ollama_chat/` prefix (not `ollama/`) so tool calling and chat formatting work.
Also provides the low-temperature generation config used by all agents, because
extraction, validation-adjacent and critique work should be as deterministic as possible.
"""

import os

from google.adk.models.lite_llm import LiteLlm
from google.genai import types

from app.config import get_settings


def build_llm(model_name: str | None = None) -> LiteLlm:
    """Return an ADK model that talks to the local Ollama server."""
    settings = get_settings()
    os.environ["OLLAMA_API_BASE"] = settings.ollama_api_base  # read by LiteLLM
    # `think` is forwarded by LiteLLM to Ollama's /api/chat; False disables thinking so the
    # answer arrives in `content` (needed for output_key / structured output to work).
    return LiteLlm(model=f"ollama_chat/{model_name or settings.llm_model}",
                   think=settings.llm_think)


def critic_llm() -> LiteLlm:
    """Model for the critique agent (may differ from the drafting model)."""
    settings = get_settings()
    return build_llm(settings.llm_model_critic or settings.llm_model)


def deterministic_config(temperature: float = 0.1,
                         max_output_tokens: int = 2048) -> types.GenerateContentConfig:
    """Low-temperature config with enough room for complete structured JSON responses."""
    return types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )
