"""Bookkeeping: reconcile invoices with the bank, find overdue customers, credit notes, GSTR-3B."""
from __future__ import annotations

import datetime as dt
import json
import re

from .db import DB

GENERIC = {"traders", "trading", "enterprises", "constructions", "construction", "builders", "pvt", "ltd", "and", "the", "company", "co"}


def party_tokens(name: str) -> list[str]:
    words = [w for w in re.findall(r"[A-Za-z]+", name.upper()) if len(w) >= 4 and w.lower() not in GENERIC]
    return words or [name.upper()]


def _mentions(narration: str, doc: dict) -> bool:
    n = narration.upper()
    num = re.sub(r"[^A-Z0-9]", "", doc["number"].upper())
    if num and num in re.sub(r"[^A-Z0-9]", "", n):
        return True
    return doc["party"].upper() in n or any(t in n for t in party_tokens(doc["party"]))


def _pay(db: DB, doc: dict, txn: dict, how: str, log) -> None:  # noqa: ANN001
    amount = txn["credit"] if doc["kind"] == "sales" else txn["debit"]
    db.x("UPDATE bank_txns SET matched_doc=? WHERE id=?", (doc["number"], txn["id"]))
    paid = round(doc["paid"] + amount, 2)
    status = "paid" if paid + doc["credited"] >= doc["total"] - 1 else "part-paid"
    db.x("UPDATE documents SET paid=?, status=? WHERE number=?", (paid, status, doc["number"]))
    log("books", "matched_payment", {"invoice": doc["number"], "party": doc["party"], "amount": amount, "bank_date": txn["date"], "narration": txn["narration"], "how": how})


def reconcile(db: DB, log) -> dict:  # noqa: ANN001
    """Matches open invoices to unmatched bank lines by amount + name / invoice number."""
    matched = []
    for doc in db.documents():
        if doc["kind"] not in ("sales", "purchase") or doc["outstanding"] <= 1:
            continue
        col = "credit" if doc["kind"] == "sales" else "debit"
        cands = db.all(f"SELECT * FROM bank_txns WHERE matched_doc IS NULL AND {col} > 0 AND date >= ? ORDER BY date", (doc["date"] or "0000",))
        for t in cands:
            if abs(t[col] - doc["outstanding"]) <= 1 and _mentions(t["narration"], doc):
                _pay(db, doc, t, "amount + name/invoice number", log)
                matched.append(doc["number"])
                break
    unmatched = db.all("SELECT * FROM bank_txns WHERE matched_doc IS NULL ORDER BY date")
    return {
        "matched_now": matched,
        "unmatched_credits": [t for t in unmatched if t["credit"] > 0],
        "unmatched_debits": [t for t in unmatched if t["debit"] > 0],
    }


def overdue(db: DB, today: dt.date) -> list[dict]:
    out = []
    for d in db.documents("sales"):
        if d["outstanding"] > 1 and d["due_date"] and dt.date.fromisoformat(d["due_date"]) < today:
            d["days_overdue"] = (today - dt.date.fromisoformat(d["due_date"])).days
            out.append(d)
    out.sort(key=lambda d: (-d["outstanding"] * d["days_overdue"]))
    return out


def match_reference(db: DB, number: str, ref: str, log) -> dict | None:  # noqa: ANN001
    """The customer says they paid and gives a UTR / reference: find that payment."""
    doc = db.document(number)
    digits = re.sub(r"\D", "", ref or "")
    if not doc or len(digits) < 6:
        return None
    for t in db.all("SELECT * FROM bank_txns WHERE matched_doc IS NULL AND credit > 0"):
        hay = re.sub(r"\D", "", (t["ref"] or "") + " " + t["narration"])
        if (digits in hay or (len(hay) >= 6 and hay[-12:] in digits)) and abs(t["credit"] - doc["outstanding"]) <= 1:
            _pay(db, doc, t, f"customer gave UTR {digits} on the call", log)
            return t
    return None


def find_unclaimed_payment(db: DB, number: str) -> dict | None:
    """An unmatched credit for exactly this invoice's amount (when the customer says 'already paid')."""
    doc = db.document(number)
    if not doc:
        return None
    for t in db.all("SELECT * FROM bank_txns WHERE matched_doc IS NULL AND credit > 0 ORDER BY date DESC"):
        if abs(t["credit"] - doc["outstanding"]) <= 1:
            return t
    return None


def credit_note(db: DB, number: str, qty: float, reason: str, today: dt.date, log) -> dict:  # noqa: ANN001
    """Issues a credit note for returned / faulty quantity on an invoice."""
    doc = db.document(number)
    if not doc:
        raise ValueError(f"invoice {number} not found")
    items = doc["meta"].get("items") or []
    rate = items[0]["rate"] if items else (doc["taxable"] / max(1.0, sum(i["qty"] for i in items) or 1.0))
    taxable = round(qty * rate, 2)
    share = taxable / doc["taxable"] if doc["taxable"] else 0
    cn = {
        "kind": "credit_note",
        "number": f"CN-{number}-{int(qty)}",
        "party": doc["party"],
        "gstin": doc["gstin"],
        "date": today.isoformat(),
        "due_date": "",
        "taxable": taxable,
        "cgst": round(doc["cgst"] * share, 2),
        "sgst": round(doc["sgst"] * share, 2),
        "igst": round(doc["igst"] * share, 2),
        "source": f"call with {doc['party']}: {reason}",
        "file": "",
        "meta": {"against": number, "qty": qty, "rate": rate, "reason": reason, "period_of_supply": doc["date"][:7]},
    }
    cn["total"] = round(taxable + cn["cgst"] + cn["sgst"] + cn["igst"], 2)
    if db.upsert_document(cn):
        db.x("UPDATE documents SET credited = credited + ? WHERE number=?", (cn["total"], number))
        log("books", "issued_credit_note", {"credit_note": cn["number"], "invoice": number, "qty": qty, "taxable": taxable, "total": cn["total"], "reason": reason})
    return cn


def gstr3b(db: DB, year: int, month: int) -> dict:
    """GSTR-3B figures for the period: 3.1(a) outward taxable supplies and 4(A)(5) ITC."""
    pfx = f"{year:04d}-{month:02d}"
    sales = [d for d in db.documents("sales") if d["date"].startswith(pfx)]
    purchases = [d for d in db.documents("purchase") if d["date"].startswith(pfx)]
    cns = [d for d in db.documents("credit_note") if d["meta"].get("period_of_supply") == pfx]
    out = {k: round(sum(d[k] for d in sales) - sum(c[k] for c in cns), 2) for k in ("taxable", "igst", "cgst", "sgst")}
    itc = {k: round(sum(d[k] for d in purchases), 2) for k in ("igst", "cgst", "sgst")}
    # simplified set-off: IGST credit first against IGST, then CGST/SGST; CGST/SGST against their own head
    pay = {
        "igst": round(max(0.0, out["igst"] - itc["igst"]), 2),
        "cgst": round(max(0.0, out["cgst"] - itc["cgst"]), 2),
        "sgst": round(max(0.0, out["sgst"] - itc["sgst"]), 2),
    }
    return {
        "period": pfx,
        "outward": out,
        "itc": itc,
        "payable": pay,
        "cash_payable": round(sum(pay.values()), 2),
        "invoices": [d["number"] for d in sales],
        "purchase_bills": [d["number"] for d in purchases],
        "credit_notes": [c["number"] for c in cns],
    }


def summary_json(x: object) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)
