"""Human-readable clarification questions.

Turns a list of missing field paths into ONE consolidated message for the adviser, with a
friendly label and a hint about the expected format for each field. Used when the drafting
workflow pauses in the `awaiting_user` state.
"""

LABELS = {
    "clientName": ("client name", ""),
    "strategy.keyFigures.totalInvestment": ("amount to invest", "e.g. R8.5m"),
    "goalAssessment.currency": ("currency", "ZAR, USD, GBP or EUR"),
    "objective.riskProfileCategory": (
        "risk profile", "Conservative, Moderately Conservative, Moderate, "
        "Moderately Aggressive or Aggressive"),
    "objective.investmentHorizon": ("investment horizon", "1, 3 or 5+ years"),
    "financialPlanner": ("financial planner's name", "needed because the letter is to the advisor"),
    "replacements.details": ("details of the portfolio being replaced", ""),
}


def build_question(missing: list[str]) -> str:
    parts = []
    for path in missing:
        label, hint = LABELS.get(path, (path, ""))
        parts.append(f"- {label}" + (f" ({hint})" if hint else ""))
    return "I need a few more details before I can draft this proposal:\n" + "\n".join(parts)
