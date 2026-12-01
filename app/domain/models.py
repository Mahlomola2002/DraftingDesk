"""Pydantic models shared across agents, services and the API.

Defines the structured outputs the LLM agents must produce (extraction, draft, critique,
decider, rewrite) and the `Issue` type used by the deterministic validator. Agents that use
ADK's `output_schema` are given these classes directly so the LLM response is validated
before it reaches workflow code.
"""

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class Issue(BaseModel):
    """A problem found by the validator or critique agent, tied to a field path."""

    field: str
    code: str = "general"
    message: str
    severity: Literal["error", "warning"] = "error"


# --- Entity extraction -----------------------------------------------------------------
class ExtractedField(BaseModel):
    path: str = Field(description="Dotted schema path, e.g. 'objective.investmentHorizon'.")
    value: str = Field(description="Value as written/understood from the notes.")
    evidence: str = Field(default="", description="Short quote from the notes supporting it.")
    confidence: Literal["high", "medium", "low"] = "medium"


class ExtractionResult(BaseModel):
    fields: list[ExtractedField] = Field(default_factory=list)


# --- Drafting ----------------------------------------------------------------------------
class DraftOutput(BaseModel):
    """What the draft agent returns: a model choice (or none) plus prose fields only."""

    apply_model: Optional[str] = Field(
        default=None, description="One of balanced | global-growth | income, or null for bespoke."
    )
    prose: dict[str, str] = Field(default_factory=dict)


# --- Critique ----------------------------------------------------------------------------
class CritiqueIssue(BaseModel):
    field: str
    severity: Literal["high", "medium", "low"] = "medium"
    problem: str
    fix: str = ""


class CritiqueResult(BaseModel):
    passed: bool
    issues: list[CritiqueIssue] = Field(default_factory=list)


# --- Decider / rewrite -------------------------------------------------------------------
class DeciderResult(BaseModel):
    intent: Literal["rewrite", "field_edit", "redraft"]
    field_path: Optional[str] = None
    new_value: Optional[str] = Field(default=None, description="For field_edit only.")
    reason: str = ""


class RewriteResult(BaseModel):
    new_text: str


class ProposalState(BaseModel):
    """Convenience view of the proposal-related session state (used by services)."""

    proposal: Optional[dict[str, Any]] = None
    status: str = "new"
    missing_fields: list[str] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
