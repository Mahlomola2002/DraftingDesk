"""Deterministic normalisation of extracted values.

LLMs return values "as written" ("R8.5m", "0.75%", "five years", "moderate risk"). This module
converts them into what the proposal tool accepts: digit strings for money/percent fields and
exact dropdown values for enums. Anything that cannot be normalised is reported as an `Issue`
so the workflow can ask the user instead of guessing. Also assembles flat {path: value}
mappings into the nested proposal object.
"""

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from app.domain import schema
from app.domain.models import Issue
from app.domain.paths import set_path

_MULTIPLIERS = {
    "k": Decimal(1_000),
    "thousand": Decimal(1_000),
    "m": Decimal(1_000_000),
    "mn": Decimal(1_000_000),
    "million": Decimal(1_000_000),
    "bn": Decimal(1_000_000_000),
    "b": Decimal(1_000_000_000),
    "billion": Decimal(1_000_000_000),
}
_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_CURRENCY_ALIASES = {
    "r": "ZAR", "zar": "ZAR", "rand": "ZAR", "rands": "ZAR",
    "$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD",
    "£": "GBP", "gbp": "GBP", "pound": "GBP", "pounds": "GBP",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
}


def to_money_string(raw: str) -> Optional[str]:
    """'R8.5m' -> '8500000'; '1,200,000' -> '1200000'; None if unparseable."""
    text = raw.strip().lower().replace(",", "").replace(" ", "")
    match = re.search(r"(\d+(?:\.\d+)?)([a-z]*)", text)
    if not match:
        return None
    try:
        number = Decimal(match.group(1))
    except InvalidOperation:
        return None
    suffix = match.group(2)
    if suffix in _MULTIPLIERS:
        number *= _MULTIPLIERS[suffix]
    return str(int(number)) if number == number.to_integral_value() else str(number)


def to_percent_string(raw: str) -> Optional[str]:
    """'0.75%' -> '0.75'; '.5 %' -> '0.5'."""
    match = re.search(r"(\d*\.?\d+)", raw.replace(",", "."))
    if not match:
        return None
    return str(Decimal(match.group(1)).normalize())


def to_horizon(raw: str) -> Optional[str]:
    """Maps a stated horizon to the dropdown by flooring: '7 years' -> '5 years+'."""
    text = raw.strip().lower()
    for word, num in _WORD_NUMBERS.items():
        text = re.sub(rf"\b{word}\b", str(num), text)
    match = re.search(r"\d+", text)
    if not match:
        return None
    years = int(match.group())
    if years >= 5:
        return "5 years+"
    if years >= 3:
        return "3 years+"
    return "1 year+" if years >= 1 else None


def to_enum(raw: str, options: list[str]) -> Optional[str]:
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    for opt in options:
        if cleaned == opt.lower():
            return opt
    return None


def to_currency(raw: str) -> Optional[str]:
    return _CURRENCY_ALIASES.get(raw.strip().lower()) or (
        raw.strip().upper() if raw.strip().upper() in {"ZAR", "USD", "GBP", "EUR"} else None
    )


def normalize_value(path: str, raw: Any) -> tuple[Any, Optional[Issue]]:
    """Normalise one extracted value. Returns (value_or_None, issue_or_None)."""
    if raw is None:
        return None, None
    text = str(raw).strip()
    result: Any = text
    if path in schema.MONEY_FIELDS:
        result = to_money_string(text)
    elif path in schema.PERCENT_FIELDS:
        result = to_percent_string(text)
    elif path == "objective.investmentHorizon":
        result = to_horizon(text)
    elif path in schema.ENUM_FIELDS:
        result = to_enum(text, schema.ENUM_FIELDS[path])
    elif path == "goalAssessment.currency":
        result = to_currency(text)
    elif path == "applyModel":
        result = text.lower() if text.lower() in schema.MODELS else None
    elif path == "replacements.isReplacement":
        result = text.lower() in {"true", "yes", "y", "1"}
    if result is None:
        return None, Issue(
            field=path, code="unparseable",
            message=f"Could not interpret '{text}' as a valid value for {path}.",
        )
    return result, None


def assemble_proposal(fields: dict[str, Any]) -> dict:
    """Turn {dotted.path: value} into the nested proposal object."""
    proposal: dict = {}
    for path, value in fields.items():
        set_path(proposal, path, value)
    return proposal
