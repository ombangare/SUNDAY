import sys, os, json, threading, queue, time
from importlib import import_module
from pathlib import Path
# Runtime never downloads model weights; setup populates the cache explicitly.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
from .storage import Store
from .documents import Documents
from .browser import Browser
from .intelligence import Intelligence
from .router import Router, stop_command, clean, screen_command
from .voice import Speech, Microphone, WAKE_PHRASE, voice_stop

# stdout is reserved for the protocol; libraries may print, so retain its original stream.
PROTOCOL=sys.stdout; sys.stdout=sys.stderr
LOCK=threading.Lock()
def emit(kind,**payload):
    with LOCK: print(json.dumps({'type':kind,**payload},ensure_ascii=True),file=PROTOCOL,flush=True)
def state(status): emit('event',event={'type':'status_changed','payload':{'status':status}})
class Cancelled(Exception): pass
class Token:
    def __init__(self): self.event=threading.Event()
    def check(self):
        if self.event.is_set(): raise Cancelled()

class Runtime:
    def __init__(self,root):
        root=Path(root); self.store=Store(root/'sunday.sqlite3'); self.router=Router(self.store,Documents(root/'output'),Browser(),Intelligence()); self.speech=Speech(); self.q=queue.Queue(1); self.guard=threading.RLock(); self.token=None; self.shutdown=False; self.conversation=False; self.voice_enabled=os.getenv('SUNDAY_VOICE','1')=='1'; self.mic=Microphone(self.speech,self.heard,lambda:self.router.online,self.mic_error,lambda:state('listening'),self.mic_ready); self.worker=threading.Thread(target=self.work,daemon=True); self.worker.start()
        from .business_bridge import BusinessBridge
        self.business = BusinessBridge(self, root, emit, state, Token)
    def notice(self,text,**fields): emit('message',role='system',text=text,**fields)
    def mic_ready(self): self.notice('Mic on. '+getattr(self.speech,'recognizer_label','Local speech')+'. Say “Hey SUNDAY” followed by a command.', micState='ready')
    def mic_error(self,text):
        self.notice(text, micState='error')
        if self.token is None: state('idle')
    def cancel(self):
        if hasattr(self, "business"): self.business.stop()
        with self.guard:
            self.mic.arm_until=0; self.conversation=False
            if self.token: self.token.event.set()
            else: self.router.reset()
            # Leave the cancelled item for the worker to consume and release its token.
            # Draining here would leave the runtime permanently busy.
            self.speech.stop(); emit('clear'); state('idle')
    def heard(self,text,armed):
        if voice_stop(text): self.cancel(); return
        if self.speech.playing: return
        if text and armed and self.business.awaiting():
            match = WAKE_PHRASE.fullmatch(text.strip())
            self.submit((match[1] or text) if match else text, voice=True)
            return
        if not text:
            with self.guard:
                if self.token is None and not self.mic.arm_until:
                    self.conversation=False
                    state('idle')
            return
        # Wake phrase must be first, never somewhere inside background conversation.
        match=WAKE_PHRASE.fullmatch(text.strip())
        if match:
            rest=(match[1] or '').strip(' ,.?!')
            with self.guard:
                if self.token is not None or self.shutdown: return
                self.conversation = True
                if rest: self.submit(rest,voice=True)
                else:
                    self.token = Token()
                    self.q.put_nowait((None, self.token))
        elif armed and self.conversation: self.submit(text,voice=True)
    def submit(self,text,voice=False):
        text=text.strip()[:4000]
        if not text: return
        if stop_command(text): self.cancel(); return
        if clean(text)=='conversation mode on': self.conversation=True; self.notice('Follow-up listening enabled.'); return
        if clean(text)=='conversation mode off': self.conversation=False; self.mic.arm_until=0; self.notice('Wake word required.'); return
        try:
            if self.business.handle(text):
                if voice: emit('message',role='user',text=text)
                return
        except Exception as exc:
            self.notice('Business workspace unavailable: '+str(exc)[:200])
            return
        if voice and clean(text)=='confirm': self.notice('Type confirm to approve a database change.'); return
        with self.guard:
            if self.token is not None or not self.q.empty(): self.notice('Busy. Stop the current task first.'); return
            token=Token(); self.token=token
            if voice: emit('message',role='user',text=text)
            self.q.put((text,token))
    def speak(self, text, token, acknowledgement=False):
        started = False
        def playback(level, play_at):
            nonlocal started
            with self.guard:
                token.check()
                if not started:
                    emit('event',event={'type':'speech','payload':{'text':text,'animate':False}})
                    started = True
                emit('event',event={'type':'speech_level','payload':{'level':level,'playAt':play_at}})
        if self.voice_enabled:
            try:
                token.check()
                if acknowledgement:
                    self.speech.acknowledge(token, playback)
                else:
                    self.speech.speak(text, token, playback)
            except Cancelled:
                raise
            except Exception as exc:
                token.check()
                self.notice(f'Speech playback failed: {str(exc)[:200] or type(exc).__name__}')

    def work(self):
        while not self.shutdown:
            try: text,token=self.q.get(timeout=.2)
            except queue.Empty: continue
            task=None; committed=False
            try:
                token.check()
                if text is None:
                    greeting = "Hi, I'm listening."
                    state('listening')
                    emit('message',role='sunday',text=greeting)
                    self.speak(greeting, token, acknowledgement=True)
                    continue
                task=self.store.start(text); state('thinking'); token.check(); state('working'); reply=self.router.run(text,token); token.check()
                private_screen = screen_command(text)
                self.store.finish(task,'completed','Local screen review displayed.' if private_screen else reply); committed=True
                if private_screen:
                    for display in reply:
                        token.check(); emit('message',role='sunday',text=display)
                else:
                    self.store.message('user',text); self.store.message('sunday',reply)
                    emit('message',role='sunday',text=reply)
                if self.voice_enabled:
                    spoken = 'Screen review is ready in chat.' if private_screen else (
                        reply.rsplit(': ',1)[0]+'.' if 'saved: ' in reply.lower() else reply
                    )
                    self.speak(spoken, token)
                token.check(); state('completed')
                if not self.conversation: token.event.wait(.8)
            except Cancelled:
                if task and not committed: self.store.finish(task,'interrupted','Stopped; any committed effects require review.')
            except Exception as e:
                detail=str(e)[:240] if isinstance(e,(ValueError,FileExistsError)) else type(e).__name__
                if task and not committed: self.store.finish(task,'failed',detail)
                if not token.event.is_set(): emit('message',role='sunday',text='Could not complete: '+detail); state('error')
            finally:
                with self.guard:
                    self.token=None
                    if token.event.is_set(): self.router.reset()
                    listen_again = text is None or (self.conversation and self.mic.thread and self.mic.thread.is_alive())
                    if listen_again and not self.shutdown and not token.event.is_set(): self.mic.arm()
                    else: state('idle')
        try: self.router.browser.close()
        except Exception: pass
    def receive(self,m):
        kind=m.get('type')
        if kind=='command' and isinstance(m.get('text'),str): self.submit(m['text'])
        elif kind=='stop': self.cancel()
        elif kind=='mic': self.store.set_mic_muted(False); self.mic.start()
        elif kind=='mute': self.store.set_mic_muted(True); self.mic.stop(); self.cancel(); self.notice('Mic muted. Use Enable mic to resume hands-free listening.', micState='muted')
        elif kind=='shutdown': self.shutdown=True; self.mic.stop(); self.cancel(); self.business.close()

def main():
    # Windows can stall loading the workbook library's native dependencies from the worker.
    try:
        import_module("openpyxl")
    except ImportError:
        pass  # Keep other commands available if the export dependencies are missing.
    runtime=Runtime(os.getenv('SUNDAY_DATA_DIR',str(Path.home()/'.sunday-next')))
    emit('ready'); state('idle')
    if os.getenv('SUNDAY_AUTO_MIC','1')=='1':
        if runtime.store.mic_muted():
            runtime.notice('Mic muted. Use Enable mic to resume hands-free listening.', micState='muted')
        else:
            runtime.notice('Starting the wake listener.', micState='starting')
            runtime.mic.start()
    else:
        runtime.notice('Automatic mic startup is off. Use Enable mic to listen.', micState='muted')
    try:
        for line in sys.stdin:
            try:
                if len(line)<=16000:
                    m=json.loads(line)
                    if isinstance(m,dict): runtime.receive(m)
            except (ValueError,TypeError): continue
            if runtime.shutdown: break
    finally: runtime.receive({'type':'shutdown'}); runtime.worker.join(timeout=2)
if __name__=='__main__': main()
