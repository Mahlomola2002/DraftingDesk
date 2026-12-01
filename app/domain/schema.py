"""Constants describing the Meridian proposal tool's data contract.

Mirrors `schema.json` / `proposal-schema.md`: allowed enum values, model portfolios and
their currencies, which fields are required / conditionally required / defaultable, and
which fields are free-text prose the LLM may write. Keeping this in one module means the
validator, normalizers, prompts and agents all agree on the same rules.

If the tool's schema changes, this is the first file to update.
"""

RISK_CATEGORIES = [
    "Conservative",
    "Moderately Conservative",
    "Moderate",
    "Moderately Aggressive",
    "Aggressive",
]
HORIZONS = ["1 year+", "3 years+", "5 years+"]
INTRO_GREET_TO = ["client", "advisor"]
STATUSES = ["draft", "complete"]
ALLOCATION_KEYS = [
    "sa-equity", "intl-equity", "fixed-interest", "bonds", "property", "cash", "other",
]

# applyModel id -> portfolio info
MODELS: dict[str, dict] = {
    "balanced": {"name": "Meridian Balanced Portfolio", "currency": "ZAR"},
    "global-growth": {"name": "Meridian Global Growth Portfolio", "currency": "USD"},
    "income": {"name": "Meridian Income Portfolio", "currency": "ZAR"},
}

# ASSUMPTION (confirm with the business): which risk categories each model suits.
# Used only to raise *warnings* about inconsistent proposals.
MODEL_RISK_COMPATIBILITY: dict[str, list[str]] = {
    "balanced": ["Moderately Conservative", "Moderate", "Moderately Aggressive"],
    "global-growth": ["Moderately Aggressive", "Aggressive"],
    "income": ["Conservative", "Moderately Conservative", "Moderate"],
}

# Required before drafting may start. Dotted paths into the proposal object.
REQUIRED_FIELDS = [
    "clientName",
    "strategy.keyFigures.totalInvestment",
    "goalAssessment.currency",
    "objective.riskProfileCategory",
    "objective.investmentHorizon",
]

# Defaults applied (and flagged to the adviser) when the notes are silent.
DEFAULTS = {
    "introGreetTo": "client",
    "goalAssessment.mandateType": "Discretionary",
    "status": "draft",
}

# Fields the draft agent (and rewrite agent) are allowed to write. Anything else is
# either extracted from notes, supplied by the tool via `applyModel`, or user-edited.
PROSE_FIELDS = [
    "introduction",
    "needs",
    "about",
    "process",
    "goalAssessment.rationale",
    "goalAssessment.strategyBullets",
    "objective.riskProfile",
    "strategy.rationale",
]

# Fields whose values must be plain digit strings (no separators / symbols).
MONEY_FIELDS = [
    "strategy.keyFigures.totalInvestment",
    "strategy.keyFigures.portfolioValue",
    "strategy.keyFigures.platformValue",
    "strategy.keyFigures.incomeValue",  # MONTHLY drawdown
]
PERCENT_FIELDS = [
    "strategy.keyFigures.portfolioPct",
    "strategy.keyFigures.platformPct",
    "strategy.keyFigures.incomePct",
    "fees.management",
    "fees.advisorFee",
    "fees.adminFee",
    "fees.brokerage",
]
ENUM_FIELDS = {
    "objective.riskProfileCategory": RISK_CATEGORIES,
    "objective.investmentHorizon": HORIZONS,
    "introGreetTo": INTRO_GREET_TO,
    "status": STATUSES,
}

# Fields the extraction agent may fill from notes (anything else it returns is dropped).
EXTRACTABLE_FIELDS = [
    "clientName",
    "clientEmail",
    "introGreetTo",
    "financialPlanner",
    "applyModel",
    "goalAssessment.clientType",
    "goalAssessment.mandateType",
    "goalAssessment.currency",
    *MONEY_FIELDS,
    "strategy.keyFigures.incomePct",
    "objective.targetReturn",
    "objective.benchmark",
    "objective.riskProfileCategory",
    "objective.investmentHorizon",
    "fees.advisorFee",
    "replacements.isReplacement",
    "replacements.details",
]
