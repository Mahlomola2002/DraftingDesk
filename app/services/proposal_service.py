"""Proposal service: the business logic behind the API routes.

Translates API actions into ADK session state + agent runs and reads results back:
  * `start_draft`   - create a session (id = proposal id), seed notes/query, run the workflow.
  * `submit_answer` - adviser replied to a clarification question; resume the workflow.
  * `rewrite`       - highlight-to-rewrite on a prose field (deterministic route, no decider).
  * `instruct`      - typed instruction without a selection (decider classifies it).
  * `resolve_change`- accept/reject a pending rewrite or field edit (deterministic apply +
                      re-validation; no LLM).
  * `snapshot`      - convert session state into the response the UI needs.
Routing decisions that do not need an LLM are made here, not in agents.
"""

import json
import asyncio
import uuid
from typing import Any, AsyncGenerator, Optional

from app.core.runtime import AgentRuntime
from app.domain.models import Issue
from app.domain.paths import set_path
from app.domain.validator import validate_proposal


class ProposalNotFound(KeyError):
    pass


class InvalidState(ValueError):
    pass


def snapshot(proposal_id: str, state: dict[str, Any]) -> dict[str, Any]:
    return {
        "proposal_id": proposal_id,
        "status": state.get("status", "new"),
        "proposal": state.get("proposal"),
        "missing_fields": state.get("missing_fields", []),
        "question": state.get("question") if state.get("status") == "awaiting_user" else None,
        "issues": state.get("issues", []),
        "assumptions": state.get("assumptions", []),
        "evidence": state.get("evidence", {}),
        "pending_change": state.get("pending_change"),
    }


def _stream_stage(state: dict[str, Any]) -> str:
    status = state.get("status")
    if status == "awaiting_user":
        return "Clarification needed"
    if status == "ready_for_review":
        return "Ready for review"
    if status == "needs_attention":
        return "Needs adviser attention"
    if state.get("critique_raw") or state.get("critique_feedback"):
        return "Reviewing the draft"
    if state.get("draft_raw") or state.get("proposal_json"):
        return "Checking the draft"
    if state.get("extraction_raw"):
        return "Preparing the proposal"
    return "Extracting adviser details"


async def _state_or_404(runtime: AgentRuntime, user_id: str, proposal_id: str) -> dict:
    state = await runtime.get_state(user_id, proposal_id)
    if state is None:
        raise ProposalNotFound(proposal_id)
    return state


async def start_draft(runtime: AgentRuntime, user_id: str, notes: str,
                      query: Optional[str]) -> dict[str, Any]:
    proposal_id = uuid.uuid4().hex
    await runtime.create_session(user_id, proposal_id, {
        "mode": "draft", "notes": notes, "query": query or "", "status": "new",
        "notes_addendum": "", "structured_answers": {}, "extracted_fields": {},
    })
    await runtime.run(user_id, proposal_id)
    return snapshot(proposal_id, await _state_or_404(runtime, user_id, proposal_id))


async def start_draft_stream(runtime: AgentRuntime, user_id: str, notes: str,
                             query: Optional[str]) -> AsyncGenerator[dict[str, Any], None]:
    """Create a proposal and yield live snapshots while the agent works."""
    proposal_id = uuid.uuid4().hex
    await runtime.create_session(user_id, proposal_id, {
        "mode": "draft", "notes": notes, "query": query or "", "status": "drafting",
        "notes_addendum": "", "structured_answers": {}, "extracted_fields": {},
    })

    async def current_update() -> dict[str, Any]:
        state = await _state_or_404(runtime, user_id, proposal_id)
        return {"stage": _stream_stage(state), "snapshot": snapshot(proposal_id, state)}

    yield await current_update()
    events = runtime.run_stream(user_id, proposal_id).__aiter__()
    next_event = asyncio.create_task(events.__anext__())
    try:
        while True:
            done, _ = await asyncio.wait({next_event}, timeout=1.5)
            if not done:
                # Keep the browser informed even while an individual Ollama call is running.
                yield await current_update()
                continue
            try:
                next_event.result()
            except StopAsyncIteration:
                break
            yield await current_update()
            next_event = asyncio.create_task(events.__anext__())
    except Exception as exc:
        # Do not leave a failed stream looking like an active draft when the adviser refreshes.
        await runtime.patch_state(user_id, proposal_id, {
            "status": "needs_attention",
            "issues": [{"field": "draft", "code": "generation_failed",
                        "message": str(exc), "severity": "error"}],
        })
        raise
    finally:
        if not next_event.done():
            next_event.cancel()
        await asyncio.gather(next_event, return_exceptions=True)

    yield await current_update()


async def get_proposal(runtime: AgentRuntime, user_id: str, proposal_id: str) -> dict[str, Any]:
    return snapshot(proposal_id, await _state_or_404(runtime, user_id, proposal_id))


async def submit_answer(runtime: AgentRuntime, user_id: str, proposal_id: str,
                        reply: Optional[str], answers: Optional[dict[str, str]]) -> dict[str, Any]:
    state = await _state_or_404(runtime, user_id, proposal_id)
    if state.get("status") != "awaiting_user":
        raise InvalidState("This proposal is not waiting for answers.")
    addendum = (state.get("notes_addendum", "") + "\n" + (reply or "")).strip()
    await runtime.patch_state(user_id, proposal_id, {
        "mode": "answers",
        "notes_addendum": addendum,
        "structured_answers": {**state.get("structured_answers", {}), **(answers or {})},
    })
    await runtime.run(user_id, proposal_id)
    return snapshot(proposal_id, await _state_or_404(runtime, user_id, proposal_id))


async def rewrite(runtime: AgentRuntime, user_id: str, proposal_id: str, field_path: str,
                  selected_text: str, instruction: Optional[str]) -> dict[str, Any]:
    state = await _state_or_404(runtime, user_id, proposal_id)
    if not state.get("proposal"):
        raise InvalidState("No drafted proposal to rewrite.")
    await runtime.patch_state(user_id, proposal_id, {
        "mode": "rewrite", "rewrite_field_path": field_path,
        "rewrite_selected_text": selected_text, "rewrite_instruction": instruction or "",
        "pending_change": None,
    })
    await runtime.run(user_id, proposal_id)
    return snapshot(proposal_id, await _state_or_404(runtime, user_id, proposal_id))


async def instruct(runtime: AgentRuntime, user_id: str, proposal_id: str,
                   instruction: str) -> dict[str, Any]:
    state = await _state_or_404(runtime, user_id, proposal_id)
    if not state.get("proposal"):
        raise InvalidState("No drafted proposal to modify.")
    await runtime.patch_state(user_id, proposal_id, {
        "mode": "instruction", "instruction": instruction, "pending_change": None,
        "proposal_json": json.dumps(state["proposal"], indent=2),
    })
    await runtime.run(user_id, proposal_id)
    return snapshot(proposal_id, await _state_or_404(runtime, user_id, proposal_id))


async def resolve_change(runtime: AgentRuntime, user_id: str, proposal_id: str,
                         accept: bool) -> dict[str, Any]:
    state = await _state_or_404(runtime, user_id, proposal_id)
    change = state.get("pending_change")
    if not change:
        raise InvalidState("There is no pending change.")
    delta: dict[str, Any] = {"pending_change": None}
    if accept:
        proposal = json.loads(json.dumps(state["proposal"]))
        set_path(proposal, change["field"], change["proposed"])
        issues = [i for i in validate_proposal(proposal) if i.severity == "error"]
        delta["proposal"] = proposal
        delta["issues"] = [i.model_dump() for i in issues]
        delta["status"] = "needs_attention" if issues else "ready_for_review"
    await runtime.patch_state(user_id, proposal_id, delta)
    return snapshot(proposal_id, await _state_or_404(runtime, user_id, proposal_id))
