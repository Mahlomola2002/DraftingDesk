"""Tolerant JSON extraction from LLM output.

Local models sometimes wrap JSON in markdown fences or add chatter before/after it. The draft
agent uses tools and therefore cannot use ADK's `output_schema`, so its JSON is parsed here.
`coerce_json` also accepts dicts (what ADK stores when `output_schema` is used).
"""

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.errors import AgentOutputError

T = TypeVar("T", bound=BaseModel)


def coerce_json(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if value is None:
        raise ValueError("No JSON content to parse.")
    text = str(value).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("No JSON object found in model output.")
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object.")
    return parsed


def parse_model(cls: type[T], value: Any, agent_name: str) -> T:
    """Parse an agent's saved output into `cls`, raising AgentOutputError if unusable."""
    try:
        return cls.model_validate(coerce_json(value))
    except Exception as exc:
        raise AgentOutputError(agent_name, f"output was missing or invalid ({exc})") from exc
