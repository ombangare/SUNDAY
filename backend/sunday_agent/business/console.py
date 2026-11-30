"""Owner console: what the AI employee is doing, what it needs from you, and everything it did.

Served on http://127.0.0.1:8770/console (token-protected; SUNDAY opens it with the token).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .books import overdue

if TYPE_CHECKING:
    from .engine import BusinessEngine

ALLOWED = {".png", ".jpg", ".xlsx", ".pdf", ".wav", ".jsonl", ".csv", ".eml", ".txt"}

DEMO_SCRIPT = {
    "Gupta Traders": ["हाँ जी, बोलिए", "भैया दस पीस खराब निकले थे, वापस भेज दिए। बाकी पैसा तीन तारीख तक दे दूंगा।"],
    "Patil Constructions": ["हाँ जी, बोलिए", "मैंने तो 28 अक्टूबर को ही UPI से भेज दिया था", "UTR है 432198765012"],
}


def build_state(e: "BusinessEngine") -> dict:
    wf = e.latest()
    steps = e.steps(wf) if wf else []
    st = e.state(wf) if wf else {}
    now = e.clock.now()
    for s in steps:
        s["waiting"] = bool(s["status"] == "pending" and s["run_after"] and s["run_after"] > now.isoformat(timespec="minutes"))
    audit = e.audit.entries(250)
    for a in audit:
        a["screenshot_url"] = e._url(a["screenshot"]) if a["screenshot"] else ""  # noqa: SLF001
    ok, n = e.audit.verify()
    docs = e.db.documents()
    reports = sorted((e.ws / "reports").glob("*.xlsx"))
    calls = e.db.all("SELECT * FROM calls ORDER BY id DESC LIMIT 6")
    for c in calls:
        c["transcript"] = json.loads(c["transcript"] or "[]")
        c["outcome"] = json.loads(c["outcome"] or "{}")
    live = dict(e.live_call) if e.live_call else None
    if live:
        live["script"] = DEMO_SCRIPT.get(live["party"], [])
    y, m = (map(int, wf["period"].split("-")) if wf else (now.year, now.month))
    from .books import gstr3b

    return {
        "business": e.profile["name"],
        "gstin": e.profile["gstin"],
        "owner": e.profile["owner"],
        "clock": {"now": now.isoformat(timespec="minutes"), "label": now.strftime("%a %d %b %Y · %I:%M %p"), "scale": e.clock.scale},
        "workflow": ({"id": wf["id"], "period": wf["period"], "status": wf["status"], "label": e._period_label(wf)} if wf else None),  # noqa: SLF001
        "running": e.running_step,
        "steps": steps,
        "state": {k: v for k, v in st.items() if k in ("arn", "cash_paid", "overdue")},
        "calls_summary": st.get("calls", []),
        "approvals": list(e.approvals_live.values()),
        "questions": list(e.questions.values()),
        "live_call": live,
        "calls": calls,
        "audit": audit,
        "audit_ok": ok,
        "audit_count": n,
        "documents": [{k: d[k] for k in ("kind", "number", "party", "date", "due_date", "total", "outstanding", "status", "source")} for d in docs],
        "overdue": [{"number": d["number"], "party": d["party"], "outstanding": d["outstanding"], "days": d["days_overdue"]} for d in overdue(e.db, e.clock.today())],
        "gst": gstr3b(e.db, y, m) if docs else None,
        "facts": e.db.facts()[:30],
        "sms": e.portal.latest_sms(),
        "filings": e.portal.filings,
        "reports": [{"name": p.name, "url": e._url(str(p))} for p in reports],  # noqa: SLF001
        "stt": e.stt.describe(),
        "portal_url": e.web.base + "/gst/",
        "approvals_history": e.db.all("SELECT id, title, amount, status, created, decided, via FROM approvals ORDER BY created DESC LIMIT 10"),
    }


def mount_console(e: "BusinessEngine") -> None:
    def authed(cookies: dict, query: dict) -> bool:
        tok = cookies.get("sundaytok") or cookies.get("__auth") or query.get("token")
        return bool(tok) and tok == e.token

    def handle(method: str, path: str, query: dict, form: dict, cookies: dict) -> tuple[int, dict, Any]:
        if path == "/console":
            if query.get("token") == e.token:
                return 302, {"Location": "/console", "Set-Cookie": f"sundaytok={e.token}; Path=/; HttpOnly; SameSite=Strict"}, ""
            if not authed(cookies, {}):
                return 403, {"Content-Type": "text/html"}, "<h3>Open the console from SUNDAY (tray menu → Owner console).</h3>"
            return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}, CONSOLE_HTML
        if not authed(cookies, {}):
            return 403, {"Content-Type": "application/json"}, {"error": "forbidden"}
        if path.startswith("/files/"):
            rel = path[len("/files/"):]
            target = (e.ws / rel).resolve()
            try:
                target.relative_to(e.ws.resolve())
            except ValueError:
                return 403, {}, "forbidden"
            if target.suffix.lower() not in ALLOWED or not target.is_file():
                return 404, {}, "not found"
            headers = {}
            if target.suffix.lower() in (".xlsx", ".jsonl", ".csv", ".eml"):
                headers["Content-Disposition"] = f'attachment; filename="{target.name}"'
            return 200, headers, target
        if path == "/api/state":
            return 200, {"Cache-Control": "no-store"}, build_state(e)
        if method != "POST":
            return 405, {}, "POST only"
        if path == "/api/approve":
            ok = e.resolve_from_console(str(form.get("id")), "approve" if form.get("decision") == "approve" else "deny")
            return 200, {}, {"ok": ok}
        if path == "/api/answer":
            ok = e.resolve_from_console(str(form.get("id")), str(form.get("text", "")))
            return 200, {}, {"ok": ok}
        if path == "/api/call_reply":
            return 200, {}, {"ok": e.call_reply(str(form.get("text", "")))}
        if path == "/api/stop":
            e.stop()
            return 200, {}, {"ok": True}
        if path == "/api/start":
            _run(e, e.start_month_end_close("owner (console)"))
            return 200, {}, {"ok": True}
        if path == "/api/next":
            _run(e, _say_result(e, e.fast_forward()))
            return 200, {}, {"ok": True}
        if path == "/api/scale":
            e.clock.set_scale(float(form.get("scale") or 1200))
            return 200, {}, {"ok": True}
        if path == "/api/retry":
            return 200, {}, {"ok": e.retry()}
        if path == "/api/reset":
            _run(e, e.reset_demo())
            return 200, {}, {"ok": True}
        return 404, {}, {"error": "unknown"}

    for prefix in ("/console", "/api/", "/files/"):
        e.web.mount(prefix, handle)


def _run(e: "BusinessEngine", coro: Any) -> None:
    import asyncio

    if e.loop:
        asyncio.run_coroutine_threadsafe(coro, e.loop)


async def _say_result(e: "BusinessEngine", coro: Any) -> None:
    msg = await coro
    await e.say(msg, wait=False)


CONSOLE_HTML = (Path(__file__).with_name("console.html")).read_text(encoding="utf-8") if (Path(__file__).with_name("console.html")).exists() else "<h3>console.html missing</h3>"
