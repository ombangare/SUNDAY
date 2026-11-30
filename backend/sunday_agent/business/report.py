"""Period close pack plus explicitly labelled later workflow outcomes."""
import json
from pathlib import Path
from ..month_end import close_report
from ..storage import Store
from ..documents import Documents


def close_pack(db, path, gst, wf_state, audit_rows, workflow_id=None):
    from openpyxl import load_workbook
    class Token:
        def check(self): pass
    # The regular report calculates historical balances from dated allocations.
    # Keep later customer calls and receipts separately labelled as workflow outcomes.
    store = Store(Path(path).parent / 'report-empty.sqlite3')
    report, _, _ = close_report(store, Documents(Path(path).parent), gst['period'], Token(), legacy_path=str(db.path))
    wb = load_workbook(report)
    ws = wb.create_sheet('Workflow outcomes')
    ws.append(['Item', 'Value'])
    ws.append(['Basis', 'Current workflow snapshot; may include activity after the report month'])
    ws.append(['Practice portal ARN', wf_state.get('arn','')])
    ws.append(['Practice ledger cash posted', wf_state.get('cash_paid',0)])
    ws.append(['Period',gst['period']])
    ws = wb.create_sheet('Call transcripts')
    ws.append(['Party','Started','Status','Outcome','Transcript'])
    for c in db.all('SELECT * FROM calls WHERE workflow_id=? ORDER BY id',(workflow_id,)):
        ws.append([c['party'],c['started'],c['status'],c['outcome'],c['transcript']])
    ws = wb.create_sheet('Workflow audit')
    ws.append(['Time','Actor','Action','Details','Screenshot','Hash'])
    for a in reversed(audit_rows):
        ws.append([a['ts'],a['actor'],a['action'],json.dumps(a['detail'],ensure_ascii=False),a['screenshot'],a['hash']])
    wb.save(path)
    wb.close()
    if Path(report) != Path(path): Path(report).unlink()
    return Path(path)
