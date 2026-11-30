"""Operates the tax portal through a real browser window, like a human operator — no API.

It finds things by what is written on the screen (labels, button text, table row names), not by
fixed ids (the portal changes them every load), copes with pop-ups, spinners, "session about to
expire" warnings and expired sessions, takes a screenshot after every step for the audit log, and
STOPS to ask the owner for the captcha, for approval before money moves, and for the OTP.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("sunday.portal")


class StopForOwner(Exception):
    """Something doesn't add up or the owner said no: stop and report, don't guess."""


class PortalOperator:
    def __init__(
        self,
        base_url: str,
        shots: Path,
        audit: Callable[[str, dict, str], None],
        ask: Callable[[str, str, str], str],
        approve: Callable[[str, dict, float, str], bool],
        headless: bool = False,
        slow_mo: int = 120,
        profile_dir: Path | None = None,
        narrate: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ):
        self.cancelled = cancelled or (lambda: False)
        self.base = base_url.rstrip("/")
        self.shots = shots
        self.audit = audit
        self.ask = ask
        self.approve = approve
        self.headless = headless
        self.slow_mo = slow_mo
        self.profile_dir = profile_dir
        self.narrate = narrate or (lambda s: None)
        self.page: Any = None
        self._pw: Any = None
        self._ctx: Any = None
        self.n = 0

    # ------------------------------------------------------------------ browser
    def open(self) -> None:
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        last: Exception | None = None
        for channel in ("msedge", "chrome", None):
            try:
                kw: dict[str, Any] = dict(timeout=15000, headless=self.headless, slow_mo=self.slow_mo, viewport={"width": 1280, "height": 860})
                if channel:
                    kw["channel"] = channel
                if self.profile_dir:
                    self._ctx = self._pw.chromium.launch_persistent_context(str(self.profile_dir), **kw)
                else:
                    self._ctx = self._pw.chromium.launch(**{k: v for k, v in kw.items() if k != "viewport"}).new_context(viewport=kw["viewport"])
                break
            except Exception as e:  # noqa: BLE001
                last = e
                continue
        if self._ctx is None:
            raise RuntimeError(f"couldn't start a browser (Edge/Chrome): {last}")
        self.page = self._ctx.pages[0] if getattr(self._ctx, "pages", None) else self._ctx.new_page()
        self.page.set_default_timeout(15000)
        self.page.on("dialog", lambda d: (self.audit("portal_alert", {"message": d.message}, ""), d.dismiss()))

    def close(self) -> None:
        try:
            if self._ctx:
                self._ctx.close()
        finally:
            if self._pw:
                self._pw.stop()

    def shot(self, what: str, detail: dict | None = None) -> str:
        if self.cancelled(): raise StopForOwner("Stopped by owner")
        self.n += 1
        path = self.shots / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{self.n:02d}-{re.sub(r'[^a-z0-9]+', '-', what.lower())[:40]}.png"
        try:
            self.page.screenshot(path=str(path), full_page=False)
        except Exception:  # noqa: BLE001
            path = Path("")
        self.audit(what, detail or {}, str(path) if str(path) else "")
        return str(path)

    # ------------------------------------------------------------------ small human-like helpers
    def _visible(self, locator: Any, timeout: float = 1.5) -> bool:
        if self.cancelled(): raise StopForOwner("Stopped by owner")
        try:
            locator.first.wait_for(state="visible", timeout=timeout * 1000)
            return True
        except Exception:  # noqa: BLE001
            return False

    def _dismiss_popups(self) -> None:
        for label in ("REMIND ME LATER", "CONTINUE"):
            btn = self.page.get_by_role("button", name=label)
            if self._visible(btn, 0.3):
                btn.first.click()
                self.audit("closed_popup", {"button": label}, "")

    def _session_expired(self) -> bool:
        return self._visible(self.page.get_by_text("Session Expired"), 0.3)

    # ------------------------------------------------------------------ steps
    def login(self, username: str, password: str, attempts: int = 3) -> None:
        for attempt in range(1, attempts + 1):
            self.page.goto(f"{self.base}/gst/")
            self.page.get_by_label("Username").fill(username)
            self.page.get_by_label("Password").fill(password)
            img = self.page.locator("img[alt=captcha]")
            cap_path = str(self.shots / f"captcha-{int(time.time())}.png")
            img.screenshot(path=cap_path)
            self.shot("portal_login_page", {"attempt": attempt})
            code = self.ask("captcha", "The portal shows a captcha. Please tell me the 5 digits in the image.", cap_path)
            code = re.sub(r"\D", "", code or "")
            if not code:
                raise StopForOwner("no captcha given")
            self.page.get_by_label("Type the characters").fill(code)
            self.page.get_by_role("button", name="LOGIN").click()
            self.page.wait_for_load_state()
            if self._visible(self.page.get_by_text("Taxpayer Dashboard"), 4):
                self.shot("portal_logged_in", {"attempt": attempt})
                return
            self.shot("portal_login_failed", {"attempt": attempt, "page_says": self.page.locator(".err").first.inner_text() if self._visible(self.page.locator(".err"), 0.5) else ""})
        raise StopForOwner("couldn't log in after 3 captcha attempts")

    def open_3b(self, fy: str, month: str) -> None:
        # the dashboard shows a notice pop-up a moment after loading
        self.page.wait_for_timeout(1000)
        self._dismiss_popups()
        self.page.get_by_text("Services ▾").click()
        self.page.get_by_text("Returns ▸").click()
        self.page.get_by_role("link", name="Returns Dashboard").click()
        self.page.get_by_label("Financial Year").select_option(label=fy)
        self.page.get_by_label("Return Filing Period").select_option(label=month)
        self.shot("portal_select_period", {"fy": fy, "month": month})
        self.page.get_by_role("button", name="SEARCH").click()
        tile = self.page.locator(".tile", has_text="GSTR-3B")
        tile.first.wait_for(state="visible", timeout=15000)
        tile.get_by_role("link", name="PREPARE ONLINE").click()
        self.page.wait_for_load_state()
        if self._visible(self.page.get_by_text("Acknowledgement"), 1):
            raise StopForOwner("this return is already filed")
        self.shot("portal_3b_opened", {"fy": fy, "month": month})

    def fill_3b(self, out: dict, itc: dict) -> None:
        for q in ("outward taxable supplies", "Input Tax Credit"):
            self.page.locator("p", has_text=q).get_by_label("Yes").check()
        self.page.get_by_role("button", name="NEXT").click()
        # table 3.1
        self.page.locator(".tile", has_text="3.1 Tax on outward").click()
        row = self.page.locator("tr", has_text="(a) Outward taxable supplies")
        for i, key in enumerate(("taxable", "igst", "cgst", "sgst")):
            row.locator("input").nth(i).fill(f"{out[key]:.2f}")
        self.shot("portal_table_3_1_filled", {k: out[k] for k in ("taxable", "igst", "cgst", "sgst")})
        self.page.locator(".modal-bg", has_text="3.1 Details").get_by_role("button", name="CONFIRM").click()
        # table 4
        self.page.locator(".tile", has_text="4. Eligible ITC").click()
        row = self.page.locator("tr", has_text="(5) All other ITC")
        for i, key in enumerate(("igst", "cgst", "sgst")):
            row.locator("input").nth(i).fill(f"{itc[key]:.2f}")
        self.shot("portal_table_4_filled", dict(itc))
        self.page.locator(".modal-bg", has_text="Eligible ITC").get_by_role("button", name="CONFIRM").click()

    def save(self) -> None:
        for _ in range(4):
            self.page.get_by_role("button", name="SAVE GSTR-3B").click()
            ok = self.page.get_by_text("Save request is accepted")
            warn = self.page.get_by_role("button", name="CONTINUE")
            deadline = time.time() + 12
            while time.time() < deadline:
                if self._visible(ok, 0.4):
                    self.shot("portal_saved", {})
                    return
                if self._visible(warn, 0.4):
                    self.shot("portal_session_warning", {})
                    warn.first.click()
                    break
            else:
                continue
        raise StopForOwner("the portal didn't confirm the save")

    def to_payment(self, username: str, password: str, fy: str, month: str) -> float:
        btn = self.page.get_by_role("button", name="PROCEED TO PAYMENT")
        btn.wait_for(state="visible")
        self.page.wait_for_function("() => [...document.querySelectorAll('button')].some(b => b.textContent.includes('PROCEED TO PAYMENT') && !b.disabled)")
        btn.click()
        self.page.wait_for_load_state()
        if self._session_expired():
            self.shot("portal_session_expired", {})
            self.narrate("The portal logged me out. Logging in again.")
            self.login(username, password)
            from urllib.parse import quote

            self.page.goto(f"{self.base}/gst/3b/payment?fy={quote(fy)}&month={quote(month)}")
        total_row = self.page.locator("tr", has_text="Total").last
        cash = float(re.sub(r"[^\d.]", "", total_row.locator("th").last.inner_text()) or 0)
        self.shot("portal_payment_page", {"cash_payable_on_portal": cash})
        return cash

    def pay_and_file(self, approval_title: str, approval_detail: dict, cash: float) -> str:
        shot = self.shot("portal_before_payment_approval", {"cash": cash})
        if not self.approve(approval_title, approval_detail, cash, shot):
            raise StopForOwner("owner did not approve the payment")
        if self.cancelled(): raise StopForOwner("Stopped by owner")
        self.page.get_by_role("button", name="MAKE PAYMENT/POST CREDIT TO LEDGER").click()
        self.page.locator(".modal-bg", has_text="Confirmation").get_by_role("button", name="YES").click()
        self.page.get_by_text("Payment successful").first.wait_for(state="visible", timeout=20000)
        self.shot("portal_payment_done", {"cash": cash})
        self.page.locator("#decl, input[type=checkbox]").first.check()
        self.page.get_by_label("Name of Authorised Signatory").select_option(index=1)
        self.page.get_by_role("button", name="FILE GSTR-3B WITH EVC").click()
        self.page.get_by_text("Verify EVC").wait_for(state="visible", timeout=15000)
        self.shot("portal_otp_requested", {})
        for attempt in range(3):
            otp = re.sub(r"\D", "", self.ask("otp", "The portal sent an OTP to your registered mobile. Please tell me the 6-digit OTP.", "") or "")
            if not otp:
                raise StopForOwner("no OTP given")
            self.page.get_by_label("Enter OTP").fill(otp)
            if self.cancelled(): raise StopForOwner("Stopped by owner")
            self.page.get_by_role("button", name="VERIFY").click()
            if self._visible(self.page.get_by_text("Acknowledgement"), 8):
                text = self.page.locator("tr", has_text="ARN").first.inner_text()
                m = re.search(r"\bAA[0-9A-Z]{10,}\b", text)
                arn = m.group(0) if m else text.replace("ARN", "").strip()
                self.shot("portal_filed_acknowledgement", {"arn": arn})
                return arn
            self.shot("portal_otp_rejected", {"attempt": attempt + 1})
        raise StopForOwner("the OTP was rejected 3 times")

    # ------------------------------------------------------------------ the whole job
    def file_gstr3b(self, username: str, password: str, fy: str, month: str, out: dict, itc: dict, expected_cash: float, approval_title: str, approval_detail: dict) -> dict:
        self.open()
        try:
            self.narrate("Opening the GST portal.")
            self.login(username, password)
            self.narrate("Logged in. Opening GSTR-3B.")
            self.open_3b(fy, month)
            self.fill_3b(out, itc)
            self.save()
            cash = self.to_payment(username, password, fy, month)
            if abs(cash - expected_cash) > 1:
                self.shot("portal_amount_mismatch", {"portal": cash, "my_books": expected_cash})
                raise StopForOwner(f"the portal shows ₹{cash:,.0f} to pay but my books say ₹{expected_cash:,.0f}")
            arn = self.pay_and_file(approval_title, approval_detail, cash)
            return {"arn": arn, "cash_paid": cash}
        finally:
            time.sleep(1.5)
            self.close()
