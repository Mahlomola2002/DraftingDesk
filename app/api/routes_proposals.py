"""Proposal endpoints (drafting, clarification, rewrite, edits).

  POST /api/proposals/draft               notes (text and/or files) + optional query -> draft
  POST /api/proposals/draft/stream        same inputs -> SSE progress snapshots + final state
  GET  /api/proposals/{id}                current snapshot (status, proposal JSON, issues)
  POST /api/proposals/{id}/answers        reply to a clarification question (resumes workflow)
  POST /api/proposals/{id}/rewrite        highlight-to-rewrite a prose field
  POST /api/proposals/{id}/instruction    typed instruction with no selection (decider routes it)
  POST /api/proposals/{id}/changes        accept / reject the pending rewrite or edit
Every response is a `ProposalResponse`. The `proposal` field is the JSON to pass to the proposal
tool's `window.loadProposal()`. Long-running LLM work happens inside these requests; for
production consider streaming or a job queue.
"""

import json
from typing import AsyncGenerator, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.api.deps import get_runtime, get_user_id
from app.api.schemas import (
    AnswerRequest, InstructionRequest, ProposalResponse, ResolveChangeRequest, RewriteRequest,
)
from app.core.runtime import AgentRuntime
from app.services import proposal_service as svc
from app.services.document_parser import UnsupportedFileType, parse_document

router = APIRouter(prefix="/api/proposals", tags=["proposals"])


async def _collect_notes(notes_text: Optional[str], notes_files: list[UploadFile | str]) -> str:
    parts = [notes_text] if notes_text else []
    for file in notes_files:
        if isinstance(file, str):
            continue
        try:
            parts.append(parse_document(file.filename or "notes.txt", await file.read()))
        except UnsupportedFileType as exc:
            raise HTTPException(422, str(exc)) from exc
    return "\n\n".join(p for p in parts if p).strip()


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"


async def _draft_sse(runtime: AgentRuntime, user_id: str, notes: str,
                     query: Optional[str]) -> AsyncGenerator[str, None]:
    try:
        async for update in svc.start_draft_stream(runtime, user_id, notes, query):
            yield _sse("progress", update)
        yield _sse("done", {"done": True})
    except Exception as exc:
        # Once an SSE response has started, errors must be sent as an SSE event rather
        # than raised as a normal FastAPI response.
        yield _sse("error", {"detail": str(exc)})


def _handle(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.ProposalNotFound):
        return HTTPException(404, "Proposal not found.")
    if isinstance(exc, svc.InvalidState):
        return HTTPException(409, str(exc))
    raise exc


@router.post("/draft", response_model=ProposalResponse)
async def draft(
    notes_text: Optional[str] = Form(None),
    query: Optional[str] = Form(None),
    notes_files: list[UploadFile | str] = File(default=[]),
    runtime: AgentRuntime = Depends(get_runtime),
    user_id: str = Depends(get_user_id),
):
    notes = await _collect_notes(notes_text, notes_files)
    if not notes:
        raise HTTPException(422, "Provide notes_text and/or notes_files.")
    return await svc.start_draft(runtime, user_id, notes, query)


@router.post("/draft/stream")
async def draft_stream(
    notes_text: Optional[str] = Form(None),
    query: Optional[str] = Form(None),
    notes_files: list[UploadFile | str] = File(default=[]),
    runtime: AgentRuntime = Depends(get_runtime),
    user_id: str = Depends(get_user_id),
):
    notes = await _collect_notes(notes_text, notes_files)
    if not notes:
        raise HTTPException(422, "Provide notes_text and/or notes_files.")
    return StreamingResponse(
        _draft_sse(runtime, user_id, notes, query),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{proposal_id}", response_model=ProposalResponse)
async def get_proposal(proposal_id: str, runtime: AgentRuntime = Depends(get_runtime),
                       user_id: str = Depends(get_user_id)):
    try:
        return await svc.get_proposal(runtime, user_id, proposal_id)
    except (svc.ProposalNotFound, svc.InvalidState) as exc:
        raise _handle(exc)


@router.post("/{proposal_id}/answers", response_model=ProposalResponse)
async def answer(proposal_id: str, body: AnswerRequest,
                 runtime: AgentRuntime = Depends(get_runtime),
                 user_id: str = Depends(get_user_id)):
    try:
        return await svc.submit_answer(runtime, user_id, proposal_id, body.reply, body.answers)
    except (svc.ProposalNotFound, svc.InvalidState) as exc:
        raise _handle(exc)


@router.post("/{proposal_id}/rewrite", response_model=ProposalResponse)
async def rewrite(proposal_id: str, body: RewriteRequest,
                  runtime: AgentRuntime = Depends(get_runtime),
                  user_id: str = Depends(get_user_id)):
    try:
        return await svc.rewrite(runtime, user_id, proposal_id, body.field_path,
                                 body.selected_text, body.instruction)
    except (svc.ProposalNotFound, svc.InvalidState) as exc:
        raise _handle(exc)


@router.post("/{proposal_id}/instruction", response_model=ProposalResponse)
async def instruction(proposal_id: str, body: InstructionRequest,
                      runtime: AgentRuntime = Depends(get_runtime),
                      user_id: str = Depends(get_user_id)):
    try:
        return await svc.instruct(runtime, user_id, proposal_id, body.instruction)
    except (svc.ProposalNotFound, svc.InvalidState) as exc:
        raise _handle(exc)


@router.post("/{proposal_id}/changes", response_model=ProposalResponse)
async def resolve_change(proposal_id: str, body: ResolveChangeRequest,
                         runtime: AgentRuntime = Depends(get_runtime),
                         user_id: str = Depends(get_user_id)):
    try:
        return await svc.resolve_change(runtime, user_id, proposal_id, body.accept)
    except (svc.ProposalNotFound, svc.InvalidState) as exc:
        raise _handle(exc)
