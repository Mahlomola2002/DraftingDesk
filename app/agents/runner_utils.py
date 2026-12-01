"""Run a sub-agent and guarantee it produced output.

LLM agents save their result into session state under `output_key`. If the model replies with
nothing (for example a thinking-only reply), ADK silently saves nothing, and downstream code
would either crash or, worse, reuse a STALE value from an earlier run. `run_required`:
  * clears any previous value for the key before each attempt,
  * runs the agent and re-yields its events,
  * retries once if the key is still empty,
  * raises `AgentOutputError` (mapped to HTTP 502) if it never produced output.
"""

import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from pydantic import ValidationError

from app.agents.events import delta_event
from app.core.errors import AgentOutputError

log = logging.getLogger(__name__)


def _model_name(agent: BaseAgent) -> str | None:
    model = getattr(agent, "model", None)
    return getattr(model, "model", None) or (str(model) if model else None)


async def run_required(agent: BaseAgent, ctx: InvocationContext, output_key: str,
                       author: str, attempts: int = 2) -> AsyncGenerator[Event, None]:
    last_validation_error: ValidationError | None = None
    for attempt in range(1, attempts + 1):
        if ctx.session.state.get(output_key) is not None:
            yield delta_event(ctx, author, {output_key: None})  # never reuse stale output
        try:
            async for event in agent.run_async(ctx):
                yield event
        except ValidationError as exc:
            # ADK validates output_schema inside the agent. A local model can hit its token
            # limit mid-JSON, which otherwise escapes as an unhelpful HTTP 500.
            last_validation_error = exc
            log.warning("Agent %s returned invalid structured output (attempt %d/%d): %s",
                        agent.name, attempt, attempts, exc)
            continue
        if ctx.session.state.get(output_key):
            return
        log.warning("Agent %s produced no '%s' (attempt %d/%d)",
                    agent.name, output_key, attempt, attempts)
    detail = f"no '{output_key}' after {attempts} attempts"
    if last_validation_error:
        detail += f"; structured output was invalid: {last_validation_error}"
    raise AgentOutputError(agent.name, detail, _model_name(agent))
