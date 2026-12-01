"""Deterministic validation of proposal objects (no LLM involved).

Implements the rules from the proposal tool's schema and quirks:
  * required / conditionally-required / defaultable field detection (drives the
    "ask the user" pause),
  * enum, digit-string and currency/model consistency checks,
  * allocation integrity (keys valid, totals 100),
  * the "amounts must live under strategy.keyFigures" quirk,
  * a numeric-grounding check that flags numbers in prose that appear in no source text.

Used by the drafting workflow (before critique), by the rewrite path (when numbers/enums
change) and by the API (when a user edits a field directly).
"""

import json
import re
from dataclasses import dataclass, field

from app.domain import schema
from app.domain.models import Issue
from app.domain.paths import flatten, get_path, set_path

_DIGITS = re.compile(r"^\d+(\.\d+)?$")


@dataclass
class MissingReport:
    required_missing: list[str] = field(default_factory=list)
    defaults_applied: dict[str, str] = field(default_factory=dict)


def apply_defaults(proposal: dict) -> dict[str, str]:
    """Fill defaultable fields in place; return {path: default} for flagging to the adviser."""
    applied: dict[str, str] = {}
    for path, default in schema.DEFAULTS.items():
        if get_path(proposal, path) in (None, ""):
            set_path(proposal, path, default)
            applied[path] = default
    return applied


def find_missing_fields(proposal: dict) -> MissingReport:
    """Which required or conditionally-required fields are still absent?"""
    report = MissingReport()
    for path in schema.REQUIRED_FIELDS:
        if get_path(proposal, path) in (None, ""):
            report.required_missing.append(path)

    if get_path(proposal, "introGreetTo") == "advisor" and not proposal.get("financialPlanner"):
        report.required_missing.append("financialPlanner")
    if get_path(proposal, "replacements.isReplacement") and not get_path(
        proposal, "replacements.details"
    ):
        report.required_missing.append("replacements.details")
    return report


def validate_proposal(proposal: dict) -> list[Issue]:
    """Run every deterministic rule. Returns issues (errors and warnings)."""
    issues: list[Issue] = []

    # Quirk: amounts under goalAssessment.keyFigures are silently ignored by the tool.
    if "keyFigures" in (proposal.get("goalAssessment") or {}):
        issues.append(Issue(
            field="goalAssessment.keyFigures", code="misplaced",
            message="Amounts must be under strategy.keyFigures; the tool ignores this location.",
        ))

    # Enums
    for path, options in schema.ENUM_FIELDS.items():
        value = get_path(proposal, path)
        if value is not None and value not in options:
            issues.append(Issue(
                field=path, code="enum",
                message=f"'{value}' is not one of {options}.",
            ))

    # Digit strings
    for path in schema.MONEY_FIELDS + schema.PERCENT_FIELDS:
        value = get_path(proposal, path)
        if value is not None and not (isinstance(value, str) and _DIGITS.match(value)):
            issues.append(Issue(
                field=path, code="format",
                message=f"'{value}' must be a plain digit string (no separators or symbols).",
            ))

    fee = get_path(proposal, "fees.advisorFee")
    if isinstance(fee, str) and _DIGITS.match(fee) and float(fee) > 5:
        issues.append(Issue(
            field="fees.advisorFee", code="range",
            message=f"Advisor fee {fee}% looks implausible (expected a percentage such as 0.75).",
        ))

    # Model / allocation
    model = proposal.get("applyModel")
    allocation = get_path(proposal, "strategy.allocation")
    currency = get_path(proposal, "goalAssessment.currency")
    if model is not None and model not in schema.MODELS:
        issues.append(Issue(field="applyModel", code="enum",
                            message=f"Unknown model '{model}'."))
    if model is None and not allocation:
        issues.append(Issue(
            field="applyModel", code="model_or_allocation",
            message="Choose a model portfolio or supply a bespoke strategy.allocation.",
        ))
    if model in schema.MODELS and currency and schema.MODELS[model]["currency"] != currency:
        issues.append(Issue(
            field="goalAssessment.currency", code="currency_model_mismatch",
            message=f"Model '{model}' is {schema.MODELS[model]['currency']} but proposal "
                    f"currency is {currency}.",
        ))
    if allocation:
        issues.extend(_validate_allocation(allocation))

    # Consistency (warnings: thresholds are business assumptions)
    risk = get_path(proposal, "objective.riskProfileCategory")
    if model in schema.MODEL_RISK_COMPATIBILITY and risk:
        if risk not in schema.MODEL_RISK_COMPATIBILITY[model]:
            issues.append(Issue(
                field="objective.riskProfileCategory", code="risk_model_mismatch",
                severity="warning",
                message=f"Risk category '{risk}' is unusual for the '{model}' model.",
            ))
    income = get_path(proposal, "strategy.keyFigures.incomeValue")
    total = get_path(proposal, "strategy.keyFigures.totalInvestment")
    if _is_num(income) and _is_num(total) and float(income) >= float(total):
        issues.append(Issue(
            field="strategy.keyFigures.incomeValue", code="income_vs_total", severity="warning",
            message="Monthly income drawdown is >= total investment; check it is not an annual figure.",
        ))

    for path in ("financialPlanner",):
        if get_path(proposal, "introGreetTo") == "advisor" and not proposal.get(path):
            issues.append(Issue(field=path, code="conditional_required",
                                message="Required when the letter is addressed to the advisor."))
    return issues


def _validate_allocation(allocation: list[dict]) -> list[Issue]:
    issues: list[Issue] = []
    total = 0.0
    for i, row in enumerate(allocation):
        key, pct = row.get("key"), row.get("percent")
        if key is not None and key not in schema.ALLOCATION_KEYS:
            issues.append(Issue(field=f"strategy.allocation[{i}].key", code="enum",
                                message=f"'{key}' not in {schema.ALLOCATION_KEYS}."))
        if not isinstance(pct, (int, float)) or not 0 <= pct <= 100:
            issues.append(Issue(field=f"strategy.allocation[{i}].percent", code="range",
                                message="Percent must be a number between 0 and 100."))
        else:
            total += pct
    if abs(total - 100) > 0.01:
        issues.append(Issue(field="strategy.allocation", code="sum",
                            message=f"Allocation sums to {total}, expected 100."))
    return issues


def _is_num(value) -> bool:
    return isinstance(value, str) and bool(_DIGITS.match(value))


# --- numeric grounding -----------------------------------------------------------------
_NUMBER = re.compile(r"\d[\d,\s]*(?:\.\d+)?")


def extract_numbers(text: str) -> set[str]:
    out = set()
    for m in _NUMBER.finditer(text):
        cleaned = re.sub(r"[,\s]", "", m.group())
        if cleaned:
            out.add(cleaned.rstrip("."))
    return out


def ungrounded_numbers(text: str, sources: list[str]) -> set[str]:
    """Numbers present in `text` that appear in none of the source strings."""
    allowed: set[str] = set()
    for src in sources:
        allowed |= extract_numbers(src)
    return extract_numbers(text) - allowed


def check_prose_grounding(proposal: dict, sources: list[str]) -> list[Issue]:
    """Warn about numbers in prose fields that cannot be traced to notes / fields."""
    sources = [*sources, json.dumps(flatten({k: v for k, v in proposal.items()
                                             if k not in schema.PROSE_FIELDS}))]
    issues = []
    for path in schema.PROSE_FIELDS:
        text = get_path(proposal, path)
        if isinstance(text, str):
            bad = ungrounded_numbers(text, sources)
            if bad:
                issues.append(Issue(
                    field=path, code="ungrounded_number", severity="warning",
                    message=f"Numbers not found in notes or proposal fields: {sorted(bad)}.",
                ))
    return issues
