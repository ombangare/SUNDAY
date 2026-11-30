import json
import sqlite3
import sys

from openpyxl import load_workbook
import pytest

from sunday_agent import screen_review
from sunday_agent.documents import Documents
from sunday_agent.month_end import close_report
from sunday_agent.router import Router
from sunday_agent.storage import Store


class Token:
    def check(self):
        pass


def test_close_reconciles_cutoff_and_preserves_ledger(tmp_path, monkeypatch):
    legacy = tmp_path / "business.db"
    with sqlite3.connect(legacy) as db:
        db.executescript("""
            CREATE TABLE documents(kind, number, party, date, taxable, igst, cgst, sgst, total, meta);
            CREATE TABLE bank_txns(id, date, narration, ref, debit, credit, matched_doc);
            CREATE TABLE calls(party, started, ended, status);
            CREATE TABLE approvals(created, title, amount, status, decided);
            CREATE TABLE audit(id INTEGER PRIMARY KEY, ts, business_ts, actor, action);
            INSERT INTO documents VALUES
                ('sales','OLD','Test','2026-01-20',100,0,9,9,118,'{}'),
                ('sales','FEB','Test','2026-02-01',200,0,18,18,236,'{}'),
                ('sales','FUTURE','Test','2026-03-01',300,0,27,27,354,'{}'),
                ('credit_note','CN-FEB','Test','2026-02-09',10,0,0.9,0.9,11.8,'{"against":"OLD"}'),
                ('credit_note','CN-LATE','Test','2026-03-02',10,0,0.9,0.9,11.8,'{"against":"FEB"}');
            INSERT INTO bank_txns VALUES
                (1,'2026-01-31','January','A',0,18,'OLD'),
                (2,'2026-02-05','Receipt','B',0,50,'OLD'),
                (3,'2026-02-06','=1+1','C',0,15,NULL),
                (4,'2026-02-28','Wrong direction','D',10,0,'FEB'),
                (5,'2026-03-01','Late','E',0,236,'FEB');
            INSERT INTO calls VALUES ('In period','2026-02-28','2026-02-28','test'),
                ('Outside','2026-03-01','2026-03-01','test');
            INSERT INTO approvals VALUES ('2026-01-29','Decided in period',10,'approved','2026-02-01');
            INSERT INTO audit VALUES (1,'2026-03-02','2026-02-07','test','Business date');
        """)
    before = legacy.read_bytes()
    monkeypatch.setenv("SUNDAY_LEGACY_LEDGER", str(legacy))
    store = Store(tmp_path / "current.db")
    store.add_customer("Synthetic", "0000000000")
    invoice = store.add_invoice("Synthetic", "Books", 3, "99.99", "18")
    with store.db() as db:
        db.execute("UPDATE invoices SET created = '2026-02-28 23:59:59' WHERE id = ?", (invoice,))
    path, activity, highlights = close_report(store, Documents(tmp_path / "out"), "2026-02", Token())
    assert "353.96" in highlights and "224.20" in highlights
    assert activity and legacy.read_bytes() == before
    workbook = load_workbook(path)
    summary = dict(list(workbook["Summary"].values)[1:])
    assert summary["Legacy gross billed"] == 236
    assert summary["Legacy net billed (sales less credits issued)"] == 224.2
    assert summary["Legacy opening receivables by recorded links"] == 100
    assert summary["Legacy open balance by recorded links"] == 274.2
    assert summary["Legacy receivables roll-forward difference"] == 0
    assert summary["Legacy linked sales receipts in period"] == 50
    assert summary["Legacy other or unallocated credits in period"] == 15
    assert summary["Legacy bank net movement"] == 55
    assert summary["Current gross billed"] == 353.96
    assert summary["Current open balance by recorded links"] == "Unavailable"
    assert [row[1] for row in list(workbook["Invoices"].values)[1:]] == ["FEB", invoice]
    assert [row[0] for row in list(workbook["Credits"].values)[1:]] == ["CN-FEB"]
    assert workbook["Bank"]["B3"].data_type == "s"
    assert workbook["Bank"].max_row == 4
    assert workbook["Calls"].max_row == workbook["Approvals"].max_row == workbook["Action log"].max_row == 2
    workbook.close()


def test_screen_routes_read_only_and_uses_one_request_per_display(tmp_path, monkeypatch):
    calls = []

    def fake_child(command, token, timeout, error, data=None):
        calls.append((command, data))
        if data is None:
            return b"image-one\r\nimage-two\r\n"
        return json.dumps({"visible_text": "E42", "problem": "Missing date",
                           "suggested_steps": "Check the date column."}).encode()

    monkeypatch.setattr(screen_review, "run_child", fake_child)
    router = Router(Store(tmp_path / "db"), None, None, None)
    result = router.run("Diagnose my screen!", Token())
    assert not router.online
    assert len(result) == 2
    assert "Display 2" in result[1] and "E42" in result[1]
    assert [data for _, data in calls] == [None, b"image-one", b"image-two"]
    assert calls[1][0][-1] == "diagnose"


def test_screen_child_killed_on_stop():
    class Stop(Exception):
        pass

    class Cancel:
        checks = 0

        def check(self):
            self.checks += 1
            if self.checks > 2:
                raise Stop

    with pytest.raises(Stop):
        screen_review.run_child([sys.executable, "-c", "import time; time.sleep(15)"],
                                Cancel(), 5, "Timed out", data=b"synthetic")
