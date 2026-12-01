"""Tests for value normalisation and JSON extraction."""

from app.domain.jsonutil import coerce_json
from app.domain.normalizers import normalize_value, to_horizon, to_money_string, to_percent_string


def test_money():
    assert to_money_string("R8.5m") == "8500000"
    assert to_money_string("1,200,000") == "1200000"
    assert to_money_string("R 250k") == "250000"


def test_percent():
    assert to_percent_string("0.75%") == "0.75"


def test_horizon_floors():
    assert to_horizon("seven years") == "5 years+"
    assert to_horizon("3 yrs") == "3 years+"


def test_normalize_value_enum_and_failure():
    assert normalize_value("objective.riskProfileCategory", "moderate")[0] == "Moderate"
    value, issue = normalize_value("objective.riskProfileCategory", "spicy")
    assert value is None and issue is not None


def test_coerce_json_handles_fences():
    assert coerce_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert coerce_json('Sure! {"a": 2} done') == {"a": 2}
