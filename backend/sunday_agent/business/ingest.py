"""Pull invoices from email and WhatsApp, read them, and import the bank statement.

Sources (all inside the employee's workspace, so nothing depends on an API):
  * email   — .eml files in sources/email/inbox and sources/email/sent (an export, or what the
              IMAP sync below downloads when an email account is configured)
  * WhatsApp — WhatsApp "Export chat" folders in sources/whatsapp (the .txt plus attached files)
  * bank    — net-banking statement downloads (CSV) in sources/bank
  * contacts.csv — the business phone book
"""
from __future__ import annotations

import csv
import datetime as dt
import email
import email.policy
import io
import re
from pathlib import Path
from typing import Any

from .db import DB

NUM = r"([\d,]+(?:\.\d{1,2})?)"


def _num(s: str | None) -> float:
    if not s:
        return 0.0
    try:
        return float(s.replace(",", "").strip())
    except ValueError:
        return 0.0


def _date(s: str | None) -> str:
    if not s:
        return ""
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return ""


# ----------------------------------------------------------------------------- invoice reading
def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def parse_invoice(text: str, own_gstin: str) -> dict | None:
    """Reads the fields an accountant needs from invoice text. None if it isn't an invoice."""
    def find(pattern: str) -> str | None:
        m = re.search(pattern, text, re.I)
        return m.group(1).strip() if m else None

    number = find(r"Invoice\s*No\.?\s*[:#]?\s*([A-Z0-9][A-Z0-9/\-]+)")
    total = _num(find(r"Grand\s*Total\s*:?\s*(?:Rs\.?|INR|₹)?\s*" + NUM))
    if not number or not total:
        return None
    supplier_gstin = find(r"Supplier\s*GSTIN\s*:?\s*([0-9A-Z]{15})") or ""
    buyer_gstin = find(r"Buyer\s*GSTIN\s*:?\s*([0-9A-Z]{15})") or ""
    lines = text.splitlines()
    seller_name = ""
    for i, ln in enumerate(lines):
        if "Supplier GSTIN" in ln and i > 0:
            seller_name = lines[i - 1].strip()
            break
    buyer = find(r"Bill\s*To\s*:?\s*(.+)") or ""
    kind = "sales" if supplier_gstin == own_gstin else "purchase"
    items = []
    for m in re.finditer(r"^\s*\d+\.\s*(.+?)\s*\|\s*([\d.]+)\s*\|\s*" + NUM + r"\s*\|\s*" + NUM, text, re.M):
        items.append({"name": m.group(1).strip(), "qty": float(m.group(2)), "rate": _num(m.group(3)), "amount": _num(m.group(4))})
    return {
        "kind": kind,
        "number": number,
        "party": buyer.strip() if kind == "sales" else seller_name,
        "gstin": buyer_gstin if kind == "sales" else supplier_gstin,
        "date": _date(find(r"Invoice\s*Date\s*:?\s*([\d/\-.]+)")),
        "due_date": _date(find(r"Due\s*Date\s*:?\s*([\d/\-.]+)")),
        "taxable": _num(find(r"Taxable\s*Value\s*:?\s*(?:Rs\.?|INR|₹)?\s*" + NUM)),
        "cgst": _num(find(r"CGST[^:\n]*:\s*(?:Rs\.?|INR|₹)?\s*" + NUM)),
        "sgst": _num(find(r"SGST[^:\n]*:\s*(?:Rs\.?|INR|₹)?\s*" + NUM)),
        "igst": _num(find(r"IGST[^:\n]*:\s*(?:Rs\.?|INR|₹)?\s*" + NUM)),
        "total": total,
        "meta": {"items": items},
    }


# ----------------------------------------------------------------------------- sources
def load_contacts(db: DB, src: Path) -> int:
    f = src / "contacts.csv"
    if not f.exists():
        return 0
    n = 0
    with open(f, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            db.upsert_party(row["kind"], row["business"], contact=row["contact"], phone=row["phone"], email=row["email"], gstin=row["gstin"], language=row.get("language") or "hi")
            n += 1
    return n


def email_attachments(folder: Path) -> list[tuple[str, str, bytes, str]]:
    """(source description, filename, bytes, mail date) for every PDF attached to .eml files."""
    out = []
    for f in sorted(folder.rglob("*.eml")):
        msg = email.message_from_bytes(f.read_bytes(), policy=email.policy.default)
        for part in msg.iter_attachments():
            name = part.get_filename() or ""
            if name.lower().endswith(".pdf"):
                box = f.parent.name
                who = msg["To"] if box == "sent" else msg["From"]
                out.append((f"email {box}: “{msg['Subject']}” ({who})", name, part.get_payload(decode=True), msg["Date"] or ""))
    return out


WA_ATTACH = re.compile(r"^(?P<date>\d{1,2}/\d{1,2}/\d{2,4}),?\s+(?P<time>[\d:]+\s*[ap]?\.?m?\.?)\s*-\s*(?P<who>[^:]+):\s*(?P<file>.+?\.pdf)\s*\(file attached\)", re.I)


def whatsapp_attachments(folder: Path) -> list[tuple[str, str, bytes, str]]:
    out = []
    for chat in sorted(folder.glob("*/*.txt")):
        for line in chat.read_text(encoding="utf-8", errors="replace").splitlines():
            m = WA_ATTACH.match(line.strip())
            if not m:
                continue
            f = chat.parent / m.group("file").strip()
            if f.exists():
                out.append((f"WhatsApp: {chat.parent.name.replace('WhatsApp Chat with ', '')} ({m.group('who').strip()}, {m.group('date')})", f.name, f.read_bytes(), m.group("date")))
    return out


def sync_imap(cfg: Any, inbox: Path, since_days: int = 45) -> int:
    """Optional: download recent mails with PDF attachments from a real mailbox into sources/email/inbox."""
    import imaplib
    import os

    e = cfg.get("email") or {}
    host, user = e.get("imap_host"), e.get("imap_user") or e.get("smtp_user")
    password = os.environ.get("SUNDAY_IMAP_PASSWORD") or os.environ.get("SUNDAY_SMTP_PASSWORD")
    if not (host and user and password):
        return 0
    since = (dt.date.today() - dt.timedelta(days=since_days)).strftime("%d-%b-%Y")
    n = 0
    with imaplib.IMAP4_SSL(host) as M:
        M.login(user, password)
        M.select("INBOX", readonly=True)
        _, ids = M.search(None, f'(SINCE "{since}")')
        for i in ids[0].split()[-200:]:
            _, data = M.fetch(i, "(RFC822)")
            raw = data[0][1]
            if b".pdf" not in raw.lower():
                continue
            (inbox / f"imap-{i.decode()}.eml").write_bytes(raw)
            n += 1
    return n


def collect_invoices(db: DB, ws: Path, own_gstin: str, log) -> dict:  # noqa: ANN001
    """Reads every PDF from email + WhatsApp; stores new invoices. Returns a summary."""
    src = ws / "sources"
    found = email_attachments(src / "email") + whatsapp_attachments(src / "whatsapp")
    new, seen, skipped = [], [], []
    store = ws / "documents"
    store.mkdir(exist_ok=True)
    for where, name, data, _when in found:
        try:
            inv = parse_invoice(pdf_text(data), own_gstin)
        except Exception as e:  # noqa: BLE001
            skipped.append({"file": name, "from": where, "why": f"unreadable PDF ({e})"})
            continue
        if not inv:
            skipped.append({"file": name, "from": where, "why": "not an invoice"})
            continue
        path = store / name
        if not path.exists():
            path.write_bytes(data)
        inv.update(source=where, file=str(path))
        if db.upsert_document(inv):
            new.append(inv)
            log("ingest", "read_invoice", {"number": inv["number"], "kind": inv["kind"], "party": inv["party"], "total": inv["total"], "from": where})
        else:
            seen.append(inv["number"])
    return {"new": [i["number"] for i in new], "already_known": sorted(set(seen)), "skipped": skipped, "files_checked": len(found)}


def import_bank(db: DB, ws: Path, upto: dt.date, log) -> dict:  # noqa: ANN001
    """Imports statement rows dated up to the business date (later rows "haven't happened yet")."""
    added = 0
    for f in sorted((ws / "sources" / "bank").glob("*.csv")):
        with open(f, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                date = _date(row.get("Date"))
                if not date or dt.date.fromisoformat(date) > upto or "OPENING" in (row.get("Narration") or "").upper():
                    continue
                cur = db.x(
                    "INSERT OR IGNORE INTO bank_txns(date, narration, ref, debit, credit, balance, source) VALUES(?,?,?,?,?,?,?)",
                    (date, row["Narration"], row.get("Chq./Ref.No.") or "", _num(row.get("Withdrawal Amt.")), _num(row.get("Deposit Amt.")), _num(row.get("Closing Balance")), f.name),
                )
                added += cur.rowcount
    if added:
        log("ingest", "import_bank_statement", {"new_transactions": added, "up_to": upto.isoformat()})
    total = db.one("SELECT COUNT(*) AS n FROM bank_txns")["n"]
    return {"new": added, "total": total, "up_to": upto.isoformat()}
