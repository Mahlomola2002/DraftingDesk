"""Request/response models for the HTTP API.

Defines the JSON contracts the web app relies on: the proposal snapshot returned by every
proposal endpoint (status, proposal JSON ready for `window.loadProposal`, missing fields and
the clarification question, issues, assumptions, per-field evidence, and any pending
rewrite/edit awaiting accept/reject), plus the request bodies for answers, rewrite,
instruction and change resolution.
"""

from typing import Any, Optional

from pydantic import BaseModel, Field


class ProposalResponse(BaseModel):
    proposal_id: str
    status: str = Field(description="new | awaiting_user | drafting | ready_for_review | needs_attention")
    proposal: Optional[dict[str, Any]] = Field(
        default=None, description="Object to pass to window.loadProposal().")
    missing_fields: list[str] = []
    question: Optional[str] = None
    issues: list[dict[str, Any]] = []
    assumptions: list[str] = []
    evidence: dict[str, str] = {}
    pending_change: Optional[dict[str, Any]] = None


class AnswerRequest(BaseModel):
    reply: Optional[str] = Field(default=None, description="Free-text reply to the question.")
    answers: Optional[dict[str, str]] = Field(
        default=None, description="Optional structured answers keyed by field path.")


class RewriteRequest(BaseModel):
    field_path: str = Field(description="Field the highlighted text belongs to, e.g. 'needs'.")
    selected_text: str
    instruction: Optional[str] = None


class InstructionRequest(BaseModel):
    instruction: str


class ResolveChangeRequest(BaseModel):
    accept: bool


class TemplateInfo(BaseModel):
    doc_id: str
    filename: Optional[str] = None
    chunks: int
