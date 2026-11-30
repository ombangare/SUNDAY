"""Business clock, workspace folders and the audit log.

Business clock: work that spans days runs on "business time". In demo mode time is compressed
(by default one business hour passes in ~6 real seconds, so a 3-day close takes a few minutes),
and the owner can fast-forward. The clock is persisted, so restarts don't reset the timeline.

Audit log: every action the employee takes (reading a file, a portal click, a call, an approval)
is appended with real time, business time, actor and details. Each entry stores the hash of the
previous one, so later edits are detectable. Mirrored to audit.jsonl in the workspace.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

from .db import DB, get_db


# ----------------------------------------------------------------------------- workspace
def workspace(cfg: Any) -> Path:
    """The employee's own folder: inbox sources, browser profile, screenshots, reports."""

    raw = (cfg.get("business") or {}).get("workspace") or ""
    base = Path(raw).expanduser() if raw else Path.home() / "Documents" / "SUNDAY Business"
    for sub in ("sources/email/inbox", "sources/email/sent", "sources/whatsapp", "sources/bank", "screenshots", "reports", "calls", "browser"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base


# ----------------------------------------------------------------------------- clock
class BusinessClock:
    def __init__(self, db: DB, scale: float = 600.0, start: dt.datetime | None = None):
        self.db = db
        state = db.get("clock")
        if not state:
            begin = start or dt.datetime.now().replace(hour=9, minute=30, second=0, microsecond=0)
            state = {"biz": begin.isoformat(), "real": time.time(), "scale": float(scale)}
            db.put("clock", state)
        self.state = state

    @property
    def scale(self) -> float:
        return float(self.state["scale"])

    def now(self) -> dt.datetime:
        s = self.state
        return dt.datetime.fromisoformat(s["biz"]) + dt.timedelta(seconds=(time.time() - s["real"]) * float(s["scale"]))

    def today(self) -> dt.date:
        return self.now().date()

    def _rebase(self, biz: dt.datetime, scale: float | None = None) -> None:
        self.state = {"biz": biz.isoformat(), "real": time.time(), "scale": float(scale if scale is not None else self.scale)}
        self.db.put("clock", self.state)

    def set_scale(self, scale: float) -> None:
        self._rebase(self.now(), max(1.0, min(float(scale), 100_000.0)))

    def advance(self, hours: float = 24) -> dt.datetime:
        self._rebase(self.now() + dt.timedelta(hours=hours))
        return self.now()

    def jump_to(self, when: dt.datetime) -> None:
        if when > self.now():
            self._rebase(when)

    def reset(self, start: dt.datetime) -> None:
        self._rebase(start)


# ----------------------------------------------------------------------------- audit
_audit_lock = threading.Lock()


class Audit:
    def __init__(self, db: DB, clock: BusinessClock | None, jsonl: Path | None = None):
        self.db = db
        self.clock = clock
        self.jsonl = jsonl
        self.listeners: list = []

    def log(self, actor: str, action: str, detail: Any = None, screenshot: str = "") -> dict:
        with _audit_lock:
            last = self.db.one("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
            prev = last["hash"] if last else "genesis"
            entry = {
                "ts": dt.datetime.now().isoformat(timespec="seconds"),
                "business_ts": self.clock.now().isoformat(timespec="minutes") if self.clock else "",
                "actor": actor,
                "action": action,
                "detail": detail if isinstance(detail, (dict, list)) else ({"text": str(detail)} if detail is not None else {}),
                "screenshot": screenshot,
            }
            body = json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)
            h = hashlib.sha256((prev + body).encode("utf-8")).hexdigest()
            cur = self.db.x(
                "INSERT INTO audit(ts, business_ts, actor, action, detail, screenshot, prev_hash, hash) VALUES(?,?,?,?,?,?,?,?)",
                (entry["ts"], entry["business_ts"], actor, action, json.dumps(entry["detail"], ensure_ascii=False, default=str), screenshot, prev, h),
            )
            entry.update(id=cur.lastrowid, hash=h, prev_hash=prev)
            if self.jsonl:
                try:
                    with open(self.jsonl, "a", encoding="utf-8") as f:
                        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
                except OSError:
                    pass
        for fn in list(self.listeners):
            try:
                fn(entry)
            except Exception:  # noqa: BLE001
                pass
        return entry

    def entries(self, limit: int = 300) -> list[dict]:
        rows = self.db.all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["detail"] = json.loads(r["detail"] or "{}")
        return rows

    def verify(self) -> tuple[bool, int]:
        """Recompute the hash chain. (ok, number_of_entries)."""
        prev = "genesis"
        rows = self.db.all("SELECT * FROM audit ORDER BY id")
        for r in rows:
            entry = {
                "ts": r["ts"], "business_ts": r["business_ts"], "actor": r["actor"], "action": r["action"],
                "detail": json.loads(r["detail"] or "{}"), "screenshot": r["screenshot"],
            }
            body = json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)
            if r["prev_hash"] != prev or hashlib.sha256((prev + body).encode("utf-8")).hexdigest() != r["hash"]:
                return False, len(rows)
            prev = r["hash"]
        return True, len(rows)


def money(x: float) -> str:
    """Indian grouping, rupees: 1,23,456"""
    neg = x < 0
    s = f"{abs(round(x)):,.0f}".replace(",", "")
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if neg else "") + "₹" + s


__all__ = ["Audit", "BusinessClock", "get_db", "money", "workspace"]
