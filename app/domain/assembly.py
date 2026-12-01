"""Assembling the proposal object from agent outputs.

Bridges LLM outputs and the deterministic world:
  * `fields_from_extraction` filters extracted entries to the allowed field list and
    normalises each value (reporting unparseable ones),
  * `merge_draft` combines confirmed fields with the draft agent's model choice and prose,
    writing ONLY whitelisted prose fields so the LLM cannot touch numbers or enums.
"""

from typing import Any

from app.domain import schema
from app.domain.assembly_types import FieldsResult
from app.domain.models import DraftOutput, ExtractionResult
from app.domain.normalizers import assemble_proposal, normalize_value
from app.domain.paths import set_path


def fields_from_extraction(extraction: ExtractionResult) -> FieldsResult:
    fields: dict[str, Any] = {}
    evidence: dict[str, str] = {}
    result = FieldsResult(fields=fields, evidence=evidence)
    for item in extraction.fields:
        if item.path not in schema.EXTRACTABLE_FIELDS:
            continue
        value, issue = normalize_value(item.path, item.value)
        if issue:
            result.issues.append(issue)
            continue
        fields[item.path] = value
        evidence[item.path] = item.evidence
    return result


def merge_draft(fields: dict[str, Any], draft: DraftOutput) -> dict:
    proposal = assemble_proposal(fields)
    if draft.apply_model and draft.apply_model.lower() in schema.MODELS:
        proposal["applyModel"] = draft.apply_model.lower()
    for path, text in draft.prose.items():
        if path in schema.PROSE_FIELDS and isinstance(text, str) and text.strip():
            set_path(proposal, path, text.strip())
    return proposal
