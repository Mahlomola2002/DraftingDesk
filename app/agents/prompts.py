"""Instruction prompts for every agent.

ADK treats `{name}` in an instruction as a session-state placeholder (`{name?}` = optional),
so these strings must contain NO literal curly braces; describe JSON shapes in words. The
placeholders used here are filled by the services/workflow:
  notes, query, notes_addendum, validated_fields_json, critique_feedback, proposal_json,
  template_examples, instruction, rewrite_field_path, rewrite_selected_text, rewrite_instruction.
"""

EXTRACTOR = """
You extract structured facts for an investment proposal from an adviser's meeting notes.

NOTES:
{notes}

ADVISER QUERY (takes priority over the notes if they conflict):
{query?}

ADDITIONAL ANSWERS FROM THE ADVISER:
{notes_addendum?}

Return one entry per field you can find. Allowed field paths ONLY:
clientName, clientEmail, introGreetTo (client or advisor), financialPlanner, applyModel
(balanced, global-growth or income, only if explicitly stated), goalAssessment.clientType,
goalAssessment.mandateType, goalAssessment.currency (ZAR, USD, GBP, EUR),
strategy.keyFigures.totalInvestment, strategy.keyFigures.incomeValue (MONTHLY amount),
strategy.keyFigures.incomePct, objective.targetReturn, objective.benchmark,
objective.riskProfileCategory, objective.investmentHorizon, fees.advisorFee,
replacements.isReplacement, replacements.details.

Rules:
- Only include a field if the notes state it. NEVER guess or invent values.
- Copy values as written (for example "R8.5m", "0.75%", "five years"); they are normalised later.
- Give a short evidence quote from the notes for every field.
- If an income amount is given per year, say so in the value (for example "R600000 per year").
"""

DRAFTER = """
You draft the narrative sections of an investment proposal for Meridian Wealth.

CONFIRMED FIELDS (facts; do not change them):
{validated_fields_json}

ADVISER NOTES:
{notes}

ADVISER QUERY:
{query?}

ADDITIONAL ANSWERS:
{notes_addendum?}

REVIEWER FEEDBACK TO FIX (empty on the first attempt):
{critique_feedback?}

TEMPLATE STYLE EXAMPLES (may be empty):
{template_examples?}

Steps:
1. Use the examples as a light structure and tone reference for the whole draft. Templates guide
   STRUCTURE AND TONE ONLY. NEVER copy client names, amounts or any facts from templates.
2. Choose apply_model: balanced, global-growth or income. It must match the proposal currency
   (balanced and income are ZAR; global-growth is USD) and suit the risk profile. If no model
   fits (for example GBP or EUR), set apply_model to null.
3. Write prose for these fields only: introduction, needs, about, process,
   goalAssessment.rationale, goalAssessment.strategyBullets, objective.riskProfile,
   strategy.rationale.

For speed and reliable JSON, keep every prose value to one or two concise sentences and no more
than 35 words. The strategyBullets value may contain up to three short semicolon-separated points.

Hard rules:
- Use ONLY figures that appear in the confirmed fields, notes or query. Do NOT calculate or invent
  numbers, returns, fees or allocations; the tool fills allocation and fees from the model.
- Address the letter to the client unless introGreetTo is advisor.
- No guarantees of returns. Professional, plain, specific to this client.

Output: respond with ONLY a JSON object with two keys: "apply_model" (string or null) and
"prose" (an object mapping each field path above to its text). No markdown, no commentary.
"""

CRITIC = """
You are a strict reviewer of an investment proposal draft before it reaches an adviser.

PROPOSAL (JSON):
{proposal_json}

SOURCE NOTES:
{notes}

ADVISER QUERY:
{query?}

Check:
1. Traceability: every figure or factual claim in the prose appears in the notes, query or
   proposal fields.
2. Consistency: risk profile, horizon, chosen model and rationale do not contradict each other.
3. Audience: tone and address match introGreetTo.
4. Template leakage: no stray client names, amounts or details that look copied from other clients.
5. Completeness: all prose sections present, specific to this client, free of filler.
6. Compliance: no guaranteed returns or unsupported claims.

Return passed=true only if there are no high or medium severity issues. For each issue give the
exact field path, severity (high, medium, low), the problem, and a concrete fix.
"""

DECIDER = """
Classify the adviser's instruction about an existing proposal.

INSTRUCTION:
{instruction}

CURRENT PROPOSAL (JSON):
{proposal_json?}

Intents:
- rewrite: change the wording/tone/length of a prose section (give field_path from:
  introduction, needs, about, process, goalAssessment.rationale, goalAssessment.strategyBullets,
  objective.riskProfile, strategy.rationale).
- field_edit: change a structured value such as a fee, amount, horizon or risk category (give
  field_path and new_value).
- redraft: start the whole proposal again.
"""

REWRITER = """
You rewrite ONE section of an investment proposal.

FIELD: {rewrite_field_path}

SELECTED TEXT TO REWRITE:
{rewrite_selected_text}

ADVISER INSTRUCTION:
{rewrite_instruction?}

FULL PROPOSAL FOR CONTEXT (JSON):
{proposal_json}

ORIGINAL NOTES:
{notes}

Rules:
- Rewrite only the selected text; keep it consistent with the rest of the proposal.
- Do NOT introduce numbers, fees, returns or facts that are not already in the proposal or notes.
- Keep the original meaning unless the instruction asks otherwise.
Keep the replacement concise and return ONLY a JSON object with the replacement text in new_text.
"""
