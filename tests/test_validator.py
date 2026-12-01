"""Tests for the deterministic validator and completeness checks."""

from app.domain.validator import (
    apply_defaults, find_missing_fields, ungrounded_numbers, validate_proposal,
)


def good():
    return {
        "clientName": "A Client", "applyModel": "balanced",
        "goalAssessment": {"currency": "ZAR"},
        "strategy": {"keyFigures": {"totalInvestment": "8500000"}},
        "objective": {"riskProfileCategory": "Moderate", "investmentHorizon": "5 years+"},
        "fees": {"advisorFee": "0.75"},
    }


def test_good_proposal_has_no_errors():
    assert [i for i in validate_proposal(good()) if i.severity == "error"] == []


def test_misplaced_key_figures_flagged():
    p = good()
    p["goalAssessment"]["keyFigures"] = {"totalInvestment": "1"}
    assert any(i.code == "misplaced" for i in validate_proposal(p))


def test_bad_enum_and_format():
    p = good()
    p["objective"]["investmentHorizon"] = "4 years"
    p["strategy"]["keyFigures"]["totalInvestment"] = "R8,500,000"
    codes = {i.code for i in validate_proposal(p)}
    assert {"enum", "format"} <= codes


def test_currency_model_mismatch():
    p = good()
    p["applyModel"] = "global-growth"
    assert any(i.code == "currency_model_mismatch" for i in validate_proposal(p))


def test_allocation_must_sum_to_100():
    p = good()
    del p["applyModel"]
    p["strategy"]["allocation"] = [{"class": "Cash", "key": "cash", "percent": 40}]
    assert any(i.code == "sum" for i in validate_proposal(p))


def test_missing_fields_and_defaults():
    report = find_missing_fields({"clientName": "X"})
    assert "strategy.keyFigures.totalInvestment" in report.required_missing
    p = {}
    assert apply_defaults(p)["introGreetTo"] == "client"


def test_advisor_letter_requires_planner():
    p = good()
    p["introGreetTo"] = "advisor"
    assert "financialPlanner" in find_missing_fields(p).required_missing


def test_ungrounded_numbers():
    assert ungrounded_numbers("Invest R8,500,000 at 7%", ["R8 500 000 to invest"]) == {"7"}
