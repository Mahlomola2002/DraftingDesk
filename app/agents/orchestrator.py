"""Orchestrator: the root ADK agent.

Reads `mode` from session state (set by the API/service, not by an LLM) and dispatches:
  * draft / answers  -> DraftingWorkflowAgent (answers = the adviser replied to a question)
  * rewrite          -> rewrite agent on the selected field (deterministic route; the UI
                        already knows a selection exists, so no decider call)
  * instruction      -> decider agent classifies a typed instruction without a selection,
                        then dispatches to rewrite, field_edit or redraft
  * field_edit       -> deterministic: normalise + validate the new value, no LLM prose.
Rewrite and field_edit results are NOT applied automatically: they are stored as
`pending_change` (field, original, proposed, issues) so the UI can show a diff and the user
accepts or rejects it.
"""

import json
from typing import AsyncGenerator

from google.adk.agents import BaseAgent, LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from app.agents.events import delta_event, text_event
from app.agents.runner_utils import run_required
from app.agents.workflow import DraftingWorkflowAgent
from app.domain import schema
from app.domain.jsonutil import parse_model
from app.domain.models import DeciderResult, Issue, RewriteResult
from app.domain.normalizers import normalize_value
from app.domain.paths import get_path, set_path
from app.domain.validator import ungrounded_numbers, validate_proposal


class OrchestratorAgent(BaseAgent):
    decider: LlmAgent
    drafting: DraftingWorkflowAgent
    rewriter: LlmAgent

    def __init__(self, *, decider: LlmAgent, drafting: DraftingWorkflowAgent,
                 rewriter: LlmAgent, name: str = "orchestrator"):
        super().__init__(
            name=name,
            description="Routes drafting, rewriting and field edits.",
            sub_agents=[decider, drafting, rewriter],
            decider=decider, drafting=drafting, rewriter=rewriter,
        )

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        state = ctx.session.state
        mode = state.get("mode", "draft")
        field_path = state.get("rewrite_field_path")
        new_value = None

        if mode == "instruction":
            async for event in run_required(self.decider, ctx, "decider_raw", self.name):
                yield event
            decision = parse_model(DeciderResult, ctx.session.state.get("decider_raw"),
                                   self.decider.name)
            mode = {"rewrite": "rewrite", "field_edit": "field_edit",
                    "redraft": "draft"}[decision.intent]
            field_path, new_value = decision.field_path, decision.new_value
            if mode == "rewrite" and field_path:
                proposal = ctx.session.state.get("proposal") or {}
                yield delta_event(ctx, self.name, {
                    "rewrite_field_path": field_path,
                    "rewrite_selected_text": get_path(proposal, field_path, ""),
                    "rewrite_instruction": ctx.session.state.get("instruction", ""),
                })

        if mode in ("draft", "answers"):
            async for event in self.drafting.run_async(ctx):
                yield event
        elif mode == "rewrite":
            async for event in self._rewrite(ctx):
                yield event
        elif mode == "field_edit":
            async for event in self._field_edit(ctx, field_path, new_value):
                yield event

    # ------------------------------------------------------------------------------------
    async def _rewrite(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        state = ctx.session.state
        path = state.get("rewrite_field_path", "")
        if path not in schema.PROSE_FIELDS:
            yield text_event(ctx, self.name, "That field cannot be rewritten.", {
                "pending_change": None,
                "issues": [Issue(field=path, code="not_prose",
                                 message="Only prose sections can be rewritten.").model_dump()]})
            return
        yield delta_event(ctx, self.name, {
            "proposal_json": json.dumps(state.get("proposal") or {}, indent=2)})
        async for event in run_required(self.rewriter, ctx, "rewrite_raw", self.name):
            yield event
        state = ctx.session.state
        result = parse_model(RewriteResult, state.get("rewrite_raw"), self.rewriter.name)
        original = state.get("rewrite_selected_text", "")
        issues = []
        sources = [state.get("notes", ""), state.get("query", ""), original,
                   state.get("proposal_json", "")]
        bad = ungrounded_numbers(result.new_text, sources)
        if bad:
            issues.append(Issue(field=path, code="ungrounded_number", severity="warning",
                                message=f"New numbers not found in proposal or notes: {sorted(bad)}"))
        yield text_event(ctx, self.name, "Rewrite ready for review.", {
            "pending_change": {"field": path, "original": original,
                               "proposed": result.new_text,
                               "issues": [i.model_dump() for i in issues]}})

    async def _field_edit(self, ctx: InvocationContext, path, raw) -> AsyncGenerator[Event, None]:
        proposal = json.loads(json.dumps(ctx.session.state.get("proposal") or {}))
        if not path or raw is None:
            yield text_event(ctx, self.name, "I could not tell which field to change.", {
                "pending_change": None})
            return
        value, issue = normalize_value(path, raw)
        original = get_path(proposal, path)
        issues = [issue] if issue else []
        if not issue:
            set_path(proposal, path, value)
            issues += validate_proposal(proposal)
        yield text_event(ctx, self.name, "Edit ready for review.", {
            "pending_change": {"field": path, "original": original, "proposed": value,
                               "issues": [i.model_dump() for i in issues]}})
