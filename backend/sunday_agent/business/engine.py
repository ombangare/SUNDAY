"""The always-on AI employee: owns month-end close end to end, across several business days.

A durable workflow (stored in business.db) moves through steps on the business clock:

  day 1  collect invoices (email + WhatsApp) → import bank → reconcile → call overdue customers
         (Hindi) → act on what they said (credit note needs the owner's OK; a UTR re-checks the
         bank) → prepare GSTR-3B
  day 2  file GSTR-3B on the portal (captcha + OTP from the owner, approval before paying tax)
  day 3  re-check the bank for promised payments → close pack + spoken summary

It survives restarts (steps are idempotent and resume), never moves money without the owner's
approval, stops and asks when something doesn't add up, and logs every action with screenshots.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
import secrets
from pathlib import Path
from typing import Any

from . import books, ingest
from .calls import CallSession
from .core import Audit, BusinessClock, money, workspace
from .db import DB, get_db
from .demo_data import BUSINESS, create as create_demo
from .intents import digits_from_speech
from .portal_operator import PortalOperator, StopForOwner
from .portal import Portal, fy_of
from .report import close_pack
from .server import WebServer

log = logging.getLogger("sunday.business")

STEPS = [
    ("collect", "Collect invoices from email and WhatsApp"),
    ("bank", "Import the bank statement"),
    ("reconcile", "Reconcile invoices with the bank"),
    ("calls", "Call overdue customers"),
    ("gst_prepare", "Prepare GSTR-3B"),
    ("gst_file", "File GSTR-3B on the GST portal"),
    ("followup", "Check promised payments"),
    ("report", "Close pack and summary for the owner"),
]

_engine: "BusinessEngine | None" = None


def get_engine() -> "BusinessEngine | None":
    return _engine


class BusinessEngine:
    def __init__(self, cfg: Any, events: Any, speaker: Any, agent: Any, voice_loop: Any = None, english_stt: Any = None, db: DB | None = None):
        global _engine
        _engine = self
        self.cfg = cfg
        self.events = events
        self.speaker = speaker
        self.agent = agent
        self.voice = voice_loop
        b = cfg.get("business") or {}
        self.b = b
        self.db = db or get_db()
        self.ws = workspace(cfg)
        self.clock = BusinessClock(self.db, scale=float(b.get("time_scale", 1)))
        self.audit = Audit(self.db, self.clock, self.ws / "audit.jsonl")
        self._idle_since: float | None = None
        self.profile = {**BUSINESS, **{k: v for k, v in (b.get("profile") or {}).items() if v}}
        if b.get("name"):
            self.profile["name"] = b["name"]
        self.portal = Portal(self.profile["portal_username"], self.profile["portal_password"], self.profile["gstin"], self.profile["owner"], session_expiry=bool(b.get("portal_session_expiry", True)))
        self.web = WebServer(port=int(b.get("port", 8770)))
        self.token = self.db.get("console_token") or secrets.token_urlsafe(18)
        self.db.put("console_token", self.token)
        self.stt = english_stt
        self.stopped = False
        self._step_task = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.running_step: str | None = None
        self.live_call: dict | None = None
        self.questions: dict[str, dict] = {}
        self.approvals_live: dict[str, dict] = {}
        self.decided_via: dict[str, str] = {}
        self._reply_fut: asyncio.Future | None = None
        self._task: asyncio.Task | None = None

    # ================================================================== lifecycle
    @property
    def console_url(self) -> str:
        return f"{self.web.base}/console?token={self.token}"

    async def start(self) -> None:
        from .console import mount_console

        self.loop = asyncio.get_running_loop()
        self.web.mount("/gst/", self.portal.handle)
        mount_console(self)
        try:
            self.web.start()
        except OSError as e:
            log.error("business web server couldn't start on port %s: %s", self.web.port, e)
        if not any((self.ws / "sources" / "bank").glob("*.csv")):
            create_demo(self.ws, self.clock.today())
            self.audit.log("system", "created_demo_business", {"workspace": str(self.ws)})
        # resume: a step that was running when SUNDAY stopped runs again (steps are idempotent)
        self.db.x("UPDATE steps SET status='pending' WHERE status='running'")
        self._task = asyncio.create_task(self._scheduler())
        log.info("business engine ready · console %s", self.console_url)

    # ================================================================== workflow storage
    def active(self) -> dict | None:
        return self.db.one("SELECT * FROM workflows WHERE status IN ('running','blocked') ORDER BY id DESC LIMIT 1")

    def latest(self) -> dict | None:
        return self.db.one("SELECT * FROM workflows ORDER BY id DESC LIMIT 1")

    def state(self, wf: dict) -> dict:
        row = self.db.one("SELECT state FROM workflows WHERE id=?", (wf["id"],))
        return json.loads(row["state"] or "{}") if row else {}

    def put_state(self, wf: dict, **kw: Any) -> dict:
        s = self.state(wf)
        s.update(kw)
        self.db.x("UPDATE workflows SET state=? WHERE id=?", (json.dumps(s, ensure_ascii=False, default=str), wf["id"]))
        return s

    def steps(self, wf: dict) -> list[dict]:
        rows = self.db.all("SELECT * FROM steps WHERE workflow_id=? ORDER BY seq", (wf["id"],))
        for r in rows:
            r["result"] = json.loads(r["result"] or "{}")
        return rows

    def set_step(self, wf: dict, step: str, status: str, result: dict | None = None, run_after: str | None = None) -> None:
        sets, args = ["status=?", "updated=?"], [status, self.clock.now().isoformat(timespec="minutes")]
        if result is not None:
            sets.append("result=?")
            args.append(json.dumps(result, ensure_ascii=False, default=str))
        if run_after is not None:
            sets.append("run_after=?")
            args.append(run_after)
        self.db.x(f"UPDATE steps SET {', '.join(sets)} WHERE workflow_id=? AND step=?", (*args, wf["id"], step))

    # ================================================================== owner commands
    async def start_month_end_close(self, by: str = "owner") -> str:
        self.stopped = False
        wf = self.active()
        if wf:
            return f"Month-end close for {self._period_label(wf)} is already in progress."
        today = self.clock.today()
        first = today.replace(day=1)
        last_month = first - dt.timedelta(days=1)
        period = f"{last_month.year:04d}-{last_month.month:02d}"
        cur = self.db.x("INSERT INTO workflows(kind, period, status, created, state) VALUES('month_end_close', ?, 'running', ?, '{}')", (period, self.clock.now().isoformat(timespec="minutes")))
        wf = {"id": cur.lastrowid, "period": period}
        day = lambda n, h, m=0: (dt.datetime.combine(today + dt.timedelta(days=n), dt.time(h, m))).isoformat(timespec="minutes")  # noqa: E731
        run_after = {"gst_file": day(1, 10, 30), "followup": day(2, 11), "report": day(2, 11, 30)}
        for seq, (key, title) in enumerate(STEPS):
            self.db.x("INSERT INTO steps(workflow_id, step, title, seq, status, run_after, updated) VALUES(?,?,?,?,?,?,?)", (wf["id"], key, title, seq, "pending", run_after.get(key, ""), ""))
        self.audit.log(by, "started_workflow", {"workflow": "month_end_close", "period": period})
        label = self._period_label(wf)
        await self.say(f"Okay! Starting month-end close for {label}. I'll collect the invoices, reconcile the bank, call overdue customers, and file GST. I'll ask you before any money moves.")
        return f"Started month-end close for {label}."

    async def fast_forward(self) -> str:
        wf = self.active()
        if not wf:
            self.clock.advance(24)
            return f"It's now {self._biz_label()}."
        pending = [s for s in self.steps(wf) if s["status"] == "pending" and s["run_after"]]
        nxt = min((dt.datetime.fromisoformat(s["run_after"]) for s in pending), default=None)
        if nxt and nxt > self.clock.now():
            self.clock.jump_to(nxt)
            self.audit.log("owner", "fast_forward", {"to": nxt.isoformat(timespec="minutes")})
            return f"Fast-forwarded to {self._biz_label()}."
        self.clock.advance(12)
        return f"Moved ahead to {self._biz_label()}."

    def status_text(self) -> str:
        wf = self.latest()
        if not wf:
            return "No month-end close yet. Say 'start month-end close' to begin."
        steps = self.steps(wf)
        done = [s for s in steps if s["status"] in ("done", "skipped")]
        cur = next((s for s in steps if s["status"] in ("running", "blocked", "pending")), None)
        st = self.state(wf)
        parts = [f"Month-end close for {self._period_label(wf)}: {len(done)} of {len(steps)} steps done."]
        if cur:
            if cur["status"] == "blocked":
                parts.append(f"I'm stuck at '{cur['title']}': {cur['result'].get('reason', 'needs you')}.")
            elif cur["status"] == "running":
                parts.append(f"Working on: {cur['title']}.")
            elif cur["run_after"] and dt.datetime.fromisoformat(cur["run_after"]) > self.clock.now():
                parts.append(f"Next: {cur['title']} on {self._when(cur['run_after'])}.")
        if st.get("arn"):
            parts.append(f"GSTR-3B is filed, ARN {st['arn']}.")
        if self.approvals_live:
            parts.append("One approval is waiting for you.")
        return " ".join(parts)

    async def handle_command(self, text: str) -> bool:
        """Owner commands that don't need the language model (fast + reliable)."""
        from .commands import match

        cmd = match(text)
        if not cmd:
            return False
        if cmd == "start":
            msg = await self.start_month_end_close("owner (voice/chat)")
            if "already" in msg:
                await self.say(msg)
        elif cmd == "status":
            await self.say(self.status_text())
        elif cmd == "next":
            await self.say(await self.fast_forward())
        elif cmd == "console":
            await self.open_console()
            await self.say("Opening the owner console.")
        elif cmd == "reset":
            await self.reset_demo()
            await self.say("Workspace reset. Say 'start month-end close' whenever you're ready.")
        return True

    async def open_console(self) -> None:
        await self.events.send({"type": "open_console", "url": self.console_url})

    async def reset_demo(self) -> None:
        if self._task and self.running_step:
            return
        self.db.reset_business_data()
        self.db.put("console_token", self.token)
        self.clock = BusinessClock(self.db, scale=float(self.b.get("time_scale", 1)))
        self.audit = Audit(self.db, self.clock, self.ws / "audit.jsonl")
        self.portal = Portal(self.profile["portal_username"], self.profile["portal_password"], self.profile["gstin"], self.profile["owner"], session_expiry=bool(self.b.get("portal_session_expiry", True)))
        self.web.routes = [r for r in self.web.routes if r[0] != "/gst/"]
        self.web.mount("/gst/", self.portal.handle)
        create_demo(self.ws, self.clock.today(), reset=True)
        self.audit.log("owner", "reset_demo", {})

    # ================================================================== talking to the owner
    async def say(self, text: str, state: str | None = None, wait: bool = True) -> None:
        await self.events.panel("sunday", text)
        await self.events.event("speech", text=text, spoken=getattr(self.speaker, "audible", False))
        if state:
            await self.events.status(state)
        try:
            await self.speaker.say(text, wait=wait)
        except TypeError:
            await self.speaker.say(text)

    async def ask_owner(self, kind: str, prompt: str, image: str = "") -> str:
        """Captcha / OTP / a question only the owner can answer. Voice, chat or console."""
        for attempt in range(3):
            aid, fut = self.agent.actions.create("question")
            self.questions[aid] = {"id": aid, "kind": kind, "prompt": prompt, "image": self._url(image) if image else "", "asked": self.clock.now().isoformat(timespec="minutes")}
            self.audit.log("employee", "asked_owner", {"kind": kind, "prompt": prompt}, image)
            if kind in ("captcha", "otp"):
                await self.open_console()
            await self.events.event("user_attention", message=prompt, spoken=getattr(self.speaker, "audible", False))
            spoken = prompt + (" It's on the console. Read me the digits, or type them there." if kind == "captcha" else " Read me the digits, or type them in the chat or console.")
            await self.say(spoken, state="listening")
            try:
                answer = await asyncio.wait_for(fut, timeout=float(self.b.get("owner_reply_timeout", 900)))
            except asyncio.TimeoutError:
                answer = ""
            finally:
                self.agent.actions.drop(aid)
                self.questions.pop(aid, None)
            if answer == "cancel":
                raise StopForOwner("owner cancelled")
            if kind in ("captcha", "otp"):
                digits = digits_from_speech(answer)
                want = 5 if kind == "captcha" else 6
                if len(digits) == want:
                    self.audit.log("owner", f"gave_{kind}", {"digits": "*" * len(digits)})
                    await self.events.status("working")
                    return digits
                await self.say(f"I heard {len(digits)} digits, I need {want}. Let's try again.")
                continue
            self.audit.log("owner", "answered", {"kind": kind, "answer": answer})
            return answer
        raise StopForOwner(f"didn't get the {kind} from the owner")

    async def request_approval(self, title: str, detail: dict, amount: float, screenshot: str = "", kind: str = "payment", wf: dict | None = None) -> bool:
        """Approval gate: nothing that moves money (or changes tax) happens without the owner's yes."""
        aid, fut = self.agent.actions.create("confirm")
        wf = wf or self.active() or {"id": 0}
        now = self.clock.now().isoformat(timespec="minutes")
        self.db.x("INSERT INTO approvals(id, workflow_id, kind, title, detail, amount, status, created) VALUES(?,?,?,?,?,?,?,?)",
                  (aid, wf["id"], kind, title, json.dumps(detail, ensure_ascii=False, default=str), amount, "pending", now))
        self.approvals_live[aid] = {"id": aid, "kind": kind, "title": title, "detail": detail, "amount": amount, "screenshot": self._url(screenshot) if screenshot else "", "created": now}
        self.audit.log("employee", "requested_approval", {"title": title, "amount": amount, **{k: v for k, v in detail.items() if not isinstance(v, (dict, list))}}, screenshot)
        await self.events.send({"type": "action_request", "id": aid, "kind": "confirm", "title": title, "detail": "\n".join(f"{k}: {v}" for k, v in detail.items() if not isinstance(v, (dict, list)))[:600]})
        await self.events.event("user_attention", message=title, spoken=getattr(self.speaker, "audible", False))
        await self.say(f"I need your approval. {title} Say yes or no — or tap the buttons.", state="listening")
        try:
            answer = await asyncio.wait_for(fut, timeout=float(self.b.get("approval_timeout", 1800)))
        except asyncio.TimeoutError:
            answer = "timeout"
        self.agent.actions.drop(aid)
        self.approvals_live.pop(aid, None)
        ok = answer == "approve"
        via = self.decided_via.pop(aid, "voice or chat")
        self.db.x("UPDATE approvals SET status=?, decided=?, decided_by=?, via=? WHERE id=?", ("approved" if ok else ("timeout" if answer == "timeout" else "rejected"), self.clock.now().isoformat(timespec="minutes"), self.profile["owner"], via, aid))
        await self.events.send({"type": "action_resolved", "id": aid, "outcome": "approved" if ok else ("timeout" if answer == "timeout" else "denied")})
        self.audit.log("owner", "approved" if ok else "rejected", {"title": title, "amount": amount, "via": via})
        await self.events.status("working" if ok else "idle")
        return ok

    def resolve_from_console(self, aid: str, value: str, via: str = "console") -> bool:
        """Called from the web server thread."""
        if not self.loop:
            return False
        self.decided_via[aid] = via
        self.loop.call_soon_threadsafe(self.agent.actions.resolve, aid, value)
        return True

    # ================================================================== scheduler
    async def _scheduler(self) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                wf = self.active()
                if not wf or self.running_step or self.stopped:
                    continue
                steps = self.steps(wf)
                if any(s["status"] == "blocked" for s in steps):
                    continue
                nxt = next((s for s in steps if s["status"] == "pending"), None)
                if nxt is None:
                    self.db.x("UPDATE workflows SET status='done' WHERE id=?", (wf["id"],))
                    continue
                if nxt["run_after"] and dt.datetime.fromisoformat(nxt["run_after"]) > self.clock.now():
                    if self.b.get("auto_fast_forward", True) and not self.approvals_live and not self.questions and not self.live_call:
                        await self._idle_skip(nxt)
                    continue
                self._idle_since = None
                self.running_step = nxt["step"]
                self._step_task = asyncio.create_task(self._run_step(wf, nxt))
            except Exception:  # noqa: BLE001
                log.exception("scheduler error")

    async def _idle_skip(self, nxt: dict) -> None:
        """Compressed time for the demo: work happens in real time, but when there's nothing to do
        until a later business time (tomorrow's filing, a promised payment date), skip ahead after a
        short pause instead of really waiting a day."""
        import time

        if self._idle_since is None:
            self._idle_since = time.monotonic()
            return
        if time.monotonic() - self._idle_since < float(self.b.get("skip_after_seconds", 8)):
            return
        self._idle_since = None
        target = dt.datetime.fromisoformat(nxt["run_after"])
        self.clock.jump_to(target)
        self.audit.log("system", "time_skipped", {"to": target.isoformat(timespec="minutes"), "next": nxt["title"]})
        await self.events.panel("system", f"⏩ {self._biz_label()}")

    async def _run_step(self, wf: dict, step: dict) -> None:
        key = step["step"]
        self.set_step(wf, key, "running")
        self.audit.log("employee", "step_started", {"step": key, "title": step["title"]})
        try:
            result = await getattr(self, f"_step_{key}")(wf) or {}
            self.set_step(wf, key, "done", result)
            self.audit.log("employee", "step_done", {"step": key, "result": _short(result)})
        except StopForOwner as e:
            self.set_step(wf, key, "blocked", {"reason": str(e)})
            self.db.x("UPDATE workflows SET status='blocked' WHERE id=?", (wf["id"],))
            self.audit.log("employee", "stopped_for_owner", {"step": key, "reason": str(e)})
            await self.events.event("task_failed", message=f"I stopped: {e}", spoken=getattr(self.speaker, "audible", False))
            await self.say(f"I've stopped at '{step['title']}' because {e}. Nothing was paid. Tell me 'retry' in the console when it's sorted.", state="error")
        except Exception as e:  # noqa: BLE001
            log.exception("step %s failed", key)
            self.set_step(wf, key, "blocked", {"reason": f"error: {e}"})
            self.db.x("UPDATE workflows SET status='blocked' WHERE id=?", (wf["id"],))
            self.audit.log("employee", "step_failed", {"step": key, "error": str(e)})
            await self.say(f"Something went wrong in '{step['title']}': {e}. I've paused the close.", state="error")
        finally:
            self.running_step = None

    def retry(self) -> bool:
        wf = self.active()
        if not wf:
            return False
        self.stopped = False
        self.db.x("UPDATE steps SET status='pending' WHERE workflow_id=? AND status='blocked'", (wf["id"],))
        self.db.x("UPDATE workflows SET status='running' WHERE id=?", (wf["id"],))
        self.audit.log("owner", "retry", {})
        return True

    # ================================================================== the steps
    async def _step_collect(self, wf: dict) -> dict:
        await self.events.status("working", "Reading email and WhatsApp…")
        await self.say("Collecting invoices from email and WhatsApp.", wait=False)
        n = await asyncio.to_thread(ingest.load_contacts, self.db, self.ws / "sources")
        try:
            got = await asyncio.to_thread(ingest.sync_imap, self.cfg, self.ws / "sources" / "email" / "inbox")
            if got:
                self.audit.log("ingest", "synced_mailbox", {"messages": got})
        except Exception as e:  # noqa: BLE001
            self.audit.log("ingest", "mailbox_sync_failed", {"error": str(e)})
        res = await asyncio.to_thread(ingest.collect_invoices, self.db, self.ws, self.profile["gstin"], self._log)
        sales = [d for d in self.db.documents("sales")]
        bills = [d for d in self.db.documents("purchase")]
        await self.say(f"Found {len(res['new'])} new invoices: {len(sales)} sales invoices and {len(bills)} supplier bills, from {res['files_checked']} attachments.")
        return {**res, "contacts": n}

    async def _step_bank(self, wf: dict) -> dict:
        await self.events.status("working", "Importing bank statement…")
        res = await asyncio.to_thread(ingest.import_bank, self.db, self.ws, self.clock.today(), self._log)
        return res

    async def _step_reconcile(self, wf: dict) -> dict:
        await self.events.status("thinking", "Reconciling…")
        rec = await asyncio.to_thread(books.reconcile, self.db, self._log)
        od = books.overdue(self.db, self.clock.today())
        self.put_state(wf, overdue=[d["number"] for d in od])
        unmatched = rec["unmatched_credits"]
        msg = f"Reconciled. {len(rec['matched_now'])} invoices match the bank."
        if od:
            msg += " Overdue: " + "; ".join(f"{d['party']}, {money(d['outstanding'])}, {d['days_overdue']} days" for d in od[:3]) + "."
        if unmatched:
            msg += f" There's also {len(unmatched)} payment in the bank I can't identify, {money(unmatched[0]['credit'])}."
        if od:
            msg += f" I'll call {'both' if len(od) == 2 else 'them'} now."
        await self.say(msg)
        return {"matched": rec["matched_now"], "overdue": [d["number"] for d in od], "unmatched_credits": [{"date": t["date"], "narration": t["narration"], "credit": t["credit"]} for t in unmatched]}

    async def _step_calls(self, wf: dict) -> dict:
        st = self.state(wf)
        done = {c["invoice"] for c in st.get("calls", [])}
        results = list(st.get("calls", []))
        for number in st.get("overdue", [])[: int(self.b.get("max_calls", 2))]:
            if number in done:
                continue
            doc = self.db.document(number)
            if not doc or doc["outstanding"] <= 1:
                continue
            party = self.db.party(doc["party"]) or {"name": doc["party"], "contact": doc["party"], "phone": "", "language": "hi"}
            outcome = await self.call(wf, party, doc)
            effect = await self._apply_outcome(wf, party, doc, outcome)
            results.append({"invoice": number, "party": party["name"], "outcome": outcome, "effect": effect})
            self.put_state(wf, calls=results)
            await asyncio.sleep(1.5)
        return {"calls": [{"party": r["party"], "effect": r["effect"]} for r in results]}

    async def _apply_outcome(self, wf: dict, party: dict, doc: dict, o: dict) -> str:
        today = self.clock.today()
        name = party["name"]
        if o.get("paid"):
            t = books.match_reference(self.db, doc["number"], o.get("utr", ""), self._log) if o.get("utr") else None
            if not t and not o.get("utr"):
                cand = books.find_unclaimed_payment(self.db, doc["number"])
                if cand:
                    t = cand
                    books._pay(self.db, self.db.document(doc["number"]), cand, "customer confirmed payment on the call (amount matches)", self._log)  # noqa: SLF001
            if t:
                self.db.remember(f"Paid {doc['number']} via UPI/bank under the name '{t['narration'][:40]}' — UTR {o.get('utr') or t['ref']}.", name, "call", today.isoformat())
                await self.say(f"{party.get('contact', name).split()[0]} ji says it's already paid, and gave the UTR. I found it in the bank as '{_pretty_narr(t['narration'])}' on {self._date_label(t['date'])}. {doc['number']} is now marked paid — no follow-up needed.", state="celebrating")
                return f"already paid — matched bank credit {money(t['credit'])} via UTR"
            self.db.remember(f"Says {doc['number']} is paid (UTR {o.get('utr') or 'not given'}) but it isn't in the bank yet.", name, "call", today.isoformat())
            await self.say(f"{name} says they've paid, but I can't find it in the bank yet. I'll check again on the next statement.")
            self._schedule_followup(wf, today + dt.timedelta(days=2))
            return "claims paid — not in bank yet, re-check later"
        effect = []
        if o.get("dispute") and o.get("return_qty"):
            qty = o["return_qty"]
            items = doc["meta"].get("items") or []
            rate = items[0]["rate"] if items else 0
            taxable = qty * rate
            tax_share = round((doc["cgst"] + doc["sgst"] + doc["igst"]) * (taxable / doc["taxable"]), 2) if doc["taxable"] else 0
            title = f"Issue a credit note to {name} for {qty} returned items: {money(taxable + tax_share)} (taxable {money(taxable)} + GST {money(tax_share)})? This reduces this month's GST by {money(tax_share)}."
            if await self.request_approval(title, {"invoice": doc["number"], "party": name, "returned_qty": qty, "rate": rate, "taxable": taxable, "gst": tax_share}, taxable + tax_share, kind="credit_note", wf=wf):
                cn = books.credit_note(self.db, doc["number"], qty, f"{qty} faulty items returned (said on call)", today, self._log)
                self.db.remember(f"Returned {qty} faulty pieces against {doc['number']}; credit note {cn['number']} issued.", name, "call", today.isoformat())
                await self.say(f"Credit note {cn['number']} issued for {money(cn['total'])}. The GST return will reflect it.")
                effect.append(f"credit note {cn['number']} {money(cn['total'])}")
            else:
                effect.append("credit note NOT approved")
                await self.say("Okay, no credit note. I'll leave the invoice as it is.")
        elif o.get("dispute"):
            self.db.remember(f"Disputes {doc['number']} — owner should call.", name, "call", today.isoformat())
            effect.append("dispute — flagged for owner")
        if o.get("promise_date"):
            pd = dt.date.fromisoformat(o["promise_date"])
            left = self.db.document(doc["number"])["outstanding"]
            self.db.remember(f"Promised to pay {money(left)} for {doc['number']} by {pd:%d %b %Y}.", name, "call", today.isoformat())
            self._schedule_followup(wf, pd)
            effect.append(f"promised {money(left)} by {pd:%d %b}")
            await self.say(f"{name} promised to pay {money(left)} by {self._date_label(pd.isoformat())}. I'll check the bank then.")
        if o.get("callback"):
            self.db.remember(f"Asked to be called back about {doc['number']}.", name, "call", today.isoformat())
            effect.append("asked to call back")
        if not o.get("answered"):
            effect.append("no answer")
        return "; ".join(effect) or "no clear outcome"

    def _schedule_followup(self, wf: dict, when: dt.date) -> None:
        cur = next((s for s in self.steps(wf) if s["step"] == "followup"), None)
        target = dt.datetime.combine(when, dt.time(11, 0))
        if cur and cur["status"] == "pending":
            if cur["run_after"]:
                target = max(dt.datetime.fromisoformat(cur["run_after"]), target)
            self.set_step(wf, "followup", "pending", run_after=target.isoformat(timespec="minutes"))
            self.set_step(wf, "report", "pending", run_after=(target + dt.timedelta(minutes=30)).isoformat(timespec="minutes"))

    async def _step_gst_prepare(self, wf: dict) -> dict:
        y, m = map(int, wf["period"].split("-"))
        g = books.gstr3b(self.db, y, m)
        self.put_state(wf, gst=g)
        out, itc = g["outward"], g["itc"]
        cn = f" after the credit note" if g["credit_notes"] else ""
        await self.say(f"GSTR-3B for {self._period_label(wf)} is ready{cn}: output tax {money(out['igst'] + out['cgst'] + out['sgst'])}, input credit {money(itc['igst'] + itc['cgst'] + itc['sgst'])}, so {money(g['cash_payable'])} to pay. I'll file it on the portal tomorrow morning, with your approval.")
        self.audit.log("books", "prepared_gstr3b", g)
        return g

    async def _step_gst_file(self, wf: dict) -> dict:
        st = self.state(wf)
        if st.get("arn"):
            return {"arn": st["arn"], "already": True}
        y, m = map(int, wf["period"].split("-"))
        g = books.gstr3b(self.db, y, m)  # recompute: books may have changed since yesterday
        month = dt.date(y, m, 1).strftime("%B")
        loop = asyncio.get_running_loop()

        def ask(kind: str, prompt: str, image: str) -> str:
            if self.stopped: raise StopForOwner("Stopped by owner")
            return asyncio.run_coroutine_threadsafe(self.ask_owner(kind, prompt, image), loop).result(timeout=1800)

        def approve(title: str, detail: dict, amount: float, shot: str) -> bool:
            if self.stopped: return False
            return asyncio.run_coroutine_threadsafe(self.request_approval(title, detail, amount, shot, kind="tax_payment", wf=wf), loop).result(timeout=3600)

        def narrate(text: str) -> None:
            asyncio.run_coroutine_threadsafe(self.say(text, wait=False), loop)

        def audit(action: str, detail: dict, shot: str) -> None:
            if self.stopped: raise StopForOwner("Stopped by owner")
            self.audit.log("portal", action, detail, shot)
            if self.loop:
                asyncio.run_coroutine_threadsafe(self.events.status("working", action.replace("portal_", "").replace("_", " ")), loop)

        await self.events.status("working", "Filing GSTR-3B…")
        await self.say("Good morning! Filing GSTR-3B on the GST portal now. Watch the browser.")
        op = PortalOperator(
            self.web.base, self.ws / "screenshots", audit, ask, approve,
            headless=bool(self.b.get("portal_headless", False)), slow_mo=int(self.b.get("portal_slow_mo", 250)),
            profile_dir=self.ws / "browser", narrate=narrate, cancelled=lambda: self.stopped,
        )
        title = f"Pay {money(g['cash_payable'])} GST for {month} and file GSTR-3B? (IGST {money(g['payable']['igst'])}, CGST {money(g['payable']['cgst'])}, SGST {money(g['payable']['sgst'])})"
        res = await asyncio.to_thread(
            op.file_gstr3b, self.profile["portal_username"], self.profile["portal_password"], fy_of(y, m), month,
            g["outward"], g["itc"], g["cash_payable"], title,
            {"period": f"{month} {y}", "outward_taxable": g["outward"]["taxable"], "credit_notes": ", ".join(g["credit_notes"]) or "none", "cash": g["cash_payable"]},
        )
        self.put_state(wf, arn=res["arn"], cash_paid=res["cash_paid"], gst=g)
        self.db.remember(f"GSTR-3B {month} {y} filed, ARN {res['arn']}, paid {money(res['cash_paid'])} in cash.", "", "portal", self.clock.today().isoformat())
        await self.events.event("task_completed", message=f"GSTR-3B filed! ARN {res['arn']}", spoken=getattr(self.speaker, "audible", False))
        await self.say(f"Done! GSTR-3B for {month} is filed. Acknowledgement number {_spell(res['arn'])}. {money(res['cash_paid'])} paid from the cash ledger.", state="celebrating")
        return res

    async def _step_followup(self, wf: dict) -> dict:
        await self.events.status("working", "Checking the bank…")
        await asyncio.to_thread(ingest.import_bank, self.db, self.ws, self.clock.today(), self._log)
        rec = await asyncio.to_thread(books.reconcile, self.db, self._log)
        st = self.state(wf)
        lines, still = [], []
        for c in st.get("calls", []):
            d = self.db.document(c["invoice"])
            if not d:
                continue
            if d["outstanding"] <= 1:
                lines.append(f"{d['party']} has paid — {d['number']} is settled")
            else:
                still.append(d)
        if rec["matched_now"]:
            for num in rec["matched_now"]:
                d = self.db.document(num)
                if d and d["party"]:
                    self.db.remember(f"Kept the promise: paid {d['number']} balance on time.", d["party"], "bank", self.clock.today().isoformat())
        msg = "Checked today's bank statement. " + (". ".join(lines) + "." if lines else "No new customer payments.")
        if still:
            msg += " Still pending: " + ", ".join(f"{d['party']} {money(d['outstanding'])}" for d in still) + ". I'll follow up again."
        await self.say(msg, state="celebrating" if lines and not still else None)
        return {"settled": lines, "pending": [d["number"] for d in still]}

    async def _step_report(self, wf: dict) -> dict:
        st = self.state(wf)
        y, m = map(int, wf["period"].split("-"))
        g = st.get("gst") or books.gstr3b(self.db, y, m)
        path = self.ws / "reports" / f"Month-end close {dt.date(y, m, 1):%B %Y}.xlsx"
        await asyncio.to_thread(close_pack, self.db, path, g, st, self.audit.entries(2000), wf["id"])
        self.audit.log("employee", "wrote_close_pack", {"file": str(path)})
        outstanding = sum(d["outstanding"] for d in self.db.documents("sales") if d["outstanding"] > 1)
        self.db.x("UPDATE workflows SET status='done' WHERE id=?", (wf["id"],))
        await self.events.event("task_completed", message="Month-end close done!", spoken=getattr(self.speaker, "audible", False))
        await self.say(
            f"Month-end close for {self._period_label(wf)} is complete. GST filed with ARN {_spell(st.get('arn', ''))}, both overdue customers handled, "
            f"{money(outstanding)} still to collect for invoices that aren't due yet. The close pack is in your reports folder, and every step is in the action log.",
            state="celebrating",
        )
        return {"report": str(path)}

    # ================================================================== calls
    async def call(self, wf: dict, party: dict, doc: dict) -> dict:
        cur = self.db.x("INSERT INTO calls(workflow_id, party, phone, language, status, started) VALUES(?,?,?,?,?,?)",
                        (wf["id"], party["name"], party.get("phone", ""), party.get("language", "hi"), "dialling", self.clock.now().isoformat(timespec="minutes")))
        call_id = cur.lastrowid
        self.live_call = {"id": call_id, "party": party["name"], "contact": party.get("contact", ""), "phone": party.get("phone", ""), "invoice": doc["number"], "amount": doc["outstanding"], "status": "dialling", "transcript": [], "language": party.get("language", "hi"), "engine": self.stt.describe()}
        self.audit.log("employee", "call_started", {"party": party["name"], "phone": party.get("phone"), "invoice": doc["number"], "language": party.get("language")})
        await self.say(f"Calling {party.get('contact') or party['name']} of {party['name']}, in Hindi.", wait=True)
        await self.events.status("talking", f"On a call with {party['name']}")
        session = CallSession(_CallIO(self, call_id), party, doc, self.profile["name"], self.clock.today(), float(self.b.get("call_listen_seconds", 14)))
        try:
            outcome = await session.run()
        finally:
            self.db.x("UPDATE calls SET status=?, outcome=?, transcript=?, ended=? WHERE id=?",
                      ("ended", json.dumps(session.outcome, ensure_ascii=False, default=str), json.dumps(session.transcript, ensure_ascii=False), self.clock.now().isoformat(timespec="minutes"), call_id))
            self.audit.log("employee", "call_ended", {"party": party["name"], "outcome": {k: v for k, v in session.outcome.items() if v}, "turns": len(session.transcript)})
            if self.live_call:
                self.live_call["status"] = "ended"
            await asyncio.sleep(0.5)
            self.live_call = None
        return outcome

    def call_reply(self, text: str) -> bool:
        """The console's "type the customer's reply" box (web server thread)."""
        if not self.loop or not text.strip():
            return False

        def put() -> None:
            if self._reply_fut and not self._reply_fut.done():
                self._reply_fut.set_result(text.strip())

        self.loop.call_soon_threadsafe(put)
        return True

    # ================================================================== helpers
    def _log(self, actor: str, action: str, detail: Any = None, screenshot: str = "") -> None:
        self.audit.log(actor, action, detail, screenshot)

    def _url(self, path: str) -> str:
        try:
            rel = Path(path).resolve().relative_to(self.ws.resolve())
        except (ValueError, OSError):
            return ""
        return "/files/" + rel.as_posix()

    def _period_label(self, wf: dict) -> str:
        y, m = map(int, wf["period"].split("-"))
        return dt.date(y, m, 1).strftime("%B %Y")

    def _biz_label(self) -> str:
        return self.clock.now().strftime("%A %d %B, %I:%M %p")

    def _when(self, iso: str) -> str:
        t = dt.datetime.fromisoformat(iso)
        return t.strftime("%A %d %B at %I:%M %p")

    def _date_label(self, iso: str) -> str:
        return dt.date.fromisoformat(iso[:10]).strftime("%d %B").lstrip("0")


class _CallIO:
    """Connects a call to the laptop speaker/mic (softphone) and the console."""

    def __init__(self, eng: BusinessEngine, call_id: int):
        self.eng = eng
        self.call_id = call_id

    async def ring(self) -> None:
        if getattr(self.eng.speaker, "audible", False):
            await asyncio.to_thread(_ring_tone)
        else:
            await asyncio.sleep(1.5)

    async def say(self, text: str, lang: str) -> None:
        try:
            await self.eng.speaker.say(text, wait=True, lang=lang)
        except TypeError:
            await self.eng.speaker.say(text)
        if not getattr(self.eng.speaker, "audible", False):
            await asyncio.sleep(min(4.0, 0.06 * len(text)))

    async def listen(self, timeout: float) -> str:
        eng = self.eng
        loop = asyncio.get_running_loop()
        eng._reply_fut = loop.create_future()  # noqa: SLF001
        waiters = [eng._reply_fut]  # noqa: SLF001
        mic_task = None
        if eng.voice is not None:
            mic_task = asyncio.create_task(eng.voice.capture(timeout))
            waiters.append(mic_task)
        done, _ = await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        text = ""
        if eng._reply_fut in done:  # noqa: SLF001
            text = eng._reply_fut.result()  # noqa: SLF001
            if eng.voice is not None:
                eng.voice.cancel_capture(None)
        elif mic_task is not None and mic_task in done:
            audio = mic_task.result()
            if audio is not None:
                lang = "hi" if (eng.live_call or {}).get("language", "hi").startswith("hi") else "en"
                text = await asyncio.to_thread(eng.stt.transcribe, audio, lang)
                eng.audit.log("call", "heard", {"text": text, "engine": eng.stt.last_engine})
        if mic_task is not None and not mic_task.done():
            mic_task.cancel()
        eng._reply_fut = None  # noqa: SLF001
        return text

    async def update(self, transcript: list[dict], status: str) -> None:
        if self.eng.live_call:
            self.eng.live_call.update(status=status, transcript=list(transcript))
        self.eng.db.x("UPDATE calls SET status=?, transcript=? WHERE id=?", (status, json.dumps(transcript, ensure_ascii=False), self.call_id))
        pet = {"talking": "talking", "listening": "listening", "thinking": "thinking", "ringing": "working"}.get(status)
        if pet:
            await self.eng.events.status(pet)


def _ring_tone() -> None:
    try:
        import numpy as np
        import sounddevice as sd

        sr = 16000
        t = np.arange(int(sr * 0.4)) / sr
        burst = 0.2 * (np.sin(2 * np.pi * 400 * t) + np.sin(2 * np.pi * 450 * t))
        gap = np.zeros(int(sr * 0.2))
        ring = np.concatenate([burst, gap, burst, np.zeros(int(sr * 1.6))]).astype(np.float32)
        sd.play(np.tile(ring, 2), sr)
        sd.wait()
    except Exception:  # noqa: BLE001
        import time

        time.sleep(2)


def _short(x: Any) -> Any:
    s = json.dumps(x, ensure_ascii=False, default=str)
    return x if len(s) < 600 else s[:600] + "…"


def _spell(arn: str) -> str:
    """Read an ARN in small chunks: AA27 1026 5351 238."""
    arn = arn or ""
    return " ".join(arn[i : i + 4] for i in range(0, len(arn), 4))


def _pretty_narr(n: str) -> str:
    return re.sub(r"\s+", " ", n.replace("/", " ")).title()[:40]
