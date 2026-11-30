import asyncio
import datetime as dt
import json
import re
from types import SimpleNamespace

from openpyxl import load_workbook

from sunday_agent.business import engine as module
from sunday_agent.business.core import BusinessClock
from sunday_agent.business.db import DB
from sunday_agent.business.report import close_pack
from sunday_agent.business_bridge import Actions


class Events:
    async def panel(self, *args): pass
    async def event(self, *args, **kwargs): pass
    async def status(self, *args): pass
    async def send(self, *args): pass


class Speaker:
    audible = True
    async def say(self, *args, **kwargs): pass


def test_workflow_calls_approval_and_period_report(tmp_path, monkeypatch):
    async def run():
        db = DB(tmp_path/'business.db')
        BusinessClock(db, start=dt.datetime(2026,11,1,9,30), scale=1)
        e = module.BusinessEngine({'business':{'workspace':str(tmp_path/'workspace'), 'port':0}},
            Events(), Speaker(), SimpleNamespace(actions=Actions()),
            english_stt=SimpleNamespace(describe=lambda:'test input'), db=db)
        await e.start()
        e._task.cancel()
        await asyncio.gather(e._task, return_exceptions=True)
        try:
            await e.start_month_end_close()
            wf = e.active()
            assert wf['period'] == '2026-10'
            for name in ('collect','bank','reconcile'):
                await getattr(e,'_step_'+name)(wf)
            assert len(db.documents()) == 7
            replies = {
                'Patil Constructions': iter(['हाँ जी, बोलिए','मैंने UPI से भेज दिया था','UTR है 432198765012']),
                'Gupta Traders': iter(['हाँ जी, बोलिए','भैया दस पीस खराब निकले थे, वापस भेज दिए। बाकी पैसा तीन तारीख तक दे दूंगा।']),
            }
            async def listen(io, timeout):
                return next(replies[io.eng.live_call['party']], '')
            async def ring(io): pass
            monkeypatch.setattr(module._CallIO,'listen',listen)
            monkeypatch.setattr(module._CallIO,'ring',ring)
            async def decide():
                while True:
                    for key,(kind,future) in list(e.agent.actions.items.items()):
                        if kind == 'confirm' and not future.done(): e.agent.actions.resolve(key,'approve')
                    await asyncio.sleep(.01)
            owner = asyncio.create_task(decide())
            await e._step_calls(wf)
            owner.cancel()
            await asyncio.gather(owner,return_exceptions=True)
            assert db.document('SI-1044')['status'] == 'paid'
            assert db.document('SI-1043')['credited'] == 9440
            gst = await e._step_gst_prepare(wf)
            assert gst['cash_payable'] == 21060
            assert db.one('SELECT status FROM approvals')['status'] == 'approved'
            calls = db.all('SELECT transcript FROM calls')
            assert len(calls) == 2 and all(json.loads(c['transcript']) for c in calls)
            e.clock.jump_to(dt.datetime(2026,11,3,12))
            await e._step_followup(wf)
            assert db.document('SI-1043')['outstanding'] == 0
            path = close_pack(db,tmp_path/'close.xlsx',gst,e.state(wf),e.audit.entries(),wf['id'])
            wb = load_workbook(path,read_only=True)
            assert {'Invoices','Bank','Reconciliation','Call transcripts','Workflow audit'} <= set(wb.sheetnames)
            for row in list(wb['Bank'].values)[1:]: assert row[0].startswith('2026-10')
            assert len(list(wb['Call transcripts'].values)) == 3
            wb.close()
            assert e.audit.verify()[0]
        finally:
            e.web.stop()
            db.conn.close()
    asyncio.run(run())


def test_no_approval_means_no_credit_note(tmp_path):
    async def run():
        from sunday_agent.business import demo_data, ingest
        db=DB(tmp_path/'business.db')
        cfg={'business':{'workspace':str(tmp_path/'workspace')}}
        e=module.BusinessEngine(cfg,Events(),Speaker(),SimpleNamespace(actions=Actions()),
            english_stt=SimpleNamespace(describe=lambda:'test input'),db=db)
        demo_data.create(e.ws,dt.date(2026,11,1))
        ingest.collect_invoices(db,e.ws,e.profile['gstin'],lambda *args:None)
        async def reject(*args,**kwargs): return False
        e.request_approval=reject
        doc=db.document('SI-1043')
        await e._apply_outcome({'id':1},{'name':doc['party']},doc,{'dispute':True,'return_qty':10,'answered':True})
        assert not db.documents('credit_note')
        db.conn.close()
    asyncio.run(run())
