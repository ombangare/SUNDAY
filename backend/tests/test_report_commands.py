from datetime import date

import pytest

from sunday_agent import router


@pytest.mark.parametrize(("command", "expected_month"), [
    ("Start month end sales", date.today().strftime("%Y-%m")),
    ("start month-end close", date.today().strftime("%Y-%m")),
    ("run month end sales report", date.today().strftime("%Y-%m")),
    ("month end sells", date.today().strftime("%Y-%m")),
    ("run month-end sales reports", date.today().strftime("%Y-%m")),
    ("run month in sales report", date.today().strftime("%Y-%m")),
    ("Run month and sales report.", date.today().strftime("%Y-%m")),
    ("generate my month-end sales report for February 2026", "2026-02"),
    ("prepare the month‑end close for June, 2026, please", "2026-06"),
    ("run month end sales 2024-02", "2024-02"),
])
def test_report_through_router(monkeypatch, command, expected_month):
    periods = []

    def export(store, documents, month, token):
        periods.append(month)
        return "report.xlsx", True, "Current invoices total 50.00 rupees."

    monkeypatch.setattr(router, "close_report", export)
    result = router.Router(None, None, None, None).run(command, None)
    assert periods == [expected_month]
    assert "report.xlsx" in result


@pytest.mark.parametrize("suffix", ["for February", "for 2/3", "for", "for 2026-15", "for February or March 2026"])
def test_ambiguous_month_does_not_export(suffix):
    with pytest.raises(ValueError, match="Which sales month"):
        router.Router(None, None, None, None).run("run month end sales report " + suffix, None)


def test_relative_months_at_year_boundary():
    assert router.report_month("for last month", date(2026, 1, 1)) == "2025-12"
    assert router.report_month("this month", date(2026, 1, 1)) == "2026-01"
