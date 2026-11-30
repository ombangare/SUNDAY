"""Offline reporting from the current invoice store and an optional legacy ledger."""
from collections import defaultdict
from contextlib import closing
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import json
import os
import sqlite3

from .storage import totals


def period(month):
    try:
        start = date.fromisoformat(month + "-01")
        end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    except ValueError as exc:
        raise ValueError("Specify a valid month in YYYY-MM format.") from exc
    return start.isoformat(), end.isoformat()


def cents(value):
    amount = Decimal(str(0 if value is None else value))
    if not amount.is_finite():
        raise ValueError("The ledger contains a non-finite amount.")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def inr(amount):
    return amount / 100


def legacy_snapshot(path, start, end, token):
    uri = Path(path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")

        def fetch(query, *args):
            token.check()
            return [dict(row) for row in db.execute(query, args)]

        return (
            fetch("SELECT * FROM documents WHERE date < ? ORDER BY date, number", end),
            fetch("SELECT * FROM bank_txns WHERE date < ? ORDER BY date, id", end),
            fetch("SELECT party, started, ended, status FROM calls WHERE started >= ? AND started < ? ORDER BY started", start, end),
            fetch("""SELECT created, title, amount, status, decided FROM approvals
                     WHERE (created >= ? AND created < ?) OR (decided >= ? AND decided < ?)
                     ORDER BY created""", start, end, start, end),
            fetch("""SELECT COALESCE(NULLIF(business_ts,''), ts) AS time, actor, action
                     FROM audit WHERE time >= ? AND time < ? ORDER BY time, id""", start, end),
        )


def close_report(store, docs, month, token, legacy_path=None):
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    start, end = period(month)
    legacy = legacy_path or os.getenv("SUNDAY_LEGACY_LEDGER")
    try:
        records, transactions, calls, approvals, actions = (
            legacy_snapshot(legacy, start, end, token) if legacy else ([], [], [], [], [])
        )
    except sqlite3.Error as exc:
        raise ValueError("Could not read the configured legacy business.db. Check its path and schema.") from exc
    current = store.invoices(before=end)
    legacy_sales = {row["number"]: row for row in records if row["kind"] == "sales"}
    all_documents = {row["number"]: row for row in records}
    settled = defaultdict(int)
    applied_credits = defaultdict(int)
    opening_receivables = period_receipts = period_applied_credits = 0
    invoice_rows, credit_rows, bank_rows, exceptions, receivables = [], [], [], [], []
    gross = defaultdict(int)
    taxable = defaultdict(int)
    tax = defaultdict(int)
    legacy_gst = [0, 0, 0, 0]
    purchase_gst = [0, 0, 0, 0]
    issued_credits = 0
    bank_credits = bank_debits = sales_receipts = other_credits = 0

    def gst_values(row):
        return [cents(row[key]) for key in ("taxable", "igst", "cgst", "sgst")]

    for row in records:
        token.check()
        number, posted, kind = row["number"], row["date"], row["kind"]
        if kind == "purchase" and posted >= start:
            purchase_gst = [amount + value for amount, value in zip(purchase_gst, gst_values(row))]
        if kind != "credit_note":
            continue
        values = gst_values(row)
        amount = cents(row["total"])
        try:
            invoice = json.loads(row["meta"] or "{}").get("against")
        except (ValueError, AttributeError):
            invoice = None
        if not isinstance(invoice, str):
            invoice = None
        sale = legacy_sales.get(invoice)
        linked = sale and sale["date"] <= posted and sale["party"] == row["party"] and amount > 0
        if linked:
            applied_credits[invoice] += amount
            if posted >= start:
                period_applied_credits += amount
            else:
                opening_receivables -= amount
        if posted >= start or (sale and sale["date"] >= start):
            if not linked:
                exceptions.append(("Credit note", number, "No valid linked sales invoice", inr(amount)))
            if amount != sum(values):
                exceptions.append(("Credit note", number, "Recorded total differs from component sum", inr(amount - sum(values))))
        if posted >= start:
            credit_rows.append((number, posted, row["party"], invoice, *map(inr, values), inr(amount), "Applied" if linked else "Review"))
            issued_credits += amount
            legacy_gst = [total - value for total, value in zip(legacy_gst, values)]

    for row in transactions:
        token.check()
        debit, credit = cents(row["debit"]), cents(row["credit"])
        invoice, posted = row["matched_doc"], row["date"]
        document = all_documents.get(invoice)
        valid = debit >= 0 and credit >= 0 and bool(debit) != bool(credit)
        if valid and document and document["date"] <= posted:
            if document["kind"] == "sales" and credit:
                label = "Linked sales receipt"
                settled[invoice] += credit
                if posted < start:
                    opening_receivables -= credit
                else:
                    period_receipts += credit
            elif document["kind"] == "purchase" and debit:
                label = "Linked purchase payment"
            else:
                label = "Review link or direction"
        else:
            label = "Unmatched" if valid and not invoice else "Review link or direction"
        if posted >= start:
            bank_rows.append((posted, row["narration"], row["ref"], inr(debit), inr(credit), invoice, label))
            bank_debits += debit
            bank_credits += credit
            if label == "Linked sales receipt":
                sales_receipts += credit
            else:
                other_credits += credit
            if label in ("Unmatched", "Review link or direction"):
                exceptions.append(("Bank", str(row["id"]), label, inr(credit - debit)))

    def sale_row(source, number, posted, party, base, taxes, amount, received, credited):
        balance = amount - received - credited
        if balance or posted >= start:
            receivables.append((source, number, posted, party, *map(inr, (amount, received, credited, balance))))
        if balance < 0:
            exceptions.append((source, number, "Overapplied receipts or credits at close", inr(-balance)))
        if posted >= start:
            gross[source] += amount
            taxable[source] += base
            tax[source] += taxes
            allocations = (None, None, None) if source == "Current" else tuple(map(inr, (received, credited, balance)))
            invoice_rows.append((source, number, posted, party, *map(inr, (base, taxes, amount)), *allocations))
            if amount != base + taxes:
                exceptions.append((source, number, "Recorded total differs from component sum", inr(amount - base - taxes)))
        return balance

    closing_balances = defaultdict(int)
    for number, row in legacy_sales.items():
        token.check()
        base, igst, cgst, sgst = gst_values(row)
        if row["date"] >= start:
            legacy_gst = [total + value for total, value in zip(legacy_gst, (base, igst, cgst, sgst))]
        else:
            opening_receivables += cents(row["total"])
        closing_balances["Legacy"] += sale_row("Legacy", number, row["date"], row["party"], base,
            igst + cgst + sgst, cents(row["total"]), settled[number], applied_credits[number])
    for row in current:
        token.check()
        base, taxes, amount = totals(row)
        closing_balances["Current"] += sale_row("Current", row["id"], row["created"][:10],
            row["name"], base, taxes, amount, 0, 0)
        if row["id"] in legacy_sales:
            exceptions.append(("Both ledgers", row["id"], "Invoice ID appears in both sources", inr(amount)))

    with store.db() as db:
        tasks = db.execute(
            """SELECT created, status FROM tasks WHERE created >= ? AND created < ?
               AND status != 'running' ORDER BY created, id""", (start, end)
        ).fetchall()
    workbook = Workbook()
    workbook.remove(workbook.active)

    def sheet(name, headers, rows):
        ws = workbook.create_sheet(name)
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="245B61")
        widths = [len(header) for header in headers]
        for row in rows:
            token.check()
            row_number = ws.max_row + 1
            for column, value in enumerate(row, 1):
                cell = ws.cell(row_number, column, value)
                if isinstance(value, str):
                    cell.data_type = "s"
                elif isinstance(value, float):
                    cell.number_format = "#,##0.00"
                widths[cell.column - 1] = max(widths[cell.column - 1], len(str(value or "")))
        for index, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(index)].width = min(70, max(12, width + 2))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    summary = [
        ("Period", month), ("Currency", "INR"),
        ("Coverage", "Legacy and current shown separately" if legacy else "Current invoice store only"),
        ("Legacy issued credits", inr(issued_credits)),
        ("Legacy net billed (sales less credits issued)", inr(gross["Legacy"] - issued_credits)),
        ("Legacy bank credits", inr(bank_credits)), ("Legacy bank debits", inr(bank_debits)),
        ("Legacy bank net movement", inr(bank_credits - bank_debits)),
        ("Legacy linked sales receipts in period", inr(sales_receipts)),
        ("Legacy other or unallocated credits in period", inr(other_credits)),
        ("Legacy opening receivables by recorded links", inr(opening_receivables) if legacy else "Unavailable"),
        ("Legacy receivables reduction from applied credits", inr(period_applied_credits) if legacy else "Unavailable"),
        ("Legacy receivables roll-forward difference",
         inr(opening_receivables + gross["Legacy"] - period_receipts - period_applied_credits - closing_balances["Legacy"])
         if legacy else "Unavailable"),
        ("Review items", len(exceptions)),
        ("Reconciliation basis", "Ledger links posted before next month. Review linked receipts and exceptions."),
        ("Current coverage", "Invoices only. Payments and credit notes are unavailable in the current store."),
        ("GST basis", "Credit note posting month. Review classification and input-tax eligibility before filing."),
        ("History", "Legacy calls and approval statuses reflect the current ledger snapshot."),
    ]
    if not invoice_rows and not credit_rows:
        summary.append(("Sales activity", "No recorded sales or credit notes for this period."))
    for source in ("Legacy", "Current"):
        summary.extend([
            (f"{source} gross billed", inr(gross[source])),
            (f"{source} sales taxable", inr(taxable[source])),
            (f"{source} sales tax", inr(tax[source])),
            (f"{source} open balance by recorded links", inr(closing_balances[source]) if source == "Legacy" and legacy else "Unavailable"),
        ])
    sale_headers = ("Ledger", "Invoice", "Date", "Customer", "Taxable", "Tax", "Gross",
                    "Receipts to close", "Credits to close", "Balance by links")
    sheet("Summary", ("Item", "Value"), summary)
    sheet("Invoices", sale_headers, invoice_rows)
    sheet("Credits", ("Credit note", "Date", "Customer", "Invoice", "Taxable", "IGST", "CGST", "SGST", "Total", "Allocation"), credit_rows)
    sheet("Bank", ("Date", "Narration", "Reference", "Debit", "Credit", "Document", "Classification"), bank_rows)
    sheet("Receivables", sale_headers[:4] + sale_headers[6:],
          [(row[:5] + (None, None, None) if row[0] == "Current" else row) for row in receivables])
    sheet("Reconciliation", ("Source", "ID", "Review item", "Amount"), exceptions)
    sheet("GSTR-3B", ("Working figures", "Taxable", "IGST", "CGST", "SGST", "Aggregate tax"), [
        ("Legacy outward less credits issued", *map(inr, legacy_gst), inr(sum(legacy_gst[1:]))),
        ("Legacy purchase taxes for review", *map(inr, purchase_gst), inr(sum(purchase_gst[1:]))),
        ("Current outward (tax heads unavailable)", inr(taxable["Current"]), None, None, None, inr(tax["Current"])),
    ])
    sheet("Calls", ("Party", "Started", "Ended", "Status"), [tuple(row.values()) for row in calls])
    sheet("Approvals", ("Created", "Title", "Amount", "Status", "Decided"), [tuple(row.values()) for row in approvals])
    sheet("Action log", ("Ledger", "Time", "Actor", "Action"), [
        *(("Legacy", *row.values()) for row in actions),
        *(("Current", row["created"], "SUNDAY", row["status"]) for row in tasks),
    ])
    output = docs.output("Month-end sales " + month, "xlsx")
    staging = output.with_suffix(".pending.xlsx")
    try:
        token.check()
        workbook.save(staging)
        check = load_workbook(staging, read_only=True)
        check.close()
        token.check()
        staging.replace(output)
    finally:
        workbook.close()
        staging.unlink(missing_ok=True)
    highlights = f"Current invoices total {inr(gross['Current']):,.2f} rupees."
    if legacy:
        net = inr(gross["Legacy"] - issued_credits)
        highlights += f" Legacy sales after credits total {net:,.2f} rupees. Items for review: {len(exceptions)}."
    return output, bool(invoice_rows or credit_rows), highlights
