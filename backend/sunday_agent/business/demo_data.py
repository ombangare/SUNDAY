"""Demo business for the month-end-close workflow:  python -m sunday_agent.business.demo_data [--reset]

"Sharma Steel & Hardware", Pune: a small trader. For last month it has
  * sales invoices it sent to customers by email and WhatsApp,
  * purchase invoices from suppliers that arrived by email and WhatsApp,
  * a bank statement (HDFC-style CSV) that also contains next month's first few days
    (the agent only "sees" transactions up to the current business date),
  * a phone book (contacts.csv).

Two customers are overdue at the start of the close:
  * Gupta Traders — SI-1043 ₹47,200. On the call Ramesh ji says 10 pipes were faulty and returned,
    and he'll pay the rest by the 3rd → credit note (changes the GST return) + promise to pay.
  * Patil Constructions — SI-1044 ₹88,500. On the call Sunil ji says he already paid by UPI and
    gives the UTR → the agent finds the payment hidden under another name and closes it.
Everything is fictional (names, GSTINs, phone numbers).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import shutil
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from .pdfmini import make_pdf

BUSINESS = {
    "name": "Sharma Steel & Hardware",
    "gstin": "27AAKPS4821L1Z3",
    "owner": "Rakesh Sharma",
    "city": "Pune",
    "portal_username": "sharmasteel27",
    "portal_password": "Demo@1234",
}

PARTIES = [
    # kind, name, contact, phone, email, gstin, language
    ("customer", "Gupta Traders", "Ramesh Gupta", "+91 90000 11111", "accounts@guptatraders.example", "27AAGFG1234K1Z9", "hi"),
    ("customer", "Patil Constructions", "Sunil Patil", "+91 90000 22222", "sunil@patilconstructions.example", "27AABFP5678M1ZQ", "hi"),
    ("customer", "Mehta Enterprises", "Nikhil Mehta", "+91 90000 33333", "purchase@mehta.example", "27AAACM9012N1Z4", "en"),
    ("customer", "Kumar Builders", "Ajay Kumar", "+91 90000 44444", "ajay@kumarbuilders.example", "24AAICK3456P1Z2", "hi"),
    ("supplier", "Shree Metals", "Vijay Agarwal", "+91 90000 55555", "billing@shreemetals.example", "27AAJFS7788Q1Z6", "hi"),
    ("supplier", "Om Paints", "Om Prakash", "+91 90000 66666", "om@ompaints.example", "27AAHFO2244R1Z8", "hi"),
]


def _period(start: dt.date) -> tuple[int, int]:
    first = start.replace(day=1)
    prev = first - dt.timedelta(days=1)
    return prev.year, prev.month


def invoice_lines(kind: str, number: str, date: dt.date, seller: tuple[str, str], buyer: tuple[str, str], items: list[tuple[str, float, float]], igst: bool, due_days: int) -> tuple[list[str], dict]:
    taxable = round(sum(q * r for _, q, r in items), 2)
    tax = round(taxable * 0.18, 2)
    cg = sg = ig = 0.0
    if igst:
        ig = tax
    else:
        cg = sg = round(tax / 2, 2)
    total = round(taxable + tax, 2)
    due = date + dt.timedelta(days=due_days)
    lines = [
        "TAX INVOICE",
        f"{seller[0]}",
        f"Supplier GSTIN: {seller[1]}",
        f"Invoice No: {number}",
        f"Invoice Date: {date:%d-%m-%Y}",
        f"Due Date: {due:%d-%m-%Y}",
        f"Bill To: {buyer[0]}",
        f"Buyer GSTIN: {buyer[1]}",
        "",
        "Item | Qty | Rate | Amount",
    ]
    for i, (name, q, r) in enumerate(items, 1):
        lines.append(f"{i}. {name} | {q:g} | {r:,.2f} | {q * r:,.2f}")
    lines += ["", f"Taxable Value: Rs. {taxable:,.2f}"]
    if igst:
        lines.append(f"IGST @18%: Rs. {ig:,.2f}")
    else:
        lines += [f"CGST @9%: Rs. {cg:,.2f}", f"SGST @9%: Rs. {sg:,.2f}"]
    lines += [f"Grand Total: Rs. {total:,.2f}", "", "Payment: NEFT/RTGS/UPI to HDFC Bank A/c 50200012345678, IFSC HDFC0001234"]
    return lines, {"taxable": taxable, "cgst": cg, "sgst": sg, "igst": ig, "total": total, "due": due}


def create(ws: Path, start: dt.date, reset: bool = False) -> dict:
    """Writes the demo sources into the workspace. Returns the expected facts (for tests)."""
    src = ws / "sources"
    if reset and src.exists():
        shutil.rmtree(src)
    for sub in ("email/inbox", "email/sent", "whatsapp", "bank"):
        (src / sub).mkdir(parents=True, exist_ok=True)
    y, m = _period(start)
    d = lambda day: dt.date(y, m, day)  # noqa: E731
    me = (BUSINESS["name"], BUSINESS["gstin"])
    party = {p[1]: p for p in PARTIES}
    gst = lambda n: (n, party[n][5])  # noqa: E731

    sales = {
        "SI-1041": ("Mehta Enterprises", d(3), [("Binding wire 18G (kg)", 400, 250.0)], False, 15),
        "SI-1042": ("Kumar Builders", d(6), [("MS Angle 50x50 (pcs)", 100, 500.0)], True, 15),
        "SI-1043": ("Gupta Traders", d(1), [("MS Pipe 2 inch (pcs)", 50, 800.0)], False, 15),
        "SI-1044": ("Patil Constructions", d(5), [("TMT Bar 12mm (kg)", 1250, 60.0)], False, 15),
        "SI-1045": ("Mehta Enterprises", d(27), [("GI Sheet 8ft (pcs)", 60, 500.0)], False, 30),
    }
    purchases = {
        "SM/2026/887": ("Shree Metals", d(2), [("MS Pipe 2 inch (pcs)", 250, 600.0)], False, 30),
        "OP-4471": ("Om Paints", d(9), [("Red oxide primer 20L", 40, 500.0)], False, 15),
    }
    pdfs: dict[str, tuple[bytes, dict]] = {}
    for num, (cust, date, items, igst, due) in sales.items():
        lines, tot = invoice_lines("sales", num, date, me, gst(cust), items, igst, due)
        pdfs[num] = (make_pdf(lines), tot)
    for num, (sup, date, items, igst, due) in purchases.items():
        lines, tot = invoice_lines("purchase", num, date, gst(sup), me, items, igst, due)
        pdfs[num] = (make_pdf(lines), tot)

    def fname(num: str) -> str:
        return num.replace("/", "-") + ".pdf"

    # ---- email: sent invoices to customers, received bills from a supplier, plus noise
    def eml(folder: str, frm: str, to: str, subject: str, body: str, when: dt.date, attach: str | None = None) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = frm, to, subject
        msg["Date"] = format_datetime(dt.datetime.combine(when, dt.time(11, 15)).astimezone())
        msg.set_content(body)
        if attach:
            msg.add_attachment(pdfs[attach][0], maintype="application", subtype="pdf", filename=fname(attach))
        safe = subject.replace("/", "-").replace(":", "")[:60]
        (src / "email" / folder / f"{when:%Y%m%d} {safe}.eml").write_bytes(bytes(msg))

    shop = "accounts@sharmasteel.example"
    eml("sent", shop, party["Mehta Enterprises"][4], "Invoice SI-1041", "Dear Nikhil ji, please find invoice SI-1041 attached.", d(3), "SI-1041")
    eml("sent", shop, party["Kumar Builders"][4], "Invoice SI-1042", "Dear Ajay ji, invoice SI-1042 attached.", d(6), "SI-1042")
    eml("sent", shop, party["Mehta Enterprises"][4], "Invoice SI-1045", "Invoice SI-1045 for GI sheets attached.", d(27), "SI-1045")
    eml("inbox", party["Shree Metals"][4], shop, "Tax Invoice SM/2026/887 - Shree Metals", "Please find our invoice attached. Kindly pay within 30 days.", d(2), "SM/2026/887")
    eml("inbox", "offers@steelmart.example", shop, "Diwali offer: 10% off on TMT", "Big Diwali sale! No attachment.", d(14))
    eml("inbox", party["Kumar Builders"][4], shop, "Payment advice SI-1042", "We have transferred Rs 59,000 via RTGS against SI-1042.", d(20))

    # ---- WhatsApp chat exports (Android "Export chat" format) with attached invoices
    def chat(name: str, lines: list[str], attach: list[str]) -> None:
        folder = src / "whatsapp" / f"WhatsApp Chat with {name}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"WhatsApp Chat with {name}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        for a in attach:
            (folder / fname(a)).write_bytes(pdfs[a][0])

    chat("Gupta Traders", [
        f"{d(1):%d/%m/%y}, 10:12 am - Sharma Steel: Ramesh ji, aapka bill bhej raha hoon",
        f"{d(1):%d/%m/%y}, 10:12 am - Sharma Steel: {fname('SI-1043')} (file attached)",
        f"{d(2):%d/%m/%y}, 6:40 pm - Ramesh Gupta: Maal mil gaya bhai, payment 15 tak kar denge",
        f"{d(18):%d/%m/%y}, 11:05 am - Sharma Steel: Ramesh ji payment pending hai, please check",
    ], ["SI-1043"])
    chat("Patil Constructions", [
        f"{d(5):%d/%m/%y}, 4:20 pm - Sharma Steel: Sunil ji, TMT ka bill",
        f"{d(5):%d/%m/%y}, 4:20 pm - Sharma Steel: {fname('SI-1044')} (file attached)",
        f"{d(6):%d/%m/%y}, 9:02 am - Sunil Patil: 👍",
    ], ["SI-1044"])
    chat("Om Paints", [
        f"{d(9):%d/%m/%y}, 1:30 pm - Om Prakash: Sharma ji primer ka bill",
        f"{d(9):%d/%m/%y}, 1:30 pm - Om Prakash: {fname('OP-4471')} (file attached)",
        f"{d(9):%d/%m/%y}, 1:45 pm - Sharma Steel: Thik hai, payment kar dete hain",
    ], ["OP-4471"])

    # ---- bank statement (HDFC-style) incl. the first days of the new month
    t = {k: v[1] for k, v in pdfs.items()}
    rows = [
        (d(1), "OPENING BALANCE", "", 0, 0, 312450.00),
        (d(4), "NEFT DR-SHOP RENT OCT-ANAND PROPERTIES", "N277123456", 35000, 0, None),
        (d(10), "NEFT CR-HDFC0001234-MEHTA ENTERPRISES-SI1041", "N283456789", 0, t["SI-1041"]["total"], None),
        (d(12), "NEFT DR-SHREE METALS-SM2026887", "N285557711", t["SM/2026/887"]["total"], 0, None),
        (d(15), "UPI-OM PAINTS-OMPAINTS@OKAXIS-PRIMER BILL", "UPI/429911223344", t["OP-4471"]["total"], 0, None),
        (d(20), "RTGS CR-SBIN0004321-KUMAR BUILDERS", "SBINR52026102000123", 0, t["SI-1042"]["total"], None),
        (d(25), "SALARY OCT - STAFF (3)", "BULK2026OCT", 54000, 0, None),
        (d(28), "UPI/432198765012/SUNIL P HUF/PAYMENT/HDFC", "432198765012", 0, t["SI-1044"]["total"], None),
        (d(30), "ELECTRICITY BILL MSEDCL", "BBPS99123", 6240, 0, None),
    ]
    cn_taxable = 10 * 800.0
    balance_due = t["SI-1043"]["total"] - round(cn_taxable * 1.18, 2)
    nov3 = start + dt.timedelta(days=2)
    rows.append((nov3, "NEFT CR-ICIC0002211-GUPTA TRADERS-SI1043 BAL", "N307778899", 0, balance_due, None))
    bal = 0.0
    with open(src / "bank" / "HDFC_statement_50200012345678.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"])
        for date, narr, ref, dr, cr, closing in rows:
            bal = closing if closing is not None else round(bal - dr + cr, 2)
            w.writerow([f"{date:%d/%m/%y}", narr, ref, f"{date:%d/%m/%y}", f"{dr:.2f}" if dr else "", f"{cr:.2f}" if cr else "", f"{bal:.2f}"])

    # ---- phone book
    with open(src / "contacts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kind", "business", "contact", "phone", "email", "gstin", "language"])
        for p in PARTIES:
            w.writerow(p)

    return {
        "period": (y, m),
        "overdue": ["SI-1043", "SI-1044"],
        "credit_note_taxable": cn_taxable,
        "gupta_balance": balance_due,
        "patil_utr": "432198765012",
        "balance_date": nov3,
    }


def main() -> None:
    from ..config import load_config
    from .core import workspace

    p = argparse.ArgumentParser(prog="python -m sunday_agent.business.demo_data")
    p.add_argument("--reset", action="store_true", help="also wipe the business memory (start the demo over)")
    args = p.parse_args()
    cfg = load_config()
    ws = workspace(cfg)
    info = create(ws, dt.date.today(), reset=True)
    if args.reset:
        from .db import get_db

        get_db().reset_business_data()
        print("Business memory wiped.")
    y, m = info["period"]
    print(f"Demo business ready in {ws}\\sources  (period {dt.date(y, m, 1):%B %Y})")


if __name__ == "__main__":
    main()
