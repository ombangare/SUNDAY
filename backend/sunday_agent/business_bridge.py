"""Connect the recovered local business workflow to the current voice runtime."""
import asyncio
import re
import threading
import uuid
import webbrowser
from pathlib import Path
from types import SimpleNamespace


class Actions:
    def __init__(self): self.items = {}
    def create(self, kind):
        key = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self.items[key] = (kind, future)
        return key, future
    def drop(self, key): self.items.pop(key, None)
    def resolve(self, key, value):
        item = self.items.get(key)
        if item and not item[1].done(): item[1].set_result(value)


class BusinessBridge:
    def __init__(self, runtime, root, emit, state, token_factory):
        self.runtime, self.root, self.emit, self.state = runtime, Path(root), emit, state
        self.token_factory = token_factory
        self.engine = None
        self.loop = None
        self.ready = threading.Event()
        self.error = None
        self.thread = None
        self.speech_token = None

    def ensure(self):
        if not self.thread:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        if not self.ready.wait(15): raise RuntimeError('Business workspace is still starting.')
        if self.error: raise RuntimeError(str(self.error))

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._start())
        except Exception as exc:
            self.error = exc
        finally:
            self.ready.set()
        if not self.error: self.loop.run_forever()

    async def _start(self):
        from .business.engine import BusinessEngine
        from .business.db import DB
        bridge = self
        self.say_lock = asyncio.Lock()
        class Events:
            async def panel(self, role, text): bridge.emit('message', role=role, text=text)
            async def status(self, status, *args):
                bridge.state(status)
            async def event(self, kind, **data): pass
            async def send(self, data):
                if data.get('type') == 'open_console':
                    await asyncio.to_thread(webbrowser.open, data['url'])
        class Speaker:
            audible = bridge.runtime.voice_enabled
            async def say(self, text, wait=True, **kwargs):
                async with bridge.say_lock:
                    if bridge.engine and bridge.engine.stopped: return
                    token = bridge.token_factory()
                    bridge.speech_token = token
                    try:
                        await asyncio.to_thread(bridge.runtime.speak, text, token)
                    finally:
                        bridge.speech_token = None
                    if not bridge.runtime.store.mic_muted():
                        bridge.runtime.conversation = True
                        bridge.runtime.mic.arm()
        cfg = {'business': {'workspace':str(self.root/'close-workspace'), 'port':0,
            'time_scale':1, 'skip_after_seconds':8, 'call_listen_seconds':45,
            'portal_slow_mo':150, 'portal_headless':False}}
        self.actions = Actions()
        from .business.core import BusinessClock
        from datetime import datetime
        db = DB(self.root/"business.db")
        BusinessClock(db, scale=1, start=datetime.now().replace(day=1,hour=9,minute=30,second=0,microsecond=0))
        self.engine = BusinessEngine(cfg, Events(), Speaker(), SimpleNamespace(actions=self.actions),
            english_stt=SimpleNamespace(describe=lambda:'Local English / Hindi'),
            db=db)
        self.engine.stop = self.stop
        await self.engine.start()

    def awaiting(self):
        e = self.engine
        return bool(e and (self.actions.items or (e._reply_fut and not e._reply_fut.done())))

    def handle(self, text):
        t = text.strip().lower().strip(' .!?')
        start = bool(re.fullmatch(r'(?:start|begin|run) (?:the )?month[ -]end(?: sales| close)?',t))
        command = start or t in ('open owner console','owner console','open console','close status',
            'next day','retry close','reset workspace')
        if not command and not self.awaiting(): return False
        self.ensure()
        future = asyncio.run_coroutine_threadsafe(self._handle(text, t, start),self.loop)
        future.add_done_callback(lambda f: self.runtime.notice('Business command failed: '+str(f.exception())) if f.exception() else None)
        return True

    async def _handle(self, text, t, start):
        e = self.engine
        if start:
            await e.open_console()
            await e.start_month_end_close()
        elif t in ('open owner console','owner console','open console'): await e.open_console()
        elif t == 'close status': await e.say(e.status_text())
        elif t == 'next day': await e.say(await e.fast_forward())
        elif t == 'retry close': e.retry()
        elif t == 'reset workspace': await e.reset_demo()
        elif self.actions.items:
            key, (kind, _) = next(iter(self.actions.items.items()))
            if kind == 'confirm':
                yes = {'yes','approve','confirm','haan approve','haan pay karo','yes approve','हाँ','हां','हाँ अप्रूव'}
                no = {'no','deny','reject','nahin','नहीं'}
                if t not in yes | no:
                    await e.say('Please say yes or no, or use the approval buttons in the owner console.')
                    return
                text = 'approve' if t in yes else 'deny'
            self.actions.resolve(key, text)
        elif e._reply_fut and not e._reply_fut.done(): e._reply_fut.set_result(text)

    def stop(self):
        if not self.engine: return
        self.engine.stopped = True
        if self.speech_token: self.speech_token.event.set()
        self.runtime.speech.stop()
        def halt():
            e = self.engine
            for key in list(self.actions.items): self.actions.resolve(key, 'cancel')
            self.actions.items.clear()
            e.questions.clear()
            e.approvals_live.clear()
            e.db.x("UPDATE approvals SET status='cancelled' WHERE status='pending'")
            if e._reply_fut and not e._reply_fut.done(): e._reply_fut.set_result('')
            wf = e.active()
            if wf:
                if e.running_step:
                    e.set_step(wf,e.running_step,'blocked',{'reason':'Stopped by owner'})
                e.db.x("UPDATE workflows SET status='blocked' WHERE id=?",(wf['id'],))
            if e._step_task and not e._step_task.done(): e._step_task.cancel()
        self.loop.call_soon_threadsafe(halt)

    def close(self):
        self.stop()
        if self.engine and self.engine.web.httpd:
            threading.Thread(target=self.engine.web.httpd.shutdown,daemon=True).start()
