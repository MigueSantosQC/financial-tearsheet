"""Unit tests for the ratio engine. Run: python -m pytest tests -q
Tiny synthetic company: numbers chosen so every expected value is checkable by hand."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import pytest

from checks import run_checks
from ratios import audit_flags, compute_ratios, load_financials, scenarios, trend

CSV = """item,FY1,FY2
company,TestCo,
ticker,TST,
currency,EUR,
unit,millions,
source,synthetic,
fiscal_year_end,2025-01-31,2026-01-31
revenue,100,110
gross_profit,40,44
ebitda,20,22
ebit,15,16
net_income,10,9
total_assets,100,105
equity,60,
non_current_liabilities,15,
current_assets,50,45
current_liabilities,25,30
inventories,10,10
receivables,5,5
cash,20,15
short_term_investments,0,0
"""


@pytest.fixture
def fin(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text(CSV, encoding="utf-8")
    return load_financials(str(f))


def get(ratios, name):
    return next(r for r in ratios if r.name == name)


def test_basic_ratios(fin):
    r = compute_ratios(fin, config={"flag_thresholds": {}, "scenarios":
                       {"downside": {"growth_delta": -0.05, "margin_delta": -0.01},
                        "upside": {"growth_delta": 0.035, "margin_delta": 0.005}}})
    assert get(r, "Gross margin").values["FY1"] == pytest.approx(0.40)
    assert get(r, "Current ratio").values["FY2"] == pytest.approx(45 / 30)
    assert get(r, "Revenue growth").values["FY2"] == pytest.approx(0.10)
    assert get(r, "Revenue growth").values["FY1"] is None  # no prior year


def test_missing_data_yields_none_not_crash(fin):
    r = compute_ratios(fin)
    assert get(r, "Return on equity").values["FY2"] is None  # FY2 equity is blank


def test_polarity(fin):
    r = compute_ratios(fin)
    # current ratio fell 2.0 -> 1.5: higher-is-better, so direction must be 'bad'
    _, direction = trend(get(r, "Current ratio"), fin["years"])
    assert direction == "bad"


def test_adverse_flag_generated(fin):
    r = compute_ratios(fin)
    notes = audit_flags(r, fin["years"])
    assert any("Current ratio" in n for n in notes)      # -0.5x breaches -0.15x threshold
    assert any("Net income growth" in n for n in notes)  # -10% breaches -5% threshold


def test_scenarios_base_matches_actuals(fin):
    sc = scenarios(fin)
    assert sc["Base"]["growth"] == pytest.approx(0.10)
    assert sc["Base"]["revenue"] == pytest.approx(121.0)


def test_checks_report_missing_equity(fin):
    msgs = [m for _, m in run_checks(fin)]
    assert any("equity (FY2)" in m for m in msgs)
