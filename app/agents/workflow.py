"""Drafting workflow: a custom ADK agent implementing the draft loop.

Sequence (each step persisted through state-delta events):
  1. Run the extraction agent, normalise values in code, merge with fields confirmed earlier.
  2. Apply defaults and run the deterministic completeness check. If required fields are
     missing: emit ONE consolidated question, set status `awaiting_user`, and stop. The run
     resumes when the adviser replies (the service re-invokes the orchestrator in `answers`
     mode; confirmed fields are kept in state).
  3. Loop up to MAX_CRITIQUE_ITERATIONS:
       draft agent -> deterministic validator (errors go back to the drafter)
       -> critique agent (issues go back to the drafter).
  4. Emit the final proposal with status `ready_for_review` or `needs_attention` (cap hit /
     unresolved issues), including assumptions made (defaults) and open issues.

This is a custom agent (not SequentialAgent/LoopAgent) because the control flow depends on
code-level validation and a human pause, which are clearer as plain Python.
"""

import json
from typing import AsyncGenerator

from google.adk.agents import BaseAgent, LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from app.agents.events import delta_event, text_event
from app.agents.runner_utils import run_required
from app.domain.assembly import fields_from_extraction, merge_draft
from app.domain.jsonutil import coerce_json, parse_model
from app.domain.models import CritiqueResult, DraftOutput, ExtractionResult, Issue
from app.domain.normalizers import assemble_proposal, normalize_value
from app.domain.questions import build_question
from app.domain.validator import (
    apply_defaults,
    check_prose_grounding,
    find_missing_fields,
    validate_proposal,
)
from app.tools.retrieval import retrieve_template_examples


class DraftingWorkflowAgent(BaseAgent):
    extractor: LlmAgent
    drafter: LlmAgent
    critic: LlmAgent
    max_iterations: int = 3

    def __init__(self, *, extractor: LlmAgent, drafter: LlmAgent, critic: LlmAgent,
                 max_iterations: int = 3, name: str = "drafting_workflow"):
        super().__init__(
            name=name,
            description="Extract -> validate -> draft -> critique loop with a human pause.",
            sub_agents=[extractor, drafter, critic],
            extractor=extractor, drafter=drafter, critic=critic,
            max_iterations=max_iterations,
        )

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        # ---- 1. extraction -------------------------------------------------------------
        async for event in run_required(self.extractor, ctx, "extraction_raw", self.name):
            yield event
        state = ctx.session.state
        extraction = parse_model(ExtractionResult, state.get("extraction_raw"),
                                 self.extractor.name)
        extracted = fields_from_extraction(extraction)

        fields = {**state.get("extracted_fields", {}), **extracted.fields}
        for path, raw in (state.get("structured_answers") or {}).items():  # highest priority
            value, issue = normalize_value(path, raw)
            if issue:
                extracted.issues.append(issue)
            else:
                fields[path] = value

        # ---- 2. completeness (deterministic) -------------------------------------------
        base = assemble_proposal(fields)
        assumptions = apply_defaults(base)
        report = find_missing_fields(base)
        if report.required_missing:
            question = build_question(report.required_missing)
            yield text_event(ctx, self.name, question, {
                "status": "awaiting_user",
                "extracted_fields": fields,
                "missing_fields": report.required_missing,
                "question": question,
                "issues": [i.model_dump() for i in extracted.issues],
            })
            return

        # ---- 3. draft -> validate -> critique loop -------------------------------------
        sources = [state.get("notes", ""), state.get("query", ""), state.get("notes_addendum", "")]
        yield delta_event(ctx, self.name, {
            "status": "drafting", "extracted_fields": fields, "missing_fields": [],
            "validated_fields_json": json.dumps(base, indent=2),
            "critique_feedback": "",
        })
        template_examples = await retrieve_template_examples({
            **state, "extracted_fields": fields,
        })
        yield delta_event(ctx, self.name, {"template_examples": template_examples})

        proposal: dict = base
        open_issues: list[Issue] = []
        for attempt in range(1, self.max_iterations + 1):
            async for event in run_required(self.drafter, ctx, "draft_raw", self.name):
                yield event
            try:
                draft = DraftOutput.model_validate(
                    coerce_json(ctx.session.state.get("draft_raw")))
            except Exception as exc:  # malformed model output -> retry with feedback
                yield delta_event(ctx, self.name, {
                    "critique_feedback": f"Your last output was not valid JSON ({exc}). "
                                         "Return ONLY the JSON object described."})
                open_issues = [Issue(field="draft", code="bad_json", message=str(exc))]
                continue

            proposal = merge_draft(fields, draft)
            apply_defaults(proposal)
            val_issues = validate_proposal(proposal)
            errors = [i for i in val_issues if i.severity == "error"]
            warnings = val_issues + check_prose_grounding(proposal, sources)
            if errors:
                open_issues = errors
                yield delta_event(ctx, self.name, {
                    "critique_feedback": "Validation errors to fix:\n" + "\n".join(
                        f"- {i.field}: {i.message}" for i in errors)})
                continue

            yield delta_event(ctx, self.name, {
                "proposal_json": json.dumps(proposal, indent=2), "attempt": attempt})
            async for event in run_required(self.critic, ctx, "critique_raw", self.name):
                yield event
            critique = parse_model(CritiqueResult, ctx.session.state.get("critique_raw"),
                                   self.critic.name)
            serious = [c for c in critique.issues if c.severity in ("high", "medium")]
            open_issues = [
                Issue(field=c.field, code="critique", message=f"{c.problem} Fix: {c.fix}",
                      severity="error" if c.severity == "high" else "warning")
                for c in critique.issues
            ] + [w for w in warnings if w.severity == "warning"]
            if critique.passed and not serious:
                break
            yield delta_event(ctx, self.name, {"critique_feedback": "\n".join(
                f"- {c.field} ({c.severity}): {c.problem} Fix: {c.fix}" for c in critique.issues)})

        # ---- 4. finish -----------------------------------------------------------------
        blocking = [i for i in open_issues if i.severity == "error"]
        status = "needs_attention" if blocking else "ready_for_review"
        yield text_event(ctx, self.name, f"Draft complete ({status}).", {
            "status": status,
            "proposal": proposal,
            "issues": [i.model_dump() for i in open_issues],
            "assumptions": [f"{p} defaulted to '{v}'" for p, v in assumptions.items()],
            "evidence": extracted.evidence,
        })
