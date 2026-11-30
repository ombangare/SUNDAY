"""Prepare a fresh local sales presentation using synthetic records."""
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

demo = Path(__file__).resolve().parent
sys.path.insert(0, str(demo.parent / "backend"))
from sunday_agent.storage import Store


def seed(profile):
    current = profile / "ledger/sunday.sqlite3"
    legacy = profile / "legacy.db"
    if current.exists() or legacy.exists():
        raise ValueError("Use a new synthetic test profile.")
    start = date.today().replace(day=1)
    last = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    prior = (start - timedelta(days=1)).isoformat()
    late = (last + timedelta(days=1)).isoformat()
    first, last = start.isoformat(), last.isoformat()
    store = Store(current)
    store.add_customer("Fixture Current", "0000000000")
    invoice = store.add_invoice("Fixture Current", "Test stock", 3, "99.99", "18")
    with store.db() as db:
        db.execute("UPDATE invoices SET created=? WHERE id=?", (last + " 23:59:59", invoice))
    schema_sql = (demo / "schema.sql").read_text(encoding="utf8")
    with sqlite3.connect(legacy) as db:
        db.executescript(schema_sql)
        db.executemany(
            """INSERT INTO documents(kind,number,party,date,taxable,cgst,sgst,igst,total,meta)
               VALUES (?,?,'Fixture Legacy',?,?,?,?,0,?,?)""",
            [("sales", "OLD", prior, 100, 9, 9, 118, "{}"),
             ("sales", "MONTH", first, 200, 18, 18, 236, "{}"),
             ("sales", "LATE", late, 300, 27, 27, 354, "{}"),
             ("credit_note", "CN", first, 10, .9, .9, 11.8, '{"against":"OLD"}'),
             ("credit_note", "CN-LATE", late, 20, 1.8, 1.8, 23.6, '{"against":"MONTH"}')])
        db.executemany("INSERT INTO bank_txns(date,narration,ref,debit,credit,matched_doc) VALUES (?,'Test',?,?,?,?)",
                       [(prior, "PRIOR", 0, 18, "OLD"), (first, "RECEIPT", 0, 50, "OLD"),
                        (last, "UNALLOCATED", 0, 15, None), (last, "WRONG-DIRECTION", 10, 0, "MONTH"),
                        (late, "LATE", 0, 236, "MONTH")])
        db.execute("INSERT INTO calls (party,started,status) VALUES ('Fixture Legacy',?,'fixture')", (first,))
        db.execute("INSERT INTO approvals (id,created,title,amount,status,decided) VALUES ('TEST',?,'Synthetic',10,'approved',?)", (prior, first))
        db.execute("INSERT INTO audit (ts,business_ts,actor,action) VALUES (?,?,'Fixture','Synthetic action')", (late, first))
    print("Seeded synthetic ledger for", start.strftime("%Y-%m"))


if __name__ == "__main__":
    seed(Path(sys.argv[1]).resolve())
