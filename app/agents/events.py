"""Helpers for emitting ADK events from custom agents.

Custom agents (the drafting workflow and orchestrator) must persist state changes by yielding
events that carry a `state_delta`; mutating `ctx.session.state` directly is not reliably saved
by database-backed session services. `delta_event` emits a state-only event; `text_event`
also carries a visible message (e.g. the clarification question or a status summary).
"""

from typing import Any, Optional

from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types


def delta_event(ctx: InvocationContext, author: str, delta: dict[str, Any]) -> Event:
    return Event(
        author=author,
        invocation_id=ctx.invocation_id,
        actions=EventActions(state_delta=delta),
    )


def text_event(
    ctx: InvocationContext, author: str, text: str, delta: Optional[dict[str, Any]] = None
) -> Event:
    return Event(
        author=author,
        invocation_id=ctx.invocation_id,
        content=types.Content(role="model", parts=[types.Part(text=text)]),
        actions=EventActions(state_delta=delta or {}),
    )
