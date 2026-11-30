"""Drives the practice GST portal in a real browser (no API): captcha, pop-ups, session expiry, approval, OTP.
Run with:  set SUNDAY_BROWSER_TESTS=1  then  python -m pytest tests/test_portal_browser.py"""
from __future__ import annotations

import os
import re

import pytest

from sunday_agent.business.portal import Portal, fy_of
from sunday_agent.business.portal_operator import PortalOperator, StopForOwner
from sunday_agent.business.server import WebServer

pytestmark = pytest.mark.skipif(os.environ.get("SUNDAY_BROWSER_TESTS") != "1", reason="set SUNDAY_BROWSER_TESTS=1 to drive a real browser")

OUT = {"taxable": 287000, "igst": 9000, "cgst": 21330, "sgst": 21330}
ITC = {"igst": 0, "cgst": 15300, "sgst": 15300}


def _setup(tmp_path, port):  # noqa: ANN001, ANN202
    p = Portal("sharmasteel27", "Demo@1234", "27AAKPS4821L1Z3", "Rakesh Sharma", session_expiry=True, seed=port)
    w = WebServer(port=port)
    w.mount("/gst/", p.handle)
    w.start()
    owner = lambda kind, prompt, img: list(p.pre.values())[-1] if kind == "captcha" else re.search(r"\d{6}", p.latest_sms()["text"]).group(0)  # noqa: E731
    return p, w, owner


def test_files_gstr3b_like_a_person(tmp_path):  # noqa: ANN001
    p, w, owner = _setup(tmp_path, 8781)
    steps: list[str] = []
    approvals: list[float] = []
    op = PortalOperator(w.base, tmp_path, lambda a, d, s: steps.append(a), owner, lambda t, d, amt, s: approvals.append(amt) or True, headless=True, slow_mo=0)
    res = op.file_gstr3b("sharmasteel27", "Demo@1234", fy_of(2026, 10), "October", OUT, ITC, 21060, "pay", {})
    w.stop()
    assert res["arn"].startswith("AA27") and res["cash_paid"] == 21060
    assert approvals == [21060] and p.filings[0]["arn"] == res["arn"]
    assert "portal_session_expired" in steps and "closed_popup" in steps  # coped with the messy parts
    assert len(list(tmp_path.glob("*.png"))) >= 10


def test_stops_before_paying_when_amounts_disagree(tmp_path):  # noqa: ANN001
    p, w, owner = _setup(tmp_path, 8782)
    approvals: list[float] = []
    op = PortalOperator(w.base, tmp_path, lambda *a: None, owner, lambda *a: approvals.append(1) or True, headless=True, slow_mo=0)
    with pytest.raises(StopForOwner, match="my books say"):
        op.file_gstr3b("sharmasteel27", "Demo@1234", fy_of(2026, 10), "October", OUT, ITC, 20000, "pay", {})
    w.stop()
    assert approvals == [] and p.filings == [] and p.cash_balance == 100000
